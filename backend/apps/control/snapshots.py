"""
DF-16 — historical snapshots of balances, holdings and arrears.

A snapshot freezes, at one instant, every wallet balance, every active holding, every
installment in arrears and every liquidity-provider balance, so a report can be re-extracted
exactly as it stood on a past date (P-04, AT-8). Taken daily a few minutes after midnight by
the jobs engine, so each daily snapshot is the CLOSE of the previous day; the one taken on the
1st is therefore flagged month-end (the close of the previous month, its last day included).
Staff can also take one on demand.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from . import audit
from .models import Snapshot, SnapshotRow

ZERO = Decimal("0")


def _totals(rows) -> dict:
    t = {"balances": ZERO, "reserved": ZERO, "holdings_units": 0, "holdings_value": ZERO,
         "arrears": ZERO, "arrears_count": 0, "lp_balances": ZERO, "outstanding": ZERO, "outstanding_count": 0}
    for r in rows:
        if r.subject == "balance":
            t["balances"] += r.amount_usd or ZERO
            t["reserved"] += Decimal(str((r.data or {}).get("reserved") or 0))
        elif r.subject == "holding":
            t["holdings_units"] += int(r.quantity or 0)
            t["holdings_value"] += r.amount_usd or ZERO
        elif r.subject == "arrears":
            t["arrears"] += r.amount_usd or ZERO
            t["arrears_count"] += 1
        elif r.subject == "lp_balance":
            t["lp_balances"] += r.amount_usd or ZERO
        elif r.subject == "outstanding":
            t["outstanding"] += r.amount_usd or ZERO
            t["outstanding_count"] += 1
    return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in t.items()}


def take(kind=None, as_of=None) -> Snapshot:
    now = as_of or timezone.now()
    if kind is None:
        local = timezone.localtime(now)
        # Taken just after midnight → it closes the previous day; on the 1st, the previous month.
        # A run on the 1st after noon (the worker was down) is no longer the month's close: a daily reading.
        from .history import CLOSE_WINDOW, _start_of

        in_window = local - _start_of(local.date()) < CLOSE_WINDOW
        kind = Snapshot.Kind.MONTH_END if local.day == 1 and in_window else Snapshot.Kind.DAILY
    UserBalance = apps.get_model("wallets", "UserBalance")
    OwnershipToken = apps.get_model("wallets", "OwnershipToken")
    InstallmentPayment = apps.get_model("installments", "InstallmentPayment")
    LiquidityProvider = apps.get_model("lp", "LiquidityProvider")
    Property = apps.get_model("properties", "Property")
    props = {p.slug: p for p in Property.objects.only("id", "slug", "is_test", "token_price")}

    rows = []
    with transaction.atomic(), audit.suspended():
        snap = Snapshot.objects.create(as_of=now, kind=kind)
        for b in UserBalance.objects.select_related("user").iterator(chunk_size=1000):
            amt = b.current_balance or ZERO
            rows.append(SnapshotRow(snapshot=snap, subject="balance", user_id=b.user_id, amount_usd=amt,
                                    data={"reserved": str(b.reserved or ZERO)}, is_test=b.user.is_test))
        for h in OwnershipToken.objects.filter(status="active", token_amount__gt=0).select_related("wallet__user").iterator(chunk_size=1000):
            p = props.get(h.property_id)
            # A9: valued at the unit price on the snapshot date (the stored token_value_usd is stale)
            price = (p.token_price or ZERO) if p is not None else ZERO
            value = (Decimal(int(h.token_amount)) * price).quantize(Decimal("0.01"))
            rows.append(SnapshotRow(
                snapshot=snap, subject="holding", user_id=h.wallet.user_id, property=p, ref=str(h.pk),
                quantity=h.token_amount, amount_usd=value,
                data={"locked": int(h.locked_amount or 0), "symbol": h.token_symbol,
                      "property_slug": h.property_id, "unit_price": str(price)},
                is_test=bool(h.wallet.user.is_test or (p and p.is_test))))
        # only plans that started (down payment cleared): an abandoned checkout's draft plan owes nothing
        unpaid = (InstallmentPayment.objects.filter(status__in=("pending", "missed"), plan__status="active")
                  .select_related("plan__investor", "plan__property"))
        rows += _installment_rows(snap, unpaid.iterator(chunk_size=1000), now.date())
        for lp in LiquidityProvider.objects.select_related("user").iterator():
            amt = lp.current_balance or ZERO
            rows.append(SnapshotRow(snapshot=snap, subject="lp_balance", user_id=lp.user_id, ref=str(lp.pk),
                                    amount_usd=amt, is_test=lp.user.is_test))
        _finish(snap, rows)
    return snap


def _installment_rows(snap, payments, today):
    """Each unpaid installment: in ARREARS when its due date has passed, else OUTSTANDING (not yet
    due) — together the money still owed under the plans (B5: a position of its own)."""
    out = []
    for ip in payments:
        due = (ip.amount or ZERO) + (ip.fee_amount or ZERO)
        late = ip.due_date < today
        data = {"installment_id": str(ip.pk), "sequence": ip.sequence, "due_date": ip.due_date.isoformat(),
                "status": ip.status}
        if late:
            data["days_overdue"] = (today - ip.due_date).days
        out.append(SnapshotRow(
            snapshot=snap, subject="arrears" if late else "outstanding", user_id=ip.plan.investor_id,
            property=ip.plan.property, ref=str(ip.plan_id), amount_usd=due, data=data,
            is_test=bool(ip.plan.investor.is_test or ip.plan.property.is_test)))
    return out


def _finish(snap, rows, extra=None):
    SnapshotRow.objects.bulk_create(rows, batch_size=2000)
    # Headline totals are live accounts only, like every other figure in the Control Center;
    # the totals with test accounts are kept alongside.
    live = _totals([r for r in rows if not r.is_test])
    snap.totals = {**live, "rows": len(rows), "live_rows": sum(1 for r in rows if not r.is_test),
                   "including_test": _totals(rows), **(extra or {})}
    if "holding" in snap.totals.get("unavailable", ()):
        for t in (snap.totals, snap.totals["including_test"]):   # unavailable, never 0
            t["holdings_units"] = t["holdings_value"] = None
    if snap.reconstructed:
        for t in (snap.totals, snap.totals["including_test"]):   # the ledger keeps no reservations
            t["reserved"] = None
    snap.save(update_fields=["totals"])


# --------------------------------------------------------------------------- #
# B5 — month ends before the first snapshot, rebuilt from the dated records
# --------------------------------------------------------------------------- #
REBUILT_NOTE = {
    "en": ("Rebuilt afterwards from the dated records (wallet ledger, installment schedule and payment "
           "dates, liquidity-provider ledger) — not a snapshot taken at the time. Holdings cannot be "
           "rebuilt exactly and are unavailable. Plan installments are shown under the plan's holder today."),
    "ar": ("أُعيد بناؤها لاحقاً من السجلات المؤرخة (دفتر المحافظ وجدول الأقساط وتواريخ سدادها ودفتر مزودي "
           "السيولة) — وليست لقطة أُخذت في وقتها. الحيازات لا يمكن إعادة بنائها بدقة فهي غير متاحة. "
           "أقساط الخطط تظهر باسم صاحب الخطة اليوم."),
}


def _root_created(plan, cache):
    """When the original plan of a (possibly split) plan was created."""
    p, seen = plan, 0
    while getattr(p, "split_from_id", None) and seen < 20:
        if p.split_from_id in cache:
            return cache[p.split_from_id]
        p = p.split_from
        seen += 1
    cache[plan.pk] = p.created_at
    return p.created_at


def reconstruct(at) -> Snapshot:
    """A month-end snapshot as of the instant `at` (the 1st, 00:00), rebuilt from the records:

    * wallet balances — the ledger's credits less debits recorded up to `at`;
    * installments in arrears / not yet due — rows of plans that existed at `at` (a later split's
      rows count with their original plan) that were not paid by `at` (paid later, still unpaid,
      or voided only after `at` when the plan defaulted);
    * liquidity-provider balances — the provider ledger up to `at`;
    * holdings — unavailable (the platform keeps no exact dated record of every unit movement).
    """
    from django.db.models import Q, Sum

    from .reconciliation import LP_IN, LP_OUT

    BalanceTransaction = apps.get_model("wallets", "BalanceTransaction")
    UserBalance = apps.get_model("wallets", "UserBalance")
    InstallmentPayment = apps.get_model("installments", "InstallmentPayment")
    LPTransaction = apps.get_model("lp", "LPTransaction")
    LiquidityProvider = apps.get_model("lp", "LiquidityProvider")
    rows = []
    with transaction.atomic(), audit.suspended():
        snap = Snapshot.objects.create(as_of=at, kind=Snapshot.Kind.MONTH_END, reconstructed=True)
        users = dict(UserBalance.objects.values_list("pk", "user_id"))
        tests = set(get_user_model().objects.filter(is_test=True).values_list("pk", flat=True))
        sums = (BalanceTransaction.objects.filter(created_at__lte=at).values("balance_id")
                .annotate(cr=Sum("amount", filter=Q(entry_type="credit")), dr=Sum("amount", filter=Q(entry_type="debit"))))
        for r in sums:
            uid = users.get(r["balance_id"])
            if uid is None:
                continue
            rows.append(SnapshotRow(snapshot=snap, subject="balance", user_id=uid,
                                    amount_usd=(r["cr"] or ZERO) - (r["dr"] or ZERO),
                                    data={"reconstructed": True}, is_test=uid in tests))
        cache = {}
        # plans that had started by `at` (down payment cleared — a split copies its plan's date;
        # a draft from an abandoned checkout never starts and owes nothing)
        candidates = (InstallmentPayment.objects.filter(
            Q(status__in=("pending", "missed")) | Q(status="paid", paid_at__gt=at)
            | Q(status="cancelled", plan__defaulted_at__gt=at), plan__down_paid_at__lte=at)
            .select_related("plan__investor", "plan__property", "plan__split_from"))
        owed = [ip for ip in candidates.iterator(chunk_size=1000) if _root_created(ip.plan, cache) <= at]
        rows += _installment_rows(snap, owed, timezone.localtime(at).date())
        lp_users = dict(LiquidityProvider.objects.values_list("pk", "user_id"))
        for lp_id, amt in lp_balances_at(at, LPTransaction, LP_IN, LP_OUT).items():
            uid = lp_users.get(lp_id)
            rows.append(SnapshotRow(snapshot=snap, subject="lp_balance", user_id=uid, ref=str(lp_id),
                                    amount_usd=amt, data={"reconstructed": True}, is_test=uid in tests))
        _finish(snap, rows, {"reconstructed": True, "unavailable": ["holding"],
                             "note_en": REBUILT_NOTE["en"], "note_ar": REBUILT_NOTE["ar"]})
    return snap


def _lp_rule_start():
    """When withdrawals started taking the money at request (migration lp 0004 applied); the
    ones requested before it took the money only when paid. None if unknown."""
    from django.db.migrations.recorder import MigrationRecorder

    rec = (MigrationRecorder.Migration.objects
           .filter(app="lp", name__startswith="0004_lptransaction_balance_debited").values_list("applied", flat=True).first())
    return rec


def lp_balances_at(at, LPTransaction, LP_IN, LP_OUT) -> dict:
    """{lp id: balance at the instant `at`} from the provider ledger, each movement dated when it
    actually moved the money: deposits / earnings / purchases when completed (processed, else
    recorded); a withdrawal from the time it took the money (at request, or — for one requested
    before that rule — when paid) until it failed and gave it back."""
    rule = _lp_rule_start()
    out = {}
    for t in LPTransaction.objects.filter(created_at__lte=at).only(
            "lp_id", "tx_type", "amount", "status", "balance_debited", "processed_at", "created_at"):
        amt, done_at = t.amount or ZERO, t.processed_at or t.created_at
        delta = ZERO
        if t.tx_type == "withdrawal":
            if rule is not None and t.created_at < rule:          # older rule: taken when paid
                if t.status == "completed" and t.processed_at and t.processed_at <= at:
                    delta = -amt
            elif t.balance_debited:                               # taken at request…
                given_back = t.status == "failed" and (t.processed_at is None or t.processed_at <= at)
                delta = ZERO if given_back else -amt              # …until it failed
        elif t.status == "completed" and done_at <= at:
            delta = amt if t.tx_type in LP_IN else (-amt if t.tx_type in LP_OUT else ZERO)
        out[t.lp_id] = out.get(t.lp_id, ZERO) + delta
    return out


def _month_starts(first, last):
    """Every 1st-of-month 00:00 strictly after `first` and up to `last` (aware datetimes)."""
    local = timezone.localtime(first)
    y, m = local.year, local.month
    out = []
    while True:
        m += 1
        if m > 12:
            y, m = y + 1, 1
        at = timezone.make_aware(dt.datetime(y, m, 1))
        if at > last:
            return out
        out.append(at)


def backfill_month_ends(now=None) -> dict:
    """B5: rebuild every month end with no closing run — before the first snapshot actually taken,
    and any later one the scheduled run missed — from the first dated record up to last night.
    Idempotent — a month end that already has a closing run is kept."""
    from django.db.models import Min

    now = now or timezone.now()
    starts = [apps.get_model(*m.split(".")).objects.aggregate(t=Min("created_at"))["t"]
              for m in ("wallets.BalanceTransaction", "installments.InstallmentPayment", "lp.LPTransaction")]
    starts = [t for t in starts if t]
    if not starts:
        return {"rebuilt": 0}
    # never today's midnight while its close can still be taken by today's regular run (until noon)
    today_start = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
    last = today_start - dt.timedelta(microseconds=1)
    if timezone.localtime(now) - today_start > dt.timedelta(hours=12):
        last = today_start
    rebuilt = 0
    for at in _month_starts(min(starts), last):
        start_next = timezone.localtime(at)
        # a regular run (or one already rebuilt) closes it — a manual reading during the day does not
        if not Snapshot.objects.filter(as_of__gte=start_next, as_of__lt=start_next + dt.timedelta(hours=12)).exclude(
                kind=Snapshot.Kind.MANUAL).exists():
            reconstruct(at)
            rebuilt += 1
    return {"rebuilt": rebuilt}


def nearest(as_of):
    """The latest snapshot taken at or before `as_of` (None if none existed yet)."""
    return Snapshot.objects.filter(as_of__lte=as_of).order_by("-as_of").first()


# --------------------------------------------------------------------------- #
# Jobs + schedule
# --------------------------------------------------------------------------- #
from .jobs import enqueue, handler  # noqa: E402
from .schedules import RECURRING  # noqa: E402


@handler("snapshot")
def _job(job):
    snap = take(kind=job.params.get("kind"))
    job.row_count = snap.totals.get("rows", 0)
    job.result = {"snapshot_id": str(snap.pk), "totals": snap.totals}
    if snap.kind != Snapshot.Kind.MANUAL:
        # a month end whose close was never taken (the worker was down that night) is rebuilt from
        # the dated records — unavailable figures stay unavailable, never zero
        job.result["rebuilt"] = backfill_month_ends()["rebuilt"]


def _due(now):
    from .models import ControlJob

    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if now.hour == 0 and now.minute < 5:
        return False  # give midnight jobs a few minutes
    # a snapshot staff took by hand is a reading during the day — it never stands in for the close
    if Snapshot.objects.filter(as_of__gte=start, reconstructed=False).exclude(kind=Snapshot.Kind.MANUAL).exists():
        return False
    return not ControlJob.objects.filter(kind="snapshot", created_at__gte=start,
                                         status__in=("queued", "running")).exists()


RECURRING.append(("daily_snapshot", _due, lambda now: enqueue("snapshot", title="Daily snapshot", start_now=False)))
