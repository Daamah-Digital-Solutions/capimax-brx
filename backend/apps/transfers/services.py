"""
Gifts, family transfers and inheritance — the engine behind UnitTransfer (see models.py).

  create    validate, hold what is given (lock units / debit the wallet), and — when it is
            due today — deliver right after commit.
  deliver   if the recipient has a verified email and approved KYC: move the units (on-chain
            when the property's token is deployed, otherwise the custodial positions) or credit
            the amount, record their cost basis, notify both. Otherwise it waits and the
            recipient is invited; it is handed over the moment they verify (release_waiting).
  close     cancelled / expired / failed: the hold goes back to the sender, once.

Fixes over PropShare: a pending gift can be cancelled, an unclaimed one expires and returns,
a failed delivery returns everything, you can't gift yourself, and the instant a recipient
verifies their waiting transfers are delivered (no admin step).
"""
from __future__ import annotations

import logging
import secrets
import uuid
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from types import SimpleNamespace

from django.conf import settings
from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.chain.exceptions import ChainError
from apps.notifications.services import NotificationType, notify
from apps.wallets.models import BalanceTransaction, OwnershipToken, UserBalance, UserWallet, WalletTransaction
from apps.wallets.services import (
    InsufficientBalance,
    credit_user_balance,
    debit_user_balance,
    get_or_create_custodial_wallet,
)

from .models import Beneficiary, EstateCertificate, EstateClaim, UnitTransfer

log = logging.getLogger(__name__)

# Investment.payment_method of the recipient's cost-basis row (see RESALE_PAYMENT_METHODS).
COST_SOURCE = {"gift": "gift", "family": "family_transfer", "estate": "estate"}
KIND_LABEL = {"gift": "gift", "family": "family transfer", "estate": "inheritance"}
CENT = Decimal("0.01")


class DeliveryError(Exception):
    """The units could not be moved (e.g. the sender's position changed)."""


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _user_model():
    from apps.core.models import User

    return User


def recipient_ready(user) -> bool:
    """A recipient can receive once their email is verified and their KYC approved."""
    from apps.kyc.models import UserKYC

    if user is None or not user.is_active or not getattr(user, "is_email_verified", False):
        return False
    return UserKYC.objects.filter(user=user, status="approved").exists()


def display_name(user) -> str:
    profile = getattr(user, "profile", None)
    return (getattr(profile, "full_name", "") or "") or user.email


def describe(t: UnitTransfer) -> str:
    if t.asset == UnitTransfer.Asset.UNITS:
        return f"{t.units} unit{'s' if t.units != 1 else ''} of {t.property_name}"
    return f"${t.amount:,.2f}"


def _wallet_position(user, slug, *, lock=False):
    wallet = UserWallet.objects.filter(user=user).first()
    if wallet is None:
        return None, None
    qs = OwnershipToken.objects.filter(wallet=wallet, property_id=slug)
    if lock:
        qs = qs.select_for_update()
    return wallet, qs.first()


def free_units(user, slug, position=None) -> int:
    """Units the holder can give: held − locked (escrow, plan, pledges, holds) − paid units
    of running installment plans (those move only with the whole plan)."""
    from apps.installments.position import plan_bound_released

    if position is None:
        _w, position = _wallet_position(user, slug)
    if position is None:
        return 0
    return max(0, int(position.token_amount) - int(position.locked_amount)
               - plan_bound_released(user.pk, slug))


def average_cost(user, slug) -> Decimal:
    """The holder's average cost per unit (falls back to the current unit price)."""
    from apps.investments.models import Investment, PaymentStatus
    from apps.properties.models import Property

    agg = Investment.objects.filter(
        user=user, property__slug=slug, payment_status=PaymentStatus.COMPLETED,
    ).aggregate(amount=Sum("amount_invested"), units=Sum("token_amount"))
    if agg["units"]:
        return (Decimal(agg["amount"] or 0) / Decimal(agg["units"])).quantize(CENT, ROUND_HALF_UP)
    prop = Property.objects.filter(slug=slug).only("token_price").first()
    return Decimal(prop.token_price) if prop else Decimal("0")


def hamilton(total: int, percents: list[Decimal]) -> list[int]:
    """Split `total` whole units by `percents` (largest remainder). With shares under 100%
    only that share of the total is split; the rest stays undistributed."""
    pct_sum = sum(percents, Decimal("0"))
    if total <= 0 or pct_sum <= 0:
        return [0] * len(percents)
    target = total if pct_sum >= 100 else int(Decimal(total) * pct_sum / 100)
    quotas = [Decimal(total) * p / 100 for p in percents]
    shares = [int(q) for q in quotas]
    order = sorted(range(len(percents)), key=lambda i: quotas[i] - shares[i], reverse=True)
    for i in order[: max(0, target - sum(shares))]:
        shares[i] += 1
    return shares


def page_for(t: UnitTransfer) -> str:
    """Where the sender follows this transfer: general transfers have their own Transfers
    page; family-member transfers and inheritance stay on the Family Investment page."""
    return "/transfers" if t.kind == UnitTransfer.Kind.GIFT else "/family-investment"


def _send_invite(t: UnitTransfer, user) -> None:
    from apps.core.event_emails import send_event_email

    target = user or SimpleNamespace(email=t.recipient_email, pk=None)
    params = {"sender": display_name(t.sender), "what": describe(t), "kind": KIND_LABEL[t.kind]}
    transaction.on_commit(lambda: send_event_email(target, "transfer_invite", params))


