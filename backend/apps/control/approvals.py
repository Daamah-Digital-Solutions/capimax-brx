"""
DF-15 / MC-01..03 — maker-checker (dual approval) for sensitive operations.

A maker files a request (what to do + why). Nothing changes yet: the request stores the
exact payload, the values before and the expected values after. It executes only when a
DIFFERENT staff member whose role has the `approve` capability approves it; the execution
and the approval commit together, and a failure leaves the request "failed" with the error
(no partial money movement — the executor runs inside one transaction).

Kinds
-----
* balance_adjustment  — credit/debit a wallet by a stated amount (MC-02).
* manual_settlement   — settle a pending transaction by hand: approve/reject a bank deposit,
                        mark a withdrawal paid / failed-and-refunded (MC-01).
* distribution        — declare a rental distribution; the split is previewed at request
                        time and credited to investors only on approval (MC-03).
* commission_payout   — approve broker commissions or record their payout (DF-08).
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.contrib.auth import get_user_model
from django.db import models, transaction
from django.utils import timezone

from . import audit
from .models import Access, ApprovalRequest, AuditLog
from .permissions import grant_for
from .refs import ref

CENTS = Decimal("0.01")


class ApprovalError(Exception):
    """A request that cannot be filed / decided (shown to the staff member as-is)."""

    def __init__(self, message, code="invalid"):
        super().__init__(message)
        self.code = code


def _money(value, field="amount") -> Decimal:
    try:
        d = Decimal(str(value)).quantize(CENTS)
    except (InvalidOperation, TypeError, ValueError):
        raise ApprovalError(f"{field} must be a number.")
    if d <= 0:
        raise ApprovalError(f"{field} must be positive.")
    return d


def _user(user_id):
    User = get_user_model()
    u = User.objects.filter(pk=user_id).first()
    if not u:
        raise ApprovalError("Account not found.", "not_found")
    return u


def _balance_of(user) -> Decimal:
    from apps.wallets.models import UserBalance

    b = UserBalance.objects.filter(user=user).first()
    return (b.current_balance if b else Decimal("0")) or Decimal("0")


# --------------------------------------------------------------------------- #
# Executors: prepare(payload) → (target, before, after, payload)  ·  execute(req) → result
# --------------------------------------------------------------------------- #
def _prep_balance_adjustment(payload):
    user = _user(payload.get("user_id"))
    direction = payload.get("direction")
    if direction not in ("credit", "debit"):
        raise ApprovalError("direction must be credit or debit.")
    amount = _money(payload.get("amount"))
    memo = (payload.get("memo") or "").strip()[:200]
    if not memo:
        raise ApprovalError("A memo shown on the investor's statement is required.")
    current = _balance_of(user)
    after = current + amount if direction == "credit" else current - amount
    if after < 0:
        raise ApprovalError(f"The wallet holds ${current}; a ${amount} debit would make it negative.",
                            "insufficient_balance")
    clean = {"user_id": str(user.pk), "direction": direction, "amount": str(amount), "memo": memo}
    return user, {"balance": str(current)}, {"balance": str(after)}, clean


def _exec_balance_adjustment(req):
    from apps.wallets.services import InsufficientBalance, credit_user_balance, debit_user_balance

    p = req.payload
    user = _user(p["user_id"])
    writer = credit_user_balance if p["direction"] == "credit" else debit_user_balance
    try:
        bal = writer(user, Decimal(p["amount"]), source="balance_adjustment",
                     reference=str(req.pk), memo=p["memo"], link=req)
    except InsufficientBalance:
        raise ApprovalError("The wallet no longer holds enough for this debit.", "insufficient_balance")
    entry = getattr(bal, "_last_entry", None)
    amount = Decimal(p["amount"])
    # M15-T: the balance before and after AT EXECUTION — the wallet may have moved since the request was filed
    before = bal.current_balance - amount if p["direction"] == "credit" else bal.current_balance + amount
    return {"balance_before": str(before), "balance_after": str(bal.current_balance),
            "entry_id": str(entry.pk) if entry else "", "entry_ref": ref(entry) if entry else ""}


SETTLEMENT_ACTIONS = ("deposit_approve", "deposit_reject", "withdrawal_paid", "withdrawal_failed",
                      "withdrawal_pay_stripe", "lp_withdrawal_paid", "lp_withdrawal_failed", "transfer_cancel",
                      "estate_approve")
OTHER_SETTLEMENTS = ("lp_withdrawal_paid", "lp_withdrawal_failed", "transfer_cancel", "estate_approve")


def _settlement_target(action, target_id):
    """The record an LP-withdrawal / transfer / estate settlement acts on, or None."""
    if action.startswith("lp_withdrawal"):
        from apps.lp.models import LPTransaction

        return LPTransaction.objects.select_related("lp").filter(pk=target_id, tx_type="withdrawal").first()
    if action == "transfer_cancel":
        from apps.transfers.models import UnitTransfer

        return UnitTransfer.objects.filter(pk=target_id).first()
    from apps.transfers.models import EstateClaim

    return EstateClaim.objects.select_related("holder").filter(pk=target_id).first()


def _prep_other_settlement(action, payload):
    obj = _settlement_target(action, payload.get("target_id"))
    if obj is None:
        raise ApprovalError("Record not found.", "not_found")
    if action.startswith("lp_withdrawal"):
        if obj.status not in ("pending", "processing"):
            raise ApprovalError(f"This withdrawal is already {obj.status}.", "state")
        bal = obj.lp.current_balance
        before = {"status": obj.status, "lp_balance": str(bal)}
        after = ({"status": "completed", "lp_balance": str(bal)} if action == "lp_withdrawal_paid"
                 else {"status": "failed", "lp_balance": str(bal + obj.amount)})
    elif action == "transfer_cancel":
        from apps.transfers.models import UnitTransfer

        if obj.status not in UnitTransfer.OPEN or obj.kind == UnitTransfer.Kind.ESTATE:
            raise ApprovalError(f"This transfer is already {obj.status}.", "state")
        before = {"status": obj.status}
        after = {"status": "cancelled", "returned_to": "sender"}
    else:
        if obj.status != "submitted":
            raise ApprovalError(f"This claim is already {obj.status}.", "state")
        before = {"status": obj.status}
        after = {"status": "approved", "beneficiaries": obj.holder.beneficiaries.count()}
    clean = {"action": action, "target_id": str(obj.pk),
             "payout_reference": (payload.get("payout_reference") or "").strip()[:120],
             "failure_reason": (payload.get("failure_reason") or "").strip()[:300]}
    return obj, before, after, clean


def _exec_other_settlement(req):
    from rest_framework.exceptions import ValidationError

    p = req.payload
    action = p["action"]
    try:
        if action.startswith("lp_withdrawal"):
            from apps.lp.payouts import LPWithdrawalError, complete_lp_withdrawal, fail_lp_withdrawal

            try:
                tx = (complete_lp_withdrawal(p["target_id"], payout_reference=p.get("payout_reference", ""))
                      if action == "lp_withdrawal_paid"
                      else fail_lp_withdrawal(p["target_id"], reason=p.get("failure_reason") or req.reason))
            except LPWithdrawalError as exc:
                raise ApprovalError(str(exc), "state")
            return {"status": tx.status}
        if action == "transfer_cancel":
            from apps.transfers import services as tsv
            from apps.transfers.models import UnitTransfer

            t = UnitTransfer.objects.get(pk=p["target_id"])
            if t.status not in UnitTransfer.OPEN:
                raise ApprovalError(f"This transfer is already {t.status}.", "state")
            tsv._close(t, UnitTransfer.Status.CANCELLED, "Cancelled by the platform.")
            t.refresh_from_db()
            return {"status": t.status}
        from apps.transfers import services as tsv

        claim = tsv.approve_claim(p["target_id"], req.checker)
        return {"status": claim.status}
    except ValidationError as exc:
        raise ApprovalError(str(exc.detail), "state")


ACCOUNT_ACTIONS = ("deposit_approve", "withdrawal_paid", "lp_withdrawal_paid")


def _account_used(action, obj, payload):
    """C1: the platform bank account the money actually went through — the one staff name, else the one
    already recorded, else the default of that direction. Only a bank transfer goes through one."""
    from .linking import default_account
    from .models import PlatformBankAccount

    method = (getattr(obj, "payment_method", None) or getattr(obj, "withdrawal_method", None)
              or getattr(obj, "method", None) or "")
    wanted = str(payload.get("platform_account") or "").strip()
    if action not in ACCOUNT_ACTIONS or method != "bank":
        if wanted:
            raise ApprovalError("Only a bank transfer goes through a platform bank account.", "platform_account")
        return None
    if wanted:
        try:
            acc = PlatformBankAccount.objects.filter(pk=wanted, is_active=True).first()
        except Exception:  # noqa: BLE001 — a malformed id
            acc = None
        if acc is None:
            raise ApprovalError("Choose an active platform bank account.", "platform_account")
        return acc
    return obj.platform_account or default_account("deposit" if action == "deposit_approve" else "payout")


def _prep_manual_settlement(payload):
    obj, before, after, clean = _prep_settlement_core(payload)
    acc = _account_used(clean["action"], obj, payload)
    if acc is not None:
        clean["platform_account"] = str(acc.pk)
        before["platform_account"] = obj.platform_account.label if obj.platform_account_id else ""
        after["platform_account"] = acc.label
    return obj, before, after, clean


def _prep_settlement_core(payload):
    from apps.wallets.models import Deposit, Withdrawal

    action = payload.get("action")
    if action not in SETTLEMENT_ACTIONS:
        raise ApprovalError("Unknown settlement action.")
    if action in OTHER_SETTLEMENTS:
        return _prep_other_settlement(action, payload)
    target_id = payload.get("target_id")
    if action.startswith("deposit"):
        obj = Deposit.objects.filter(pk=target_id).first()
        if not obj:
            raise ApprovalError("Deposit not found.", "not_found")
        if obj.payment_method != "bank":
            raise ApprovalError("Only bank-transfer deposits are settled by hand.")
        if obj.credited or obj.status != Deposit.Status.PENDING:
            raise ApprovalError(f"This deposit is already {obj.status}.", "state")
        before = {"status": obj.status, "credited": False, "balance": str(_balance_of(obj.user))}
        if action == "deposit_approve":
            after = {"status": "completed", "credited": True,
                     "balance": str(_balance_of(obj.user) + obj.amount)}
        else:
            after = {"status": "failed", "credited": False, "balance": before["balance"]}
    else:
        obj = Withdrawal.objects.filter(pk=target_id).first()
        if not obj:
            raise ApprovalError("Withdrawal not found.", "not_found")
        if obj.status not in (Withdrawal.Status.PENDING, Withdrawal.Status.PROCESSING):
            raise ApprovalError(f"This withdrawal is already {obj.status}.", "state")
        _refuse_automatic_in_flight(obj)
        before = {"status": obj.status, "balance": str(_balance_of(obj.user))}
        if action == "withdrawal_pay_stripe":
            if obj.provider != "stripe" or obj.status != Withdrawal.Status.PENDING:
                raise ApprovalError("Only a pending Stripe withdrawal can be sent through Stripe.", "state")
            after = {"status": "paid through Stripe (sent on approval)", "balance": before["balance"]}
        elif action == "withdrawal_paid":
            after = {"status": "completed", "balance": before["balance"]}
        else:
            after = {"status": "failed", "balance": str(_balance_of(obj.user) + obj.amount)}
    clean = {"action": action, "target_id": str(obj.pk),
             "payout_reference": (payload.get("payout_reference") or "").strip()[:120],
             "failure_reason": (payload.get("failure_reason") or "").strip()[:300]}
    return obj, before, after, clean


def _refuse_automatic_in_flight(wd):
    """A Stripe withdrawal in PROCESSING is being paid by the automatic payout (the transfer may
    already have left). Settling it by hand could refund money that was also sent, so it is
    refused — the automatic payout completes or fails it itself."""
    if wd.provider == "stripe" and wd.status == "processing":
        raise ApprovalError(
            "This withdrawal is being paid automatically through Stripe right now — it can't be "
            "settled by hand. Check the Stripe dashboard; it completes or fails on its own.",
            "automatic_in_flight")


def _exec_manual_settlement(req):
    acc_id = req.payload.get("platform_account")
    recorded = bool(acc_id and req.payload.get("action") in ACCOUNT_ACTIONS)
    if recorded:
        from django.apps import apps as _apps

        from .models import PlatformBankAccount

        # checked again now: the account may have been closed since the request was made
        if not PlatformBankAccount.objects.filter(pk=acc_id, is_active=True).exists():
            raise ApprovalError("The platform account chosen is no longer active — reject this request and "
                                "file it again with an active account.")
        model = {"deposit_approve": "wallets.Deposit", "withdrawal_paid": "wallets.Withdrawal",
                 "lp_withdrawal_paid": "lp.LPTransaction"}[req.payload["action"]]
        M = _apps.get_model(model)
        # read before settling: settling may fill in the default account
        was = M.objects.filter(pk=req.payload["target_id"]).values_list("platform_account_id", flat=True).first()
    out = _exec_settlement_core(req)
    if recorded:
        # recorded on the settled record (a plain update: the settlement itself is already audited)
        M.objects.filter(pk=req.payload["target_id"]).update(platform_account_id=acc_id)
        from . import audit, platform_ledger

        if str(was or "") != str(acc_id):
            audit.log_update(M, req.payload["target_id"], {"platform_account": (str(was or ""), str(acc_id))},
                             note="platform bank account recorded at settlement")

        platform_ledger.project_by_ref(model.lower(), req.payload["target_id"])
    return out


def _exec_settlement_core(req):
    from apps.payments.services import approve_bank_deposit, reject_bank_deposit
    from apps.wallets.models import Deposit
    from apps.wallets.payouts import WithdrawalStateError, complete_withdrawal, fail_withdrawal

    p = req.payload
    action = p["action"]
    if action in OTHER_SETTLEMENTS:
        return _exec_other_settlement(req)
    if action == "deposit_approve":
        dep = Deposit.objects.get(pk=p["target_id"])
        if not approve_bank_deposit(dep):
            raise ApprovalError("This deposit was already credited.", "state")
        dep.refresh_from_db()
        return {"status": dep.status, "credited": dep.credited}
    if action == "deposit_reject":
        dep = Deposit.objects.get(pk=p["target_id"])
        if dep.credited:
            raise ApprovalError("This deposit was credited in the meantime.", "state")
        reject_bank_deposit(dep)
        return {"status": "failed"}
    from apps.wallets.models import Withdrawal

    # Re-checked under the row lock: the automatic Stripe payout may have started meanwhile.
    locked = Withdrawal.objects.select_for_update().get(pk=p["target_id"])
    _refuse_automatic_in_flight(locked)
    if action == "withdrawal_pay_stripe":
        if locked.provider != "stripe" or locked.status != Withdrawal.Status.PENDING:
            raise ApprovalError(f"This withdrawal is already {locked.status}.", "state")
        from apps.wallets.auto_payouts import execute_safely

        # The Stripe call happens only after the approval commits (never inside it), through
        # the same idempotent payout the platform uses automatically.
        wid = locked.pk
        transaction.on_commit(lambda: execute_safely(wid), robust=True)
        return {"status": "sending through Stripe", "reference": locked.reference}
    try:
        if action == "withdrawal_paid":
            wd = complete_withdrawal(p["target_id"], payout_reference=p.get("payout_reference", ""))
        else:
            wd = fail_withdrawal(p["target_id"], reason=p.get("failure_reason") or req.reason)
    except WithdrawalStateError as exc:
        raise ApprovalError(str(exc), "state")
    return {"status": wd.status, "reference": wd.reference}


class _Rollback(Exception):
    pass


def preview_distribution(property_slug, pool_amount):
    """The exact split declare_distribution would credit — computed by the same engine inside
    a transaction that is rolled back (no money moves, no e-mail: e-mails go on commit)."""
    from apps.distributions.services import NoEligibleHolders, declare_distribution

    captured = {}
    try:
        with transaction.atomic(), audit.suspended():
            dist = declare_distribution(property_slug, pool_amount)
            captured["rows"] = [
                {"user_id": str(p.user_id), "email": p.user.email,
                 "tokens": int(p.tokens_at_snapshot), "percent": str(p.ownership_pct_at_snapshot),
                 "amount": str(p.share_amount_usd)}
                for p in dist.payouts.select_related("user").order_by("-share_amount_usd")
            ]
            raise _Rollback()
    except _Rollback:
        pass
    except NoEligibleHolders:
        raise ApprovalError("This property has no paid-up holders to distribute to.", "no_holders")
    rows = captured.get("rows", [])
    return {"holders": len(rows), "rows": rows,
            "total": str(sum((Decimal(r["amount"]) for r in rows), Decimal("0")))}


def _split_fingerprint(rows) -> str:
    import hashlib

    canon = "|".join(sorted(f"{u}:{Decimal(str(a)).quantize(Decimal('0.01'))}" for u, a in rows))
    return hashlib.sha256(canon.encode()).hexdigest()


def _is_uuid(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


def _prep_distribution(payload):
    from apps.properties.models import Property

    slug = payload.get("property_slug")
    prop = Property.objects.filter(slug=slug).first()
    if not prop:
        raise ApprovalError("Property not found.", "not_found")
    pool = _money(payload.get("pool_amount_usd"), "pool_amount_usd")
    import datetime as dt

    try:
        pay_date = dt.date.fromisoformat(str(payload.get("pay_date") or timezone.localdate().isoformat())[:10])
    except ValueError:
        raise ApprovalError("pay_date must be a date (YYYY-MM-DD).")
    rp_id = payload.get("rent_period_id") or ""
    if rp_id:
        from .models import RentPeriod

        rp = RentPeriod.objects.filter(pk=rp_id).first() if _is_uuid(rp_id) else None
        if rp is None or rp.property_id != prop.pk:
            raise ApprovalError("The rent period does not belong to this property.", "not_found")
        if rp.distribution_id:
            raise ApprovalError("This rent period has already been distributed.", "state")
    preview = preview_distribution(slug, pool)
    clean = {"property_slug": slug, "pool_amount_usd": str(pool),
             "dist_type": (payload.get("dist_type") or "")[:32],
             "period_label": (payload.get("period_label") or "")[:64],
             "pay_date": pay_date.isoformat(), "rent_period_id": str(rp_id),
             # The checker approves THIS split; execution refuses if the holders changed since.
             "split_fingerprint": _split_fingerprint((r["user_id"], r["amount"]) for r in preview["rows"])}
    before = {"distributed": "0.00"}
    after = {"distributed": str(pool), "holders": preview["holders"], "split": preview["rows"][:200],
             "holder_ids": [r["user_id"] for r in preview["rows"]]}
    return prop, before, after, clean


def _exec_distribution(req):
    import datetime as dt

    from apps.distributions.services import NoEligibleHolders, declare_distribution

    p = req.payload
    try:
        dist = declare_distribution(
            p["property_slug"], Decimal(p["pool_amount_usd"]), dist_type=p.get("dist_type", ""),
            period_label=p.get("period_label", ""),
            pay_date=dt.date.fromisoformat(p["pay_date"]) if p.get("pay_date") else None,
            admin=req.maker,
        )
    except NoEligibleHolders:
        raise ApprovalError("The property no longer has paid-up holders.", "no_holders")
    executed = _split_fingerprint((str(x.user_id), str(x.share_amount_usd)) for x in dist.payouts.all())
    if p.get("split_fingerprint") and executed != p["split_fingerprint"]:
        raise ApprovalError(
            "The holders of this property changed since the request was filed, so the split the "
            "approver reviewed is no longer accurate. Nothing was paid — please file the request again.",
            "stale_split")
    if p.get("rent_period_id"):
        from .models import RentPeriod

        from .audit import audited_update

        audited_update(RentPeriod.objects.filter(pk=p["rent_period_id"]), note="distribution approved",
                       distribution=dist)
    return {"distribution_id": str(dist.pk), "distribution_ref": ref(dist),
            "holders": dist.payouts.count(), "status": dist.status}


def _check_commission_cover(rows, wd):
    """Commissions marked paid through a withdrawal: the withdrawal never pays more than its own amount, and
    all the broker's paid commissions never exceed what its completed withdrawals paid out. (A withdrawal
    does not record which money it spent — commissions or other proceeds — so this is the tightest check the
    records allow; `linking.settle_commissions_fifo` keeps matching commissions to withdrawals.)"""
    from apps.broker.models import BrokerCommission
    from apps.wallets.models import Withdrawal

    # a withdrawal spends what was in the wallet when it was requested (the balance is debited then, and
    # FIFO orders by that debit) — not a commission that accrued after it, even if it completed later
    requested_at = wd.created_at
    later = [c for c in rows if requested_at and c.created_at and c.created_at > requested_at]
    if later:
        raise ApprovalError(f"Commission {ref(later[0])} accrued after withdrawal {wd.reference or ref(wd)} "
                            f"was paid out, so that withdrawal did not pay it.", "date")
    asked = sum((c.commission for c in rows), Decimal("0"))
    selected = [c.pk for c in rows]
    # payouts already marked against this withdrawal (fixed by hand; FIFO matches are not, and are
    # re-matched around them by `settle_commissions_fifo`)
    marked = BrokerCommission.objects.filter(paid_via_withdrawal=wd, status="paid").exclude(
        payout_reference="").exclude(pk__in=selected).aggregate(s=models.Sum("commission"))["s"] or Decimal("0")
    if marked + asked > Decimal(wd.amount):
        raise ApprovalError(f"Withdrawal {wd.reference or ref(wd)} paid out {Decimal(wd.amount):.2f} USD and "
                            f"{marked:.2f} USD of it is already marked as paying other commissions, so it cannot "
                            f"cover {asked:.2f} USD.", "amount")
    broker_id = rows[0].broker_id
    # commissions paid through a withdrawal (an older payout made outside the wallet is not counted here)
    paid = BrokerCommission.objects.filter(broker_id=broker_id, status="paid",
                                           paid_via_withdrawal__isnull=False).exclude(
        pk__in=selected).aggregate(s=models.Sum("commission"))["s"] or Decimal("0")
    out = Withdrawal.objects.filter(user_id=rows[0].broker.user_id, status="completed").aggregate(
        s=models.Sum("amount"))["s"] or Decimal("0")
    if paid + asked > Decimal(out):
        raise ApprovalError(f"The broker's completed withdrawals paid out {Decimal(out):.2f} USD and {paid:.2f} USD "
                            f"of commissions are already paid, so {asked:.2f} USD more cannot be marked paid.",
                            "amount")


def _prep_commission(payload):
    from apps.broker.models import BrokerCommission

    action = payload.get("action")
    if action not in ("approve", "mark_paid"):
        raise ApprovalError("action must be approve or mark_paid.")
    ids = [str(i) for i in (payload.get("commission_ids") or [])][:500]
    rows = list(BrokerCommission.objects.filter(pk__in=ids))
    if not rows:
        raise ApprovalError("Select at least one commission.", "not_found")
    for c in rows:
        if action == "approve" and c.status != "accrued":
            raise ApprovalError(f"Commission {ref(c)} is already {c.status}.", "state")
        if action == "mark_paid" and c.status == "paid":
            raise ApprovalError(f"Commission {ref(c)} is already paid.", "state")
    withdrawal_id = ""
    if action == "mark_paid":
        # Commissions are credited to the broker's wallet when they accrue, so "paid" can only
        # mean cashed out through one of the broker's own completed wallet withdrawals —
        # never a separate outside payment (that would pay the broker twice).
        from apps.wallets.models import Withdrawal

        brokers = {c.broker_id for c in rows}
        if len(brokers) != 1:
            raise ApprovalError("Select commissions of one broker at a time.")
        broker_user_id = rows[0].broker.user_id
        wref = (payload.get("payout_reference") or "").strip()
        wd = Withdrawal.objects.filter(user_id=broker_user_id, status="completed").filter(
            models.Q(reference=wref) | models.Q(pk=wref if _is_uuid(wref) else None)).first() if wref else None
        if wd is None:
            raise ApprovalError("Enter the reference of the broker's completed wallet withdrawal that paid "
                                "these commissions.", "withdrawal_required")
        withdrawal_id = str(wd.pk)
        _check_commission_cover(rows, wd)
    total = sum((c.commission for c in rows), Decimal("0"))
    clean = {"action": action, "commission_ids": [str(c.pk) for c in rows],
             "payout_reference": (payload.get("payout_reference") or "").strip()[:120],
             "withdrawal_id": withdrawal_id}
    before = {"status": sorted({c.status for c in rows}), "count": len(rows), "total": str(total)}
    after = {"status": ["approved" if action == "approve" else "paid"], "count": len(rows),
             "total": str(total)}
    target = rows[0] if len(rows) == 1 else None
    return target, before, after, clean


def _exec_commission(req):
    from apps.broker.models import BrokerCommission

    from apps.broker.models import BrokerProfile

    p = req.payload
    now = timezone.now()
    # One lock order everywhere: the broker, then all its commissions in the order
    # `settle_commissions_fifo` takes them — so this and a FIFO run (here or after another commit)
    # wait for each other instead of deadlocking.
    brokers = sorted({str(b) for b in BrokerCommission.objects.filter(pk__in=p["commission_ids"])
                      .values_list("broker_id", flat=True)})
    list(BrokerProfile.objects.select_for_update().filter(pk__in=brokers).order_by("pk"))
    list(BrokerCommission.objects.select_for_update().filter(broker_id__in=brokers)
         .order_by("broker_id", "created_at", "id"))
    rows = list(BrokerCommission.objects.filter(pk__in=p["commission_ids"]))
    if len(rows) != len(set(p["commission_ids"])):
        raise ApprovalError("Some commissions no longer exist.", "state")
    if p["action"] == "approve":
        if any(c.status != "accrued" for c in rows):
            raise ApprovalError("Some commissions changed state since the request.", "state")
        for c in rows:
            c.status, c.approved_at, c.approved_by = "approved", now, req.checker
            c.save(update_fields=["status", "approved_at", "approved_by"])
        # an approved commission the broker already cashed out in full becomes "paid" now
        from .linking import settle_commissions_fifo

        for broker_id in {c.broker_id for c in rows}:
            settle_commissions_fifo(broker_id)
    else:
        if any(c.status == "paid" for c in rows):
            raise ApprovalError("Some commissions were paid since the request.", "state")
        # paid when the money left: the withdrawal's own payout date
        from apps.wallets.models import Withdrawal

        wd = None
        if p.get("withdrawal_id"):
            # checked again now, with the broker locked (above): another request may have been carried
            # out since this one was filed, or the withdrawal may no longer be completed
            wd = Withdrawal.objects.select_for_update().filter(pk=p["withdrawal_id"]).first()
            if wd is None or wd.status != "completed":
                raise ApprovalError("The withdrawal is no longer completed.", "state")
            _check_commission_cover(rows, wd)
        paid_at = (wd.processed_at if wd and wd.processed_at else None) or now
        for c in rows:
            if c.status == "accrued":
                c.approved_at, c.approved_by = now, req.checker
            c.status, c.paid_at, c.paid_amount = "paid", paid_at, c.commission
            c.payout_reference = p["payout_reference"]
            c.paid_via_withdrawal_id = p.get("withdrawal_id") or None
            c.save(update_fields=["status", "approved_at", "approved_by", "paid_at", "paid_amount",
                                  "payout_reference", "paid_via_withdrawal"])
        # the broker's other commissions are matched again around this payout (its money is now taken)
        from .linking import settle_commissions_fifo

        for broker_id in {c.broker_id for c in rows}:
            settle_commissions_fifo(broker_id)
    return {"updated": len(rows), "status": "approved" if p["action"] == "approve" else "paid"}


EXECUTORS = {
    ApprovalRequest.Kind.BALANCE_ADJUSTMENT: (_prep_balance_adjustment, _exec_balance_adjustment),
    ApprovalRequest.Kind.MANUAL_SETTLEMENT: (_prep_manual_settlement, _exec_manual_settlement),
    ApprovalRequest.Kind.DISTRIBUTION: (_prep_distribution, _exec_distribution),
    ApprovalRequest.Kind.COMMISSION_PAYOUT: (_prep_commission, _exec_commission),
}


# --------------------------------------------------------------------------- #
# Lifecycle
# --------------------------------------------------------------------------- #
def _require(user, capability, message):
    g = grant_for(user)
    if not g or g.level(capability) != Access.FULL:
        raise ApprovalError(message, "forbidden")
    return g


def request_approval(kind, *, maker, payload, reason) -> ApprovalRequest:
    if kind not in EXECUTORS:
        raise ApprovalError("Unknown request type.")
    g = grant_for(maker)
    if not g or g.level("edit") != Access.FULL:
        # §08: filing a request is an edit; a role that may only approve (e.g. executive) checks, never makes.
        raise ApprovalError("Your role cannot file this request.", "forbidden")
    # Every request moves money: its maker must be allowed to see the figures they are filing.
    if g.column_mode("numbers") != "raw":
        raise ApprovalError("Your role cannot see financial figures, so it cannot file money requests.", "forbidden")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ApprovalError("Please state the reason for this request.")
    prepare, _execute = EXECUTORS[kind]
    target, before, after, clean = prepare(payload or {})
    if str(maker.pk) in _beneficiaries(kind, clean, after):
        raise ApprovalError("You can't file a request whose money goes to your own account.", "conflict")
    with transaction.atomic():
        req = ApprovalRequest.objects.create(
            kind=kind, payload=clean, before=before, after=after, reason=reason, maker=maker,
            target_type=target._meta.label_lower if target is not None else "",
            target_id=str(target.pk) if target is not None else "",
            target_ref=ref(target) if target is not None else "",
            target_label=(str(target)[:255] if target is not None else ""),
        )
        audit.log_event(AuditLog.Action.REQUEST, target=req, actor=maker,
                        meta={"kind": kind, "payload": clean, "reason": reason,
                              "before": before, "after": {k: v for k, v in after.items() if k not in ("split", "holder_ids")}})
    return req


def _beneficiaries(kind, payload, after) -> set[str]:
    """User ids whose money the request moves — neither the maker nor the checker may be one."""
    from apps.broker.models import BrokerCommission
    from apps.wallets.models import Deposit, Withdrawal

    if kind == ApprovalRequest.Kind.BALANCE_ADJUSTMENT:
        return {str(payload.get("user_id"))}
    if kind == ApprovalRequest.Kind.MANUAL_SETTLEMENT and payload.get("action") in OTHER_SETTLEMENTS:
        obj = _settlement_target(payload["action"], payload.get("target_id"))
        if obj is None:
            return set()
        if payload["action"].startswith("lp_withdrawal"):
            return {str(obj.lp.user_id)}
        if payload["action"] == "transfer_cancel":
            return {str(u) for u in (obj.sender_id, obj.recipient_id) if u}
        from apps.core.models import User

        emails = [e for e in obj.holder.beneficiaries.values_list("email", flat=True) if e]
        return {str(obj.holder_id), str(obj.claimant_id)} | {
            str(u) for u in User.objects.filter(email__in=emails).values_list("id", flat=True)}
    if kind == ApprovalRequest.Kind.MANUAL_SETTLEMENT:
        model = Deposit if str(payload.get("action", "")).startswith("deposit") else Withdrawal
        uid = model.objects.filter(pk=payload.get("target_id")).values_list("user_id", flat=True).first()
        return {str(uid)} if uid else set()
    if kind == ApprovalRequest.Kind.COMMISSION_PAYOUT:
        return {str(u) for u in BrokerCommission.objects.filter(pk__in=payload.get("commission_ids") or [])
                .values_list("broker__user_id", flat=True)}
    if kind == ApprovalRequest.Kind.DISTRIBUTION:
        after = after or {}
        return {str(u) for u in after.get("holder_ids") or [r.get("user_id") for r in after.get("split", [])]}
    return set()


def approve(request_id, *, checker, note="") -> ApprovalRequest:
    g = _require(checker, "approve", "Your role cannot approve requests.")
    # M15-C5: a checker sees what they approve — never a money request with its amounts hidden
    if g.column_mode("numbers") != "raw":
        raise ApprovalError("Your role cannot see financial figures, so it cannot approve money requests.", "forbidden")
    with transaction.atomic():
        req = ApprovalRequest.objects.select_for_update().get(pk=request_id)
        if req.status != ApprovalRequest.Status.PENDING:
            raise ApprovalError(f"This request is already {req.get_status_display().lower()}.", "state")
        if req.maker_id == checker.pk:
            raise ApprovalError("A request must be approved by a different staff member.", "same_person")
        if str(checker.pk) in _beneficiaries(req.kind, req.payload, req.after):
            raise ApprovalError("You can't approve a request whose money goes to your own account.", "conflict")
        _prepare, execute = EXECUTORS[req.kind]
        req.checker = checker
        req.decision_note = (note or "").strip()
        req.decided_at = timezone.now()
        try:
            with transaction.atomic():
                with audit.acting_as(checker, "control"):
                    result = execute(req)
        except ApprovalError as exc:
            req.status = ApprovalRequest.Status.FAILED
            req.result = {"error": str(exc), "code": exc.code}
        except Exception as exc:  # unexpected — keep the request, record the error
            req.status = ApprovalRequest.Status.FAILED
            req.result = {"error": f"{type(exc).__name__}: {exc}"[:500], "code": "error"}
        else:
            req.status = ApprovalRequest.Status.APPROVED
            req.result = result
        req.save(update_fields=["checker", "decision_note", "decided_at", "status", "result"])
        audit.log_event(
            AuditLog.Action.APPROVE if req.status == ApprovalRequest.Status.APPROVED else AuditLog.Action.EXECUTE,
            target=req, actor=checker,
            meta={"kind": req.kind, "status": req.status, "result": req.result, "note": req.decision_note},
        )
    return req


def reject(request_id, *, checker, note) -> ApprovalRequest:
    _require(checker, "approve", "Your role cannot reject requests.")
    note = (note or "").strip()
    if not note:
        raise ApprovalError("Please state why the request is rejected.")
    with transaction.atomic():
        req = ApprovalRequest.objects.select_for_update().get(pk=request_id)
        if req.status != ApprovalRequest.Status.PENDING:
            raise ApprovalError(f"This request is already {req.get_status_display().lower()}.", "state")
        if req.maker_id == checker.pk:
            raise ApprovalError("Use cancel to withdraw your own request.", "same_person")
        req.status, req.checker, req.decision_note, req.decided_at = (
            ApprovalRequest.Status.REJECTED, checker, note, timezone.now())
        req.save(update_fields=["status", "checker", "decision_note", "decided_at"])
        audit.log_event(AuditLog.Action.REJECT, target=req, actor=checker,
                        meta={"kind": req.kind, "note": note})
    return req


def cancel(request_id, *, maker) -> ApprovalRequest:
    with transaction.atomic():
        req = ApprovalRequest.objects.select_for_update().get(pk=request_id)
        if req.maker_id != maker.pk:
            raise ApprovalError("Only the staff member who filed it can cancel it.", "forbidden")
        if req.status != ApprovalRequest.Status.PENDING:
            raise ApprovalError(f"This request is already {req.get_status_display().lower()}.", "state")
        req.status, req.decided_at = ApprovalRequest.Status.CANCELLED, timezone.now()
        req.save(update_fields=["status", "decided_at"])
    return req


# --------------------------------------------------------------------------- #
# Django admin bridge — the admin's money actions file requests instead of executing
# --------------------------------------------------------------------------- #
def maker_checker_enabled() -> bool:
    from django.conf import settings

    return bool(getattr(settings, "CONTROL_MAKER_CHECKER", True))


def file_from_admin(request, admin_obj, kind, items):
    """File one approval request per (payload, reason) in `items` on behalf of the admin user
    and report the outcome in the admin. Returns the number filed."""
    from django.contrib import messages

    filed = 0
    for payload, reason in items:
        try:
            request_approval(kind, maker=request.user, payload=payload, reason=reason)
            filed += 1
        except ApprovalError as exc:
            admin_obj.message_user(request, str(exc), level=messages.WARNING)
    if filed:
        admin_obj.message_user(
            request,
            f"{filed} request(s) sent for approval — a second staff member approves them in the "
            f"Control Center (Approvals) before anything is paid or credited.",
            level=messages.SUCCESS)
    return filed
