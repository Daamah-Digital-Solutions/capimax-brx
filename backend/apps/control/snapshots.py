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

from decimal import Decimal

from django.apps import apps
from django.db import transaction
from django.utils import timezone

from . import audit
from .models import Snapshot, SnapshotRow

ZERO = Decimal("0")


def _totals(rows) -> dict:
    t = {"balances": ZERO, "reserved": ZERO, "holdings_units": 0, "holdings_value": ZERO,
         "arrears": ZERO, "arrears_count": 0, "lp_balances": ZERO}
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
    return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in t.items()}


def take(kind=None, as_of=None) -> Snapshot:
    now = as_of or timezone.now()
    if kind is None:
        local = timezone.localtime(now)
        # Taken just after midnight → it closes the previous day; on the 1st, the previous month.
        kind = Snapshot.Kind.MONTH_END if local.day == 1 else Snapshot.Kind.DAILY
    UserBalance = apps.get_model("wallets", "UserBalance")
    OwnershipToken = apps.get_model("wallets", "OwnershipToken")
    InstallmentPayment = apps.get_model("installments", "InstallmentPayment")
    LiquidityProvider = apps.get_model("lp", "LiquidityProvider")
    Property = apps.get_model("properties", "Property")
    props = {p.slug: p for p in Property.objects.only("id", "slug", "is_test")}

    rows = []
    totals = {"balances": ZERO, "reserved": ZERO, "holdings_units": 0, "holdings_value": ZERO,
              "arrears": ZERO, "arrears_count": 0, "lp_balances": ZERO}
    with transaction.atomic(), audit.suspended():
        snap = Snapshot.objects.create(as_of=now, kind=kind)
        for b in UserBalance.objects.select_related("user").iterator(chunk_size=1000):
            amt = b.current_balance or ZERO
            rows.append(SnapshotRow(snapshot=snap, subject="balance", user_id=b.user_id, amount_usd=amt,
                                    data={"reserved": str(b.reserved or ZERO)}, is_test=b.user.is_test))
            totals["balances"] += amt
            totals["reserved"] += b.reserved or ZERO
        for h in OwnershipToken.objects.filter(status="active", token_amount__gt=0).select_related("wallet__user").iterator(chunk_size=1000):
            p = props.get(h.property_id)
            rows.append(SnapshotRow(
                snapshot=snap, subject="holding", user_id=h.wallet.user_id, property=p, ref=str(h.pk),
                quantity=h.token_amount, amount_usd=h.token_value_usd or ZERO,
                data={"locked": int(h.locked_amount or 0), "symbol": h.token_symbol,
                      "property_slug": h.property_id},
                is_test=bool(h.wallet.user.is_test or (p and p.is_test))))
            totals["holdings_units"] += int(h.token_amount)
            totals["holdings_value"] += h.token_value_usd or ZERO
        today = now.date()
        overdue = (InstallmentPayment.objects.filter(status__in=("pending", "missed"), due_date__lt=today)
                   .select_related("plan__investor", "plan__property"))
        for ip in overdue.iterator(chunk_size=1000):
            due = (ip.amount or ZERO) + (ip.fee_amount or ZERO)
            rows.append(SnapshotRow(
                snapshot=snap, subject="arrears", user_id=ip.plan.investor_id, property=ip.plan.property,
                ref=str(ip.plan_id), amount_usd=due,
                data={"installment_id": str(ip.pk), "sequence": ip.sequence, "due_date": ip.due_date.isoformat(),
                      "days_overdue": (today - ip.due_date).days, "status": ip.status},
                is_test=bool(ip.plan.investor.is_test or ip.plan.property.is_test)))
            totals["arrears"] += due
            totals["arrears_count"] += 1
        for lp in LiquidityProvider.objects.select_related("user").iterator():
            amt = lp.current_balance or ZERO
            rows.append(SnapshotRow(snapshot=snap, subject="lp_balance", user_id=lp.user_id, ref=str(lp.pk),
                                    amount_usd=amt, is_test=lp.user.is_test))
            totals["lp_balances"] += amt
        SnapshotRow.objects.bulk_create(rows, batch_size=2000)
        # Headline totals are live accounts only, like every other figure in the Control Center;
        # the totals with test accounts are kept alongside.
        live = _totals([r for r in rows if not r.is_test])
        snap.totals = {**live, "rows": len(rows), "live_rows": sum(1 for r in rows if not r.is_test),
                       "including_test": {k: (str(v) if isinstance(v, Decimal) else v) for k, v in totals.items()}}
        snap.save(update_fields=["totals"])
    return snap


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


def _due(now):
    from .models import ControlJob

    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if now.hour == 0 and now.minute < 5:
        return False  # give midnight jobs a few minutes
    if Snapshot.objects.filter(as_of__gte=start).exists():
        return False
    return not ControlJob.objects.filter(kind="snapshot", created_at__gte=start,
                                         status__in=("queued", "running")).exists()


RECURRING.append(("daily_snapshot", _due, lambda now: enqueue("snapshot", title="Daily snapshot", start_now=False)))