# --------------------------------------------------------------------------- #
# Create + hold
# --------------------------------------------------------------------------- #
def _plan_locked(plan_id):
    """Lock an installment plan's payment rows, then the plan (the settlements' lock order)."""
    from apps.installments.models import InstallmentPayment, InstallmentPlan

    list(InstallmentPayment.objects.select_for_update().filter(plan_id=plan_id).order_by("sequence"))
    return InstallmentPlan.objects.select_for_update().get(pk=plan_id)


def _hold(t: UnitTransfer) -> None:
    if t.plan_id:
        # Units of a running installment plan: nothing is escrowed (they can't be sold one by
        # one); the transfer itself keeps them out of any other sale or transfer.
        from apps.installments.split import check_part

        check_part(_plan_locked(t.plan_id), t.units, exclude_transfer=t.pk)
        charge = t.fee_amount
    elif t.asset == UnitTransfer.Asset.UNITS:
        _w, pos = _wallet_position(t.sender, t.property_slug, lock=True)
        if pos is None or free_units(t.sender, t.property_slug, pos) < t.units:
            raise ValidationError({"code": "not_enough_units",
                                   "detail": "You don't have that many free units of this property."})
        pos.locked_amount = int(pos.locked_amount) + t.units
        pos.save(update_fields=["locked_amount", "updated_at"])
        charge = t.fee_amount
    else:
        charge = t.amount + t.fee_amount
    if charge > 0:
        try:
            debit_user_balance(t.sender, charge, source=f"{t.kind}_sent", reference=str(t.pk),
                               memo=f"{KIND_LABEL[t.kind].capitalize()} {t.reference} to {t.recipient_email}")
        except InsufficientBalance:
            raise ValidationError({"code": "insufficient_balance", "detail": "Insufficient wallet balance."})


def _release_hold(t: UnitTransfer) -> None:
    if t.plan_id:
        back = t.fee_amount
    elif t.asset == UnitTransfer.Asset.UNITS:
        _w, pos = _wallet_position(t.sender, t.property_slug, lock=True)
        if pos is not None:
            pos.locked_amount = max(0, int(pos.locked_amount) - t.units)
            pos.save(update_fields=["locked_amount", "updated_at"])
        back = t.fee_amount
    else:
        back = t.amount + t.fee_amount
    source = f"{t.kind}_returned"
    if back > 0 and not BalanceTransaction.objects.filter(source=source, reference=str(t.pk)).exists():
        credit_user_balance(t.sender, back, source=source, reference=str(t.pk),
                            memo=f"{KIND_LABEL[t.kind].capitalize()} {t.reference} returned")


def create_transfer(
    *, kind, asset, sender, recipient_email, recipient_name="", property_slug="", units=0,
    amount=0, fee_percent=0.0, deliver_on=None, message="", occasion="",
    family_account=None, estate_claim=None, plan_id=None,
) -> UnitTransfer:
    email = (recipient_email or "").strip().lower()
    if not email:
        raise ValidationError({"recipient_email": "Enter the recipient's email."})
    if kind != UnitTransfer.Kind.ESTATE and email == (sender.email or "").lower():
        raise ValidationError({"code": "self_transfer", "detail": "You can't send this to yourself."})
    today = timezone.localdate()
    deliver_on = deliver_on or today
    if deliver_on < today:
        raise ValidationError({"deliver_on": "The date can't be in the past."})
    if (deliver_on - today).days > int(settings.GIFT_MAX_DAYS_AHEAD):
        raise ValidationError({"deliver_on": f"Schedule at most {settings.GIFT_MAX_DAYS_AHEAD} days ahead."})

    fields = {}
    if asset == UnitTransfer.Asset.UNITS and plan_id:
        # Part (or all) of a running installment plan: the recipient continues its share of the
        # installments (apps/installments/split.py). Valued at the giver's own entry price.
        from apps.installments.models import InstallmentPlan
        from apps.installments.position import holder_entry, plan_investment
        from apps.installments.split import check_part

        plan = (
            InstallmentPlan.objects.select_related("property")
            .filter(pk=plan_id, investor=sender).first()
        )
        if plan is None:
            raise ValidationError({"plan_id": "Installment plan not found."})
        units = int(units or 0)
        inv = plan_investment(plan)
        check_part(plan, units, inv=inv)
        entry, _at = holder_entry(plan, inv)
        _w, pos = _wallet_position(sender, plan.property.slug)
        value = (Decimal(entry) * units).quantize(CENT, ROUND_HALF_UP)
        fields = {"property_slug": plan.property.slug, "property_name": plan.property.name,
                  "token_symbol": pos.token_symbol if pos else inv.token_symbol,
                  "units": units, "amount": value, "plan": plan}
    elif asset == UnitTransfer.Asset.UNITS:
        units = int(units or 0)
        if units <= 0:
            raise ValidationError({"units": "Enter how many units."})
        _w, pos = _wallet_position(sender, property_slug)
        if pos is None:
            raise ValidationError({"code": "not_enough_units", "detail": "You don't hold this property."})
        value = (average_cost(sender, property_slug) * units).quantize(CENT, ROUND_HALF_UP)
        fields = {"property_slug": property_slug, "property_name": pos.property_name,
                  "token_symbol": pos.token_symbol, "units": units, "amount": value}
    else:
        value = Decimal(str(amount or 0)).quantize(CENT, ROUND_HALF_UP)
        if value <= 0:
            raise ValidationError({"amount": "Enter an amount."})
        fields = {"amount": value}
    fee = (value * Decimal(str(fee_percent or 0)) / 100).quantize(CENT, ROUND_HALF_UP)

    with transaction.atomic():
        t = UnitTransfer.objects.create(
            kind=kind, asset=asset, sender=sender,
            recipient=_user_model().objects.filter(email__iexact=email).first(),
            recipient_email=email, recipient_name=(recipient_name or "")[:120],
            fee_amount=fee, message=(message or "")[:500], occasion=(occasion or "")[:40],
            deliver_on=deliver_on, family_account=family_account, estate_claim=estate_claim,
            reference="TR-" + uuid.uuid4().hex[:10].upper(), **fields,
        )
        _hold(t)
        if deliver_on <= today:
            transaction.on_commit(lambda: deliver_safely(t.pk))
    return t


