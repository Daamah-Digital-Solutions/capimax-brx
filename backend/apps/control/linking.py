"""
Record linking that has no better home: certificates (DF-11), support tickets (DF-12),
platform bank accounts on money movements (DF-05), broker commission payment (DF-08),
reserved balance (DF-03). Each has a live hook (signals.py) and a history backfill.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from django.apps import apps
from django.db import transaction
from django.db.models import Sum

from .hooks import after_commit

ZERO = Decimal("0")


# --------------------------------------------------------------------------- #
# DF-11 — certificates ↔ property + unit transfer
# --------------------------------------------------------------------------- #
def certificate_pre_save(sender, instance, **kwargs):
    if instance.property_id is None and instance.investment_id:
        inv = apps.get_model("investments", "Investment").objects.filter(pk=instance.investment_id).only("property_id").first()
        if inv:
            instance.property_id = inv.property_id


def backfill_certificates() -> dict:
    Certificate = apps.get_model("certificates", "Certificate")
    UnitTransfer = apps.get_model("transfers", "UnitTransfer")
    out = {"property": 0, "transfer": 0}
    for c in Certificate.objects.filter(property__isnull=True, investment__isnull=False).select_related("investment"):
        Certificate.objects.filter(pk=c.pk).update(property_id=c.investment.property_id)
        out["property"] += 1
    from apps.transfers.services import COST_SOURCE

    methods = list(COST_SOURCE.values())
    for c in Certificate.objects.filter(transfer__isnull=True, investment__payment_method__in=methods).select_related("investment"):
        inv = c.investment
        t = (UnitTransfer.objects.filter(
            recipient_id=inv.user_id, property_slug=inv.property.slug, units=inv.token_amount,
            status="delivered",
            delivered_at__gte=inv.created_at - dt.timedelta(minutes=2),
            delivered_at__lte=inv.created_at + dt.timedelta(minutes=2),
        ).order_by("delivered_at").first())
        if t:
            Certificate.objects.filter(pk=c.pk).update(transfer=t)
            out["transfer"] += 1
    return out


# --------------------------------------------------------------------------- #
# DF-12 — support tickets: first response, close date
# --------------------------------------------------------------------------- #
CLOSED_STATES = {"resolved", "closed"}


def ticket_pre_save(sender, instance, **kwargs):
    from django.utils import timezone

    status = (getattr(instance, "status", "") or "").lower()
    if status in CLOSED_STATES and not instance.closed_at:
        instance.closed_at = timezone.now()
    elif status and status not in CLOSED_STATES and instance.closed_at:
        instance.closed_at = None  # reopened


def ticket_message_saved(sender, instance, created=False, **kwargs):
    """The first staff reply on a ticket stamps its first response time."""
    if not created:
        return
    if not instance.is_staff:
        return
    Ticket = apps.get_model("support", "SupportTicket")
    Ticket.objects.filter(pk=instance.ticket_id, first_response_at__isnull=True).update(
        first_response_at=instance.created_at)


def backfill_tickets() -> dict:
    """First response = the first staff reply. For tickets resolved before the Control Center
    existed the close time was never recorded: their last-change time is used (documented in
    the data dictionary as the historical close-date rule)."""
    from django.db.models import Min

    Ticket = apps.get_model("support", "SupportTicket")
    Msg = apps.get_model("support", "SupportTicketMessage")
    out = {"first_response": 0, "closed_at": 0}
    firsts = dict(Msg.objects.filter(is_staff=True).values("ticket_id")
                  .annotate(t=Min("created_at")).values_list("ticket_id", "t"))
    for tid, t in firsts.items():
        out["first_response"] += Ticket.objects.filter(pk=tid, first_response_at__isnull=True).update(first_response_at=t)
    for t in Ticket.objects.filter(status__in=CLOSED_STATES, closed_at__isnull=True):
        Ticket.objects.filter(pk=t.pk).update(closed_at=t.updated_at)
        out["closed_at"] += 1
    return out


# --------------------------------------------------------------------------- #
# DF-05 — platform bank accounts on deposits / withdrawals
# --------------------------------------------------------------------------- #
def default_account(kind: str):
    Acc = apps.get_model("control", "PlatformBankAccount")
    flag = "is_default_deposit" if kind == "deposit" else "is_default_payout"
    return Acc.objects.filter(is_active=True, **{flag: True}).first()


def bank_money_pre_save(sender, instance, **kwargs):
    """A bank deposit / bank withdrawal is booked to the default platform account of its
    direction unless staff already chose one. A withdrawal paid through Stripe Connect leaves
    the Stripe balance, not a bank account, so it carries no platform bank account."""
    label = sender._meta.label_lower
    if label == "wallets.withdrawal" and getattr(instance, "provider", "") == "stripe":
        if instance.platform_account_id:
            instance.platform_account = None
            if instance.pk and not instance._state.adding:
                sender._base_manager.filter(pk=instance.pk).update(platform_account=None)
        return
    if instance.platform_account_id:
        return
    if label == "wallets.deposit" and getattr(instance, "payment_method", "") == "bank":
        acc = default_account("deposit")
    elif label == "wallets.withdrawal" and getattr(instance, "method", "") == "bank":
        acc = default_account("payout")
    elif label == "lp.lptransaction" and getattr(instance, "withdrawal_method", "") == "bank":
        acc = default_account("payout")
    else:
        return
    if acc:
        instance.platform_account = acc


# --------------------------------------------------------------------------- #
# DF-03 — reserved balance = money held for withdrawals not yet paid out. The request already
# debited current_balance, so reserved is held ON TOP of it: total = current + reserved.
# --------------------------------------------------------------------------- #
def refresh_reserved(user_id) -> None:
    Withdrawal = apps.get_model("wallets", "Withdrawal")
    UserBalance = apps.get_model("wallets", "UserBalance")
    held = (Withdrawal.objects.filter(user_id=user_id, status__in=("pending", "processing"))
            .aggregate(s=Sum("amount"))["s"]) or ZERO
    from . import audit

    with audit.suspended():
        UserBalance.objects.filter(user_id=user_id).exclude(reserved=held).update(reserved=held)


def withdrawal_saved(sender, instance, **kwargs):
    uid = instance.user_id
    after_commit(lambda: refresh_reserved(uid), "reserved balance")
    bid = _broker_user(uid)
    if bid:
        after_commit(lambda: settle_commissions_fifo(bid), "commission FIFO")


# --------------------------------------------------------------------------- #
# DF-08 — commissions paid FIFO against the broker's completed withdrawals
# --------------------------------------------------------------------------- #
def _broker_user(user_id):
    BrokerProfile = apps.get_model("broker", "BrokerProfile")
    b = BrokerProfile.objects.filter(user_id=user_id).only("id").first()
    return b.pk if b else None


def settle_commissions_fifo(broker_id) -> int:
    """Walk the broker's completed withdrawals oldest first and apply them to the commissions
    oldest first. A commission is "paid" once withdrawals cover it in full; `paid_amount`
    shows partial cover. Commissions finance marked paid by hand (payout reference, no
    withdrawal) are left as they are and consume no withdrawal money. Returns rows changed."""
    from django.utils import timezone

    BrokerCommission = apps.get_model("broker", "BrokerCommission")
    BrokerProfile = apps.get_model("broker", "BrokerProfile")
    Withdrawal = apps.get_model("wallets", "Withdrawal")
    broker = BrokerProfile.objects.filter(pk=broker_id).first()
    if not broker:
        return 0
    wds = list(Withdrawal.objects.filter(user_id=broker.user_id, status="completed")
               .order_by("processed_at", "created_at"))
    pool = [[w, Decimal(w.amount)] for w in wds]
    changed = 0
    from . import audit

    with transaction.atomic(), audit.suspended():
        rows = list(BrokerCommission.objects.select_for_update().filter(broker_id=broker_id)
                    .order_by("created_at", "id"))
        for c in rows:
            manual = c.status == "paid" and c.paid_via_withdrawal_id is None and c.payout_reference
            if manual:
                continue
            need = Decimal(c.commission)
            covered, last = ZERO, None
            while need > covered and pool:
                w, left = pool[0]
                take = min(left, need - covered)
                covered += take
                last = w
                pool[0][1] = left - take
                if pool[0][1] <= 0:
                    pool.pop(0)
            new_status = c.status
            if covered >= need and need > 0:
                new_status = "paid"
            elif c.status == "paid":  # a withdrawal was reversed: back to its prior state
                new_status = "approved" if c.approved_at else "accrued"
            new = dict(paid_amount=covered, status=new_status,
                       paid_via_withdrawal=last if new_status == "paid" else None,
                       paid_at=(c.paid_at or (last.processed_at if last else None) or timezone.now())
                       if new_status == "paid" else None)
            if any(getattr(c, k) != v for k, v in new.items()):
                for k, v in new.items():
                    setattr(c, k, v)
                c.save(update_fields=list(new))
                changed += 1
    return changed


def commission_saved(sender, instance, created=False, **kwargs):
    if created:
        bid = instance.broker_id
        after_commit(lambda: settle_commissions_fifo(bid), "commission FIFO")


def backfill_commissions() -> int:
    BrokerProfile = apps.get_model("broker", "BrokerProfile")
    return sum(settle_commissions_fifo(b) for b in BrokerProfile.objects.values_list("pk", flat=True))


def backfill_reserved() -> int:
    UserBalance = apps.get_model("wallets", "UserBalance")
    n = 0
    for uid in UserBalance.objects.values_list("user_id", flat=True):
        refresh_reserved(uid)
        n += 1
    return n


def _mask(value: str) -> str:
    v = (value or "").replace(" ", "")
    return ("•••• " + v[-4:]) if len(v) > 4 else ("••••" if v else "")


def seed_platform_accounts() -> int:
    """Register the platform's client-money receiving account from the existing bank-transfer
    top-up settings (BANK_DEPOSIT_*), encrypted at rest + masked for display. Idempotent;
    staff add further accounts (operating, payouts…) from the panel."""
    from django.conf import settings

    from apps.wallets.keys import get_key_manager

    Acc = apps.get_model("control", "PlatformBankAccount")
    number = getattr(settings, "BANK_DEPOSIT_ACCOUNT_NUMBER", "") or ""
    iban = getattr(settings, "BANK_DEPOSIT_IBAN", "") or ""
    if not (number or iban):
        return 0
    if Acc.objects.filter(code="client-money-main").exists():
        return 0
    km = get_key_manager()
    Acc.objects.create(
        code="client-money-main", label="Client money — bank transfer top-ups",
        bank_name=getattr(settings, "BANK_DEPOSIT_BANK_NAME", "") or "",
        account_holder=getattr(settings, "BANK_DEPOSIT_ACCOUNT_NAME", "") or "",
        account_number_masked=_mask(number), iban_masked=_mask(iban),
        account_number_encrypted=km.encrypt(number) if number else "",
        iban_encrypted=km.encrypt(iban) if iban else "",
        swift=getattr(settings, "BANK_DEPOSIT_SWIFT", "") or "",
        purpose="client_money", is_default_deposit=True, is_default_payout=True,
    )
    return 1


def backfill_platform_accounts() -> dict:
    out = {}
    for label, field, value in (("wallets.Deposit", "payment_method", "bank"),
                                ("wallets.Withdrawal", "method", "bank"),
                                ("lp.LPTransaction", "withdrawal_method", "bank")):
        model = apps.get_model(label)
        acc = default_account("deposit" if label == "wallets.Deposit" else "payout")
        out[label] = model.objects.filter(platform_account__isnull=True, **{field: value}).update(
            platform_account=acc) if acc else 0
    return out


# --------------------------------------------------------------------------- #
# DF-10 — unit price effective date + offering phase
# --------------------------------------------------------------------------- #
def _phase_for(price):
    Phase = apps.get_model("properties", "PropertyPhase")
    phases = Phase.objects.filter(property_id=price.property_id)
    if price.label:
        by_name = phases.filter(name__iexact=price.label.strip()).first()
        if by_name:
            return by_name
    when = (price.effective_from or price.created_at)
    if when is None:
        return None
    d = when.date()
    return phases.filter(start_date__lte=d, end_date__gte=d).order_by("number").first()


def price_pre_save(sender, instance, **kwargs):
    from django.utils import timezone

    if instance.effective_from is None:
        # A price change applies from the moment it is recorded (the buy flow reads the
        # property's current price), so the record time is its effective time.
        instance.effective_from = instance.created_at or timezone.now()
    if instance.phase_id is None:
        ph = _phase_for(instance)
        if ph:
            instance.phase = ph


def backfill_prices() -> dict:
    Price = apps.get_model("properties", "PropertyPrice")
    out = {"effective_from": 0, "phase": 0}
    for p in Price.objects.filter(effective_from__isnull=True):
        Price.objects.filter(pk=p.pk).update(effective_from=p.created_at)
        out["effective_from"] += 1
    for p in Price.objects.filter(phase__isnull=True):
        ph = _phase_for(p)
        if ph:
            Price.objects.filter(pk=p.pk).update(phase=ph)
            out["phase"] += 1
    return out


# --------------------------------------------------------------------------- #
# DF-02 — property ↔ developer account + real owner accounts
# --------------------------------------------------------------------------- #
def link_property_parties(prop) -> dict:
    """Link a property to the accounts that actually submitted / own it: the submitting
    user's developer profile (developer_account) and owner profile (PropertyOwnerLink).
    Never guesses from names — only real accounts are linked; anything else is set by staff."""
    out = {"developer": 0, "owner": 0}
    user = getattr(prop, "submitted_by", None)
    if user is None:
        return out
    Prop = type(prop)
    dev = getattr(user, "developer_profile", None)
    if dev is not None and prop.developer_account_id is None:
        Prop.objects.filter(pk=prop.pk).update(developer_account=dev)
        out["developer"] = 1
    owner = getattr(user, "owner_profile", None)
    if owner is not None:
        Link = apps.get_model("control", "PropertyOwnerLink")
        _obj, created = Link.objects.get_or_create(property=prop, owner=owner,
                                                   defaults={"share_percent": 100, "role": "owner"})
        out["owner"] = int(created)
    return out


def property_saved(sender, instance, **kwargs):
    if instance.submitted_by_id:
        pk = instance.pk
        def run():
            obj = sender._base_manager.filter(pk=pk).first()
            if obj is not None:
                link_property_parties(obj)
        after_commit(run, "property parties")


def backfill_property_parties() -> dict:
    Property = apps.get_model("properties", "Property")
    total = {"developer": 0, "owner": 0}
    for p in Property.objects.filter(submitted_by__isnull=False).select_related("submitted_by"):
        r = link_property_parties(p)
        total["developer"] += r["developer"]
        total["owner"] += r["owner"]
    return total


# --------------------------------------------------------------------------- #
# DF-18 — test data flag
# --------------------------------------------------------------------------- #
TEST_EMAIL_DOMAINS = ("demo.capimaxbrx.com",)  # seed_demo's DEMO_DOMAIN


def user_pre_save(sender, instance, **kwargs):
    email = (instance.email or "").lower()
    if not instance.is_test and any(email.endswith("@" + d) for d in TEST_EMAIL_DOMAINS):
        instance.is_test = True


def backfill_test_flags() -> int:
    from django.db.models import Q

    User = apps.get_model("core", "User")
    q = Q()
    for d in TEST_EMAIL_DOMAINS:
        q |= Q(email__iendswith="@" + d)
    return User.objects.filter(q, is_test=False).update(is_test=True)