def create_gift(sender, *, recipient_email, recipient_name="", asset, property_slug="", units=0,
                amount=0, deliver_on=None, message="", occasion="", plan_id=None) -> UnitTransfer:
    return create_transfer(
        kind=UnitTransfer.Kind.GIFT, asset=asset, sender=sender, recipient_email=recipient_email,
        recipient_name=recipient_name, property_slug=property_slug, units=units, amount=amount,
        fee_percent=settings.GIFT_FEE_PERCENT, deliver_on=deliver_on, message=message,
        occasion=occasion, plan_id=plan_id,
    )


def create_family_transfer(owner, *, family_account_id, asset, property_slug="", units=0,
                           amount=0, message="", plan_id=None) -> UnitTransfer:
    from apps.family.models import FamilyAccount
    from apps.family.services import log_transaction

    account = FamilyAccount.objects.filter(pk=family_account_id, investor=owner).first()
    if account is None:
        raise NotFound("Family member not found.")
    if not account.member_email:
        raise ValidationError({"code": "member_email_required",
                               "detail": "Add this family member's email first."})
    with transaction.atomic():
        t = create_transfer(
            kind=UnitTransfer.Kind.FAMILY, asset=asset, sender=owner,
            recipient_email=account.member_email, recipient_name=account.member_name,
            property_slug=property_slug, units=units, amount=amount,
            fee_percent=settings.FAMILY_TRANSFER_FEE_PERCENT, message=message,
            family_account=account, plan_id=plan_id,
        )
        log_transaction(account, "transfer_initiated", amount=t.amount, initiated_by=owner,
                        description=f"{describe(t)} ({t.reference})", reference_number=t.reference)
    return t


# --------------------------------------------------------------------------- #
# Deliver
# --------------------------------------------------------------------------- #
def _move_plan_units(t: UnitTransfer, recipient) -> str:
    """
    Deliver units of an installment plan: the recipient gets a plan of their own for them and
    continues its installments (apps/installments/split.py). Refused (the transfer fails and
    everything goes back) while an installment of the plan is overdue. A plan paid off since the
    transfer was made delivers plain units.
    """
    from apps.chain import service as chain_service
    from apps.installments.models import InstallmentPlanStatus
    from apps.installments.position import holder_entry, plan_investment
    from apps.installments.split import check_part, split_plan
    from apps.lp.market_services import NotDeployedError, _deployed_contract
    from apps.wallets.services import load_custodial_signer

    plan = _plan_locked(t.plan_id)
    if plan.investor_id != t.sender_id:
        raise DeliveryError("The sender no longer holds this installment plan.")
    if plan.status == InstallmentPlanStatus.COMPLETED:
        _w, pos = _wallet_position(t.sender, t.property_slug, lock=True)
        if pos is None or free_units(t.sender, t.property_slug, pos) < t.units:
            raise DeliveryError("The sender no longer holds these units.")
        pos.locked_amount = int(pos.locked_amount) + t.units  # what _move_units hands over
        pos.save(update_fields=["locked_amount", "updated_at"])
        return _move_units(t, recipient)
    inv = plan_investment(plan)
    try:
        check_part(plan, t.units, inv=inv, exclude_transfer=t.pk)
    except ValidationError as exc:
        detail = exc.detail.get("detail") if isinstance(exc.detail, dict) else None
        raise DeliveryError(str(detail or "The installment plan can't be transferred now."))

    sender_wallet = UserWallet.objects.filter(user=t.sender).first()
    recipient_wallet, _c = get_or_create_custodial_wallet(recipient)
    try:
        contract = _deployed_contract(t.property_slug)
    except NotDeployedError:
        tx_hash, block, chain_id = f"offchain:{t.pk}", None, None
    else:
        signer = load_custodial_signer(sender_wallet)
        try:
            result = chain_service.transfer(contract, signer, recipient_wallet.wallet_address, t.units)
        finally:
            del signer
        tx_hash, block, chain_id = result["tx_hash"], result.get("block_number"), result.get("chain_id")

    entry, _at = holder_entry(plan, inv)
    split_plan(plan, t.units, recipient, inv=inv, acquired_price=entry, cost_source=COST_SOURCE[t.kind])
    from apps.wallets.chain_log import log_transfer

    log_transfer(sender_wallet, recipient_wallet, tx_hash=tx_hash, block=block, chain_id=chain_id,
                 amount=t.amount, symbol=t.token_symbol, units=int(t.units),
                 property_slug=t.property_slug, source=t)
    return tx_hash


def _move_units(t: UnitTransfer, recipient) -> str:
    from apps.chain import service as chain_service
    from apps.investments.services import record_acquisition_cost
    from apps.lp.market_services import NotDeployedError, _deployed_contract, _recompute_position
    from apps.wallets.services import load_custodial_signer

    sender_wallet, pos = _wallet_position(t.sender, t.property_slug, lock=True)
    if pos is None or int(pos.locked_amount) < t.units or int(pos.token_amount) < t.units:
        raise DeliveryError("The sender no longer holds these units.")
    recipient_wallet, _c = get_or_create_custodial_wallet(recipient)

    try:
        contract = _deployed_contract(t.property_slug)
    except NotDeployedError:
        tx_hash = f"offchain:{t.pk}"
        block = chain_id = None
    else:
        signer = load_custodial_signer(sender_wallet)
        try:
            result = chain_service.transfer(contract, signer, recipient_wallet.wallet_address, t.units)
        finally:
            del signer
        tx_hash, block, chain_id = result["tx_hash"], result.get("block_number"), result.get("chain_id")

    pos.token_amount = int(pos.token_amount) - t.units
    pos.locked_amount = max(0, int(pos.locked_amount) - t.units)
    _recompute_position(pos, t.property_slug)
    if pos.token_amount == 0:
        pos.status = OwnershipToken.Status.SOLD
    pos.save()

    rpos, _c = OwnershipToken.objects.select_for_update().get_or_create(
        wallet=recipient_wallet, property_id=t.property_slug,
        defaults={"property_name": t.property_name, "token_symbol": t.token_symbol, "token_amount": 0},
    )
    rpos.token_amount = int(rpos.token_amount) + t.units
    rpos.status = OwnershipToken.Status.ACTIVE
    _recompute_position(rpos, t.property_slug)
    rpos.save()

    acquired = record_acquisition_cost(
        user=recipient, property_slug=t.property_slug, property_name=t.property_name,
        token_symbol=t.token_symbol, token_amount=t.units, amount_paid=t.amount,
        wallet=recipient_wallet, source=COST_SOURCE[t.kind],
    )
    if acquired is not None:
        # Control Center DF-11: the recipient's certificate points at the transfer that made it.
        from apps.certificates.models import Certificate

        cert_ids = list(Certificate.objects.filter(investment=acquired, transfer__isnull=True)
                        .values_list("pk", flat=True))
        Certificate.objects.filter(pk__in=cert_ids).update(transfer=t)
        from apps.control.audit import log_update

        for cid in cert_ids:
            log_update(Certificate, cid, {"transfer_id": (None, str(t.pk))}, note=f"issued for transfer {t.reference}")
    from apps.wallets.chain_log import log_transfer

    log_transfer(sender_wallet, recipient_wallet, tx_hash=tx_hash, block=block, chain_id=chain_id,
                 amount=t.amount, symbol=t.token_symbol, units=int(t.units),
                 property_slug=t.property_slug, source=t)
    return tx_hash


def deliver(transfer_id) -> str:
    """Hand a due transfer over (or park it until the recipient verifies). Returns its status."""
    User = _user_model()
    with transaction.atomic():
        t = UnitTransfer.objects.select_for_update().select_related("sender").get(pk=transfer_id)
        if t.status not in UnitTransfer.OPEN:
            return t.status
        if t.deliver_on > timezone.localdate():
            return t.status
        recipient = t.recipient or User.objects.filter(email__iexact=t.recipient_email).first()
        if recipient is not None and recipient.pk != t.recipient_id:
            t.recipient = recipient
            t.save(update_fields=["recipient", "updated_at"])
        if recipient is not None and recipient.pk == t.sender_id:
            failed = "The recipient is the sender."
        elif not recipient_ready(recipient):
            if t.status != UnitTransfer.Status.WAITING:
                t.status = UnitTransfer.Status.WAITING
                if t.kind != UnitTransfer.Kind.ESTATE:
                    t.expires_at = timezone.now() + timedelta(days=int(settings.TRANSFER_CLAIM_DAYS))
                t.invited_at = timezone.now()
                t.save(update_fields=["status", "expires_at", "invited_at", "updated_at"])
                notify(t.sender, NotificationType.TRANSFER_WAITING,
                       params={"what": describe(t), "kind": KIND_LABEL[t.kind],
                               "recipient": t.recipient_name or t.recipient_email,
                               "days": settings.TRANSFER_CLAIM_DAYS, "page": page_for(t)},
                       action_url=page_for(t))
                _send_invite(t, recipient)
            return t.status
        else:
            failed = ""
            try:
                with transaction.atomic():
                    if t.plan_id:
                        t.tx_hash = _move_plan_units(t, recipient)
                    elif t.asset == UnitTransfer.Asset.UNITS:
                        t.tx_hash = _move_units(t, recipient)
                    else:
                        credit_user_balance(
                            recipient, t.amount, source=f"{t.kind}_received", reference=str(t.pk),
                            memo=f"{KIND_LABEL[t.kind].capitalize()} {t.reference} from {display_name(t.sender)}",
                        )
                    t.status = UnitTransfer.Status.DELIVERED
                    t.delivered_at = timezone.now()
                    t.save(update_fields=["status", "delivered_at", "tx_hash", "updated_at"])
                    _after_delivery(t, recipient)
            except (ChainError, DeliveryError) as exc:
                log.exception("Transfer %s could not be delivered", t.reference)
                failed = str(exc) or "The transfer could not be completed."
        if failed:
            t.refresh_from_db()
            _close(t, UnitTransfer.Status.FAILED, failed)
        return t.status


def _after_delivery(t: UnitTransfer, recipient) -> None:
    params = {"what": describe(t), "kind": KIND_LABEL[t.kind], "sender": display_name(t.sender),
              "recipient": t.recipient_name or t.recipient_email, "message": t.message or "",
              "page": page_for(t)}
    notify(recipient, NotificationType.TRANSFER_RECEIVED, params=params,
           action_url=("/installments" if t.plan_id else
                       "/portfolio" if t.asset == UnitTransfer.Asset.UNITS else "/wallet"))
    if t.kind != UnitTransfer.Kind.ESTATE:
        notify(t.sender, NotificationType.TRANSFER_DELIVERED, params=params, action_url=page_for(t))
    if t.family_account_id:
        from apps.family.models import FamilyAccount, FamilyTransaction

        from apps.control.audit import log_update

        before = FamilyAccount.objects.filter(pk=t.family_account_id).values_list("total_transferred", flat=True).first()
        FamilyAccount.objects.filter(pk=t.family_account_id).update(
            total_transferred=F("total_transferred") + t.amount)
        if before is not None:
            log_update(FamilyAccount, t.family_account_id, {"total_transferred": (before, before + t.amount)},
                       note=f"transfer {t.reference} delivered")
        for ftx in FamilyTransaction.objects.filter(reference_number=t.reference).exclude(status="completed"):
            ftx.status = "completed"
            ftx.save(update_fields=["status"])


def deliver_safely(transfer_id) -> str:
    try:
        return deliver(transfer_id)
    except Exception:
        log.exception("Delivering transfer %s crashed; it stays open for the next run", transfer_id)
        return "error"


def _close(t: UnitTransfer, status: str, reason: str) -> None:
    """Cancel / expire / fail an open transfer and return the hold to the sender (once)."""
    with transaction.atomic():
        t = UnitTransfer.objects.select_for_update().get(pk=t.pk)
        if t.status not in UnitTransfer.OPEN:
            return
        _release_hold(t)
        t.status = status
        t.closed_reason = reason[:300]
        t.save(update_fields=["status", "closed_reason", "updated_at"])
        if t.family_account_id:
            from apps.family.models import FamilyTransaction

            for ftx in FamilyTransaction.objects.filter(reference_number=t.reference).exclude(status="failed"):
                ftx.status = "failed"
                ftx.save(update_fields=["status"])
        if t.kind != UnitTransfer.Kind.ESTATE:
            notify(t.sender, NotificationType.TRANSFER_RETURNED,
                   params={"what": describe(t), "kind": KIND_LABEL[t.kind],
                           "recipient": t.recipient_name or t.recipient_email, "reason": reason},
                   action_url=page_for(t))


def cancel(transfer_id, user) -> UnitTransfer:
    t = UnitTransfer.objects.filter(pk=transfer_id, sender=user).first()
    if t is None:
        raise NotFound("Transfer not found.")
    if t.kind == UnitTransfer.Kind.ESTATE:
        raise PermissionDenied("An inheritance can't be cancelled.")
    if t.status not in UnitTransfer.OPEN:
        raise ValidationError({"code": "not_open", "detail": "This transfer is already closed."})
    _close(t, UnitTransfer.Status.CANCELLED, "Cancelled by the sender.")
    t.refresh_from_db()
    return t


def release_waiting(user) -> int:
    """The user just verified their email or KYC: deliver what is waiting for them."""
    if not recipient_ready(user):
        return 0
    ids = list(UnitTransfer.objects.filter(
        status=UnitTransfer.Status.WAITING, recipient_email__iexact=user.email,
    ).values_list("pk", flat=True))
    return sum(1 for pk in ids if deliver_safely(pk) == UnitTransfer.Status.DELIVERED)


def release_waiting_on_commit(user) -> None:
    transaction.on_commit(lambda: release_waiting(user))


# --------------------------------------------------------------------------- #
# Cron (manage.py process_transfers)
# --------------------------------------------------------------------------- #
def remind_upcoming(today=None) -> int:
    today = today or timezone.localdate()
    horizon = today + timedelta(days=int(settings.GIFT_REMINDER_DAYS))
    n = 0
    for t in UnitTransfer.objects.filter(
        status=UnitTransfer.Status.SCHEDULED, kind=UnitTransfer.Kind.GIFT,
        reminder_sent_at__isnull=True, deliver_on__gt=today, deliver_on__lte=horizon,
    ).select_related("sender"):
        notify(t.sender, NotificationType.GIFT_REMINDER,
               params={"what": describe(t), "recipient": t.recipient_name or t.recipient_email,
                       "date": t.deliver_on.isoformat()},
               action_url="/transfers")
        UnitTransfer.objects.filter(pk=t.pk).update(reminder_sent_at=timezone.now())
        n += 1
    return n


def deliver_due(today=None) -> dict:
    today = today or timezone.localdate()
    out = {"delivered": 0, "waiting": 0, "failed": 0}
    for pk in UnitTransfer.objects.filter(
        status__in=UnitTransfer.OPEN, deliver_on__lte=today,
    ).values_list("pk", flat=True):
        st = deliver_safely(pk)
        if st in out:
            out[st] += 1
    return out


def expire_unclaimed(now=None) -> int:
    now = now or timezone.now()
    n = 0
    for t in UnitTransfer.objects.filter(
        status=UnitTransfer.Status.WAITING, expires_at__lt=now,
    ).exclude(kind=UnitTransfer.Kind.ESTATE):
        _close(t, UnitTransfer.Status.EXPIRED,
               f"Not received within {settings.TRANSFER_CLAIM_DAYS} days — returned to you.")
        n += 1
    return n


# --------------------------------------------------------------------------- #
# Inheritance
# --------------------------------------------------------------------------- #
_CERT_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _new_certificate_number() -> str:
    while True:
        raw = "".join(secrets.choice(_CERT_ALPHABET) for _ in range(8))
        number = f"CPB-{raw[:4]}-{raw[4:]}"
        if not (EstateCertificate.objects.filter(number=number).exists()
                or Beneficiary.objects.filter(certificate_no=number).exists()):
            return number


# --- the beneficiary register (the same as Capimax PropShare's) --------------- #
# A copy of an identity document: a photo or a PDF, checked by its first bytes too.
_ID_UPLOAD_TYPES = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
                    "webp": "image/webp"}
_ID_MAX_BYTES = 10 * 1024 * 1024


def _clean(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _latin(text: str | None) -> str:
    """`text` when the certificate can print it in Latin letters (as on a passport), else ""."""
    import unicodedata

    kept, lost = [], False
    for ch in unicodedata.normalize("NFKC", text or ""):
        try:
            ch.encode("cp1252")
            kept.append(ch)
        except UnicodeEncodeError:
            lost = lost or ch.isalnum()
    out = " ".join("".join(kept).split())
    return "" if lost else out


def register_closed(holder) -> bool:
    """True once a claim on this holder was approved: the register is what it was that day."""
    return EstateClaim.objects.filter(holder=holder, status=EstateClaim.Status.APPROVED).exists()


def _require_open(holder) -> None:
    if register_closed(holder):
        raise ValidationError({"detail": "This register is closed: a transfer event was recorded for this "
                                         "account."})
    if EstateClaim.objects.filter(holder=holder, status=EstateClaim.Status.SUBMITTED).exists():
        raise ValidationError({"detail": "An inheritance claim is under review."})


def has_verified_account(b: Beneficiary) -> bool:
    """The person's email belongs to an account with a verified email and approved KYC."""
    if not b.email:
        return False
    user = _user_model().objects.filter(email__iexact=b.email).first()
    return recipient_ready(user)


def _scope(raw) -> list[str]:
    given = raw if isinstance(raw, list) else []
    scope = list(dict.fromkeys(s for s in given if s in Beneficiary.SCOPES))
    return scope or ["ownership"]


def _percent(holder, value, exclude=None) -> Decimal:
    try:
        pct = int(value or 0)
    except (TypeError, ValueError):
        raise ValidationError({"detail": "Allocation must be 0–100%."})
    if pct < 0 or pct > 100:
        raise ValidationError({"detail": "Allocation must be 0–100%."})
    others = Beneficiary.objects.filter(holder=holder)
    if exclude is not None:
        others = others.exclude(pk=exclude.pk)
    if (others.aggregate(t=Sum("percent"))["t"] or 0) + pct > 100:
        raise ValidationError({"detail": "Total beneficiary allocation cannot exceed 100%."})
    return Decimal(pct)


def _email(holder, value, exclude=None) -> str:
    from django.core.validators import validate_email
    from django.core.exceptions import ValidationError as DjangoValidationError

    email = _clean(value, 254).lower()
    if not email:
        return ""
    try:
        validate_email(email)
    except DjangoValidationError:
        raise ValidationError({"detail": "Enter a valid email address, or leave it empty."})
    if email == (holder.email or "").lower():
        raise ValidationError({"detail": "You can't name yourself."})
    taken = Beneficiary.objects.filter(holder=holder, email__iexact=email)
    if exclude is not None:
        taken = taken.exclude(pk=exclude.pk)
    if taken.exists():
        raise ValidationError({"detail": f"{email} is already in your register."})
    return email


def _printed(b: Beneficiary) -> dict:
    """What the certificate prints from a record."""
    return {"full_name": b.full_name, "relationship": b.relationship, "email": b.email,
            "percent": int(b.percent or 0), "role": b.role, "id_type": b.id_type, "id_number": b.id_number,
            "scope": list(b.scope or []), "trigger": b.trigger}


def _apply(b: Beneficiary, holder, data: dict, *, creating: bool) -> None:
    if creating or "full_name" in data:
        name = _clean(data.get("full_name"), 200)
        if not name:
            raise ValidationError({"detail": "Full name is required."})
        b.full_name = name
    if creating or data.get("percent") is not None:
        b.percent = _percent(holder, data.get("percent"), None if creating else b)
    if creating or "email" in data:
        b.email = _email(holder, data.get("email"), None if creating else b)
    for field, limit in (("relationship", 80), ("phone", 40), ("id_number", 80)):
        if creating or field in data:
            setattr(b, field, _clean(data.get(field), limit))
    if creating or "notes" in data:
        b.notes = str(data.get("notes") or "").strip()[:2000]
    if creating or "role" in data:
        b.role = data.get("role") if data.get("role") in Beneficiary.Role.values else Beneficiary.Role.BENEFICIARY
    if creating or "id_type" in data:
        b.id_type = _clean(data.get("id_type"), 40) or "Passport"
    if creating or "scope" in data:
        b.scope = _scope(data.get("scope"))
    if creating or "trigger" in data:
        b.trigger = data.get("trigger") if data.get("trigger") in Beneficiary.Trigger.values \
            else Beneficiary.Trigger.DEATH


def add_beneficiary(holder, data: dict) -> Beneficiary:
    with transaction.atomic():
        _user_model().objects.select_for_update().filter(pk=holder.pk).first()  # one change at a time
        _require_open(holder)
        b = Beneficiary(holder=holder)
        _apply(b, holder, data, creating=True)
        b.certificate_no = _new_certificate_number()
        b.save()
    return b


def _owned(holder, beneficiary_id) -> Beneficiary:
    b = Beneficiary.objects.filter(holder=holder, pk=beneficiary_id).first()
    if b is None:
        raise NotFound("Beneficiary not found.")
    return b


def update_beneficiary(holder, beneficiary_id, data: dict) -> Beneficiary:
    """Only the fields sent change; every change to what the certificate prints raises `version`,
    so an older copy can be told from the current one."""
    with transaction.atomic():
        _user_model().objects.select_for_update().filter(pk=holder.pk).first()
        _require_open(holder)
        b = _owned(holder, beneficiary_id)
        before = _printed(b)
        _apply(b, holder, data, creating=False)
        if _printed(b) != before:
            b.version = (b.version or 1) + 1
        b.save()
    return b


def remove_beneficiary(holder, beneficiary_id) -> None:
    with transaction.atomic():
        _require_open(holder)
        b = _owned(holder, beneficiary_id)
        files = [d.file for d in b.documents.all()]
        b.delete()
        transaction.on_commit(lambda: [f.delete(save=False) for f in files])


def add_document(holder, beneficiary_id, upload) -> Beneficiary:
    """Keep a copy of the person's identity document with their record (at most 4 files)."""
    import os

    from .models import BeneficiaryDocument

    _require_open(holder)
    b = _owned(holder, beneficiary_id)
    if b.documents.count() >= Beneficiary.MAX_DOCUMENTS:
        raise ValidationError({"detail": f"At most {Beneficiary.MAX_DOCUMENTS} files per person. Remove one first."})
    if not upload or not upload.size:
        raise ValidationError({"detail": "The file is empty."})
    if upload.size > _ID_MAX_BYTES:
        raise ValidationError({"detail": "The file is larger than 10 MB."})
    name = os.path.basename(upload.name or "document")[:200]
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    head = upload.read(12)
    upload.seek(0)
    looks_right = {"pdf": head.startswith(b"%PDF"), "png": head.startswith(b"\x89PNG"),
                   "jpg": head.startswith(b"\xff\xd8"), "jpeg": head.startswith(b"\xff\xd8"),
                   "webp": head.startswith(b"RIFF") and head[8:12] == b"WEBP"}
    if ext not in _ID_UPLOAD_TYPES or not looks_right[ext]:
        raise ValidationError({"detail": "Upload a photo (JPG, PNG or WebP) or a PDF."})
    BeneficiaryDocument.objects.create(beneficiary=b, file=upload, filename=name,
                                       content_type=_ID_UPLOAD_TYPES[ext], size=upload.size)
    b.save(update_fields=["updated_at"])
    return b


def get_document(holder, beneficiary_id, document_id):
    b = _owned(holder, beneficiary_id)
    doc = b.documents.filter(pk=document_id).first()
    if doc is None:
        raise NotFound("File not found.")
    return doc


def remove_document(holder, beneficiary_id, document_id) -> Beneficiary:
    _require_open(holder)
    doc = get_document(holder, beneficiary_id, document_id)
    b = doc.beneficiary
    f = doc.file
    doc.delete()
    transaction.on_commit(lambda: f.delete(save=False))
    b.save(update_fields=["updated_at"])
    return b


def claim_url(certificate_no: str = "") -> str:
    base = f"{settings.FRONTEND_URL.rstrip('/')}/inheritance-claim"
    return f"{base}?certificate={certificate_no}" if certificate_no else base


def certificate_pdf(holder, beneficiary_id) -> tuple[str, bytes]:
    """(file name, PDF) of one person's certificate: what the register says about them today. The
    name is stated in Latin letters, as on the person's passport, and it must identify them, so their
    identity document number must be on the record."""
    from apps.reports.brand import day, holder_for
    from apps.reports.doc_lang import is_rtl, tr

    from .certificate import render

    b = _owned(holder, beneficiary_id)
    name = _latin(b.full_name)
    if not name:
        raise ValidationError({"code": "certificate_latin_name", "detail": (
            "The certificate states the name in Latin letters. Edit this person and write their full name in "
            "Latin letters, exactly as in their passport or identity card.")})
    id_number = _latin(b.id_number)
    if not id_number:
        raise ValidationError({"code": "certificate_needs_id", "detail": (
            "Add this person's identity document number first (Edit), so the certificate identifies them.")})
    owner = holder_for(holder).name
    role = b.get_role_display()
    pct = int(b.percent or 0)
    share = tr(f"with an allocation of {pct}%,") if pct > 0 else tr("with no share allocated,")
    scope = _scope(b.scope)
    coverage = tr(Beneficiary.SCOPES["portfolio"]) if "portfolio" in scope \
        else "، ".join(tr(Beneficiary.SCOPES[s]) for s in scope) if is_rtl() \
        else ", ".join(tr(Beneficiary.SCOPES[s]) for s in scope)
    site = claim_url().split("://", 1)[-1]
    pdf = render(
        beneficiary=name, holder=owner, role=tr(role),
        designation=f"{tr(f'as {role.lower()},')} {share}", relationship=b.relationship or "-",
        id_type=tr(_latin(b.id_type) or "-"), id_number=id_number,
        allocation=tr(f"{pct}%" if pct > 0 else "No share allocated"), coverage=coverage,
        condition=tr(b.get_trigger_display()), email=_latin(b.email) or "-", certificate_no=b.certificate_no,
        issued=day(timezone.localdate()), version=b.version or 1, claim_url=claim_url(b.certificate_no),
        claim_site=site,
    )
    return f"beneficiary-certificate-{b.certificate_no}.pdf", pdf


def submit_claim(claimant, *, certificate_number, death_certificate, date_of_death=None,
                 notes="") -> EstateClaim:
    from apps.notifications.admin_alerts import notify_admins

    if not recipient_ready(claimant):
        raise PermissionDenied("Verify your email and identity (KYC) before submitting a claim.")
    number = (certificate_number or "").strip()
    # the person's own certificate; staff compare the claimant's identity with the copy on record
    ben = Beneficiary.objects.select_related("holder").filter(certificate_no__iexact=number).first() \
        if number else None
    if ben is None and number:
        # an older certificate for the holder's whole list: the claimant must be named with their email
        old = EstateCertificate.objects.filter(number__iexact=number).first()
        ben = Beneficiary.objects.select_related("holder").filter(
            holder=old.holder, email__iexact=claimant.email).first() if old else None
    if ben is None or ben.holder_id == claimant.pk:
        raise NotFound("No beneficiary designation matches this certificate number.")
    holder = ben.holder
    if EstateClaim.objects.filter(holder=holder, status=EstateClaim.Status.SUBMITTED).exists():
        raise ValidationError({"code": "claim_open", "detail": "A claim for this holder is already under review."})
    if register_closed(holder):
        raise ValidationError({"code": "claim_closed", "detail": "A claim on this holder was already approved."})
    claim = EstateClaim.objects.create(
        holder=holder, claimant=claimant, beneficiary=ben, certificate_number=number.upper(),
        death_certificate=death_certificate, date_of_death=date_of_death, notes=(notes or "")[:1000],
    )
    notify_admins("estate_claim", obj=claim,
                  summary=f"{claimant.email} submitted an inheritance claim on {claim.certificate_number}.")
    return claim


def approve_claim(claim_id, admin) -> EstateClaim:
    """Distribute the holder's free units and wallet to the beneficiaries, then close the account."""
    with transaction.atomic():
        claim = EstateClaim.objects.select_for_update().select_related("holder").get(pk=claim_id)
        if claim.status != EstateClaim.Status.SUBMITTED:
            raise ValidationError({"detail": f"This claim is already {claim.status}."})
        holder = claim.holder
        bens = list(Beneficiary.objects.filter(holder=holder))
        if not bens:
            raise ValidationError({"detail": "The holder has no beneficiaries."})
        # where each person's share goes: their email on record, or the claimant's own account when the
        # claimant is that person; someone with neither keeps their share with the estate (noted)
        to = {b.pk: b.email or (claim.claimant.email if claim.beneficiary_id == b.pk else "") for b in bens}
        unreachable = [b for b in bens if not to[b.pk] and b.percent > 0]
        pcts = [b.percent if to[b.pk] else Decimal("0") for b in bens]
        # the wallet only for those whose coverage includes Wallet Balance or Full Portfolio
        cash_pcts = [p if b.covers_wallet else Decimal("0") for b, p in zip(bens, pcts)]
        kept = [f"the share of {b.full_name} (no email on record)" for b in unreachable]
        wallet = UserWallet.objects.filter(user=holder).first()
        positions = list(OwnershipToken.objects.filter(
            wallet=wallet, status=OwnershipToken.Status.ACTIVE, token_amount__gt=0,
        )) if wallet else []
        for pos in positions:
            free = free_units(holder, pos.property_id, pos)
            shares = hamilton(free, pcts)
            for b, n in zip(bens, shares):
                if n > 0:
                    create_transfer(kind=UnitTransfer.Kind.ESTATE, asset=UnitTransfer.Asset.UNITS,
                                    sender=holder, recipient_email=to[b.pk], recipient_name=b.full_name,
                                    property_slug=pos.property_id, units=n, estate_claim=claim)
            left = int(pos.token_amount) - sum(shares)
            if left:
                kept.append(f"{left} unit(s) of {pos.property_name}")
        bal = UserBalance.objects.filter(user=holder).first()
        cents = int((Decimal(bal.current_balance or 0) * 100)) if bal else 0
        cash_shares = hamilton(cents, cash_pcts)
        for b, c in zip(bens, cash_shares):
            if c > 0:
                create_transfer(kind=UnitTransfer.Kind.ESTATE, asset=UnitTransfer.Asset.CASH,
                                sender=holder, recipient_email=to[b.pk], recipient_name=b.full_name,
                                amount=Decimal(c) / 100, estate_claim=claim)
        if cents - sum(cash_shares):
            kept.append(f"${Decimal(cents - sum(cash_shares)) / 100:,.2f} of the wallet")
        holder.is_active = False
        holder.save(update_fields=["is_active"])
        claim.status = EstateClaim.Status.APPROVED
        claim.decided_by = admin
        claim.decided_at = timezone.now()
        claim.decision_note = ("Not distributed (locked in plans/listings, shares under 100%, or not covered): "
                               + "; ".join(kept)) if kept else "Fully distributed."
        claim.save(update_fields=["status", "decided_by", "decided_at", "decision_note"])
        notify(claim.claimant, NotificationType.ESTATE_CLAIM_DECIDED,
               params={"decision": "approved", "number": claim.certificate_number, "note": ""},
               action_url="/portfolio")
    return claim


def reject_claim(claim_id, admin, note="") -> EstateClaim:
    with transaction.atomic():
        claim = EstateClaim.objects.select_for_update().get(pk=claim_id)
        if claim.status != EstateClaim.Status.SUBMITTED:
            raise ValidationError({"detail": f"This claim is already {claim.status}."})
        claim.status = EstateClaim.Status.REJECTED
        claim.decided_by = admin
        claim.decided_at = timezone.now()
        claim.decision_note = (note or claim.decision_note or "")[:1000]
        claim.save(update_fields=["status", "decided_by", "decided_at", "decision_note"])
        notify(claim.claimant, NotificationType.ESTATE_CLAIM_DECIDED,
               params={"decision": "rejected", "number": claim.certificate_number,
                       "note": claim.decision_note or ""},
               action_url="/family-investment")
    return claim
