"""
DF-03 — unified ledger: every wallet entry linked to the transaction that created it.

`BalanceTransaction` already carries `source` (what kind of movement) and `reference`
(usually the pk of the record that caused it). This module turns that pair into a real link
— `source_type` (model label) + `source_id` (pk) — with ONE definition used both live
(by `credit_user_balance` / `debit_user_balance`) and by the history backfill, so old and new
entries are linked by the same rules (P-02).

It also recomputes `balance_after` for history, walking each balance's entries in order.
"""
from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal

from django.apps import apps
from django.db import transaction

# source → candidate model labels the reference may point to, tried in order.
SOURCE_LINKS: dict[str, tuple[str, ...]] = {
    "deposit": ("wallets.deposit", "payments.payment"),
    "withdrawal": ("wallets.withdrawal",),
    "withdrawal_refund": ("wallets.withdrawal",),
    "instant_fee_refund": ("wallets.withdrawal",),
    "secondary_market_purchase": ("secondary_market.secondarymarketlisting",),
    "secondary_market_sale": ("secondary_market.secondarymarketlisting",),
    "lp_market_sale": ("lp.lpmarketlisting",),
    "primary_sale": ("investments.investment", "installments.installmentpayment"),
    "broker_commission": ("investments.investment", "installments.installmentpayment"),
    "reinvestment": ("investments.investment",),
    "purchase_refund": ("investments.investment",),
    "installment": ("installments.installmentpayment",),
    "installment_autodebit": ("installments.installmentpayment",),
    "distribution": ("distributions.distributionpayout",),
    "family_allocation": ("distributions.distribution",),
    "family_accrual_release": ("wallets.withdrawal",),
    "crypto_underpaid_refund": ("payments.payment",),
    "crypto_overpaid_credit": ("payments.payment",),
    "balance_adjustment": ("control.approvalrequest",),
    "manual_settlement": ("control.approvalrequest",),
}
for _kind in ("gift", "family", "estate"):
    for _dir in ("sent", "received", "returned"):
        SOURCE_LINKS[f"{_kind}_{_dir}"] = ("transfers.unittransfer",)
# Business-reference fields a ledger reference may carry instead of a pk.
BUSINESS_FIELDS = {"wallets.withdrawal": "reference", "transfers.unittransfer": "reference"}


def _as_uuid(text: str):
    try:
        return uuid.UUID(str(text))
    except (ValueError, TypeError, AttributeError):
        return None


def resolve_source(source: str, reference: str):
    """(model_label, pk_str) for a ledger entry's (source, reference), or ("", "")."""
    labels = SOURCE_LINKS.get(source or "")
    ref = (reference or "").strip()
    if not labels or not ref:
        return "", ""
    # crypto credits use "<payment pk>:<amount>" so the same payment can be credited twice.
    key = ref.split(":", 1)[0]
    for label in labels:
        model = apps.get_model(label)
        pk_type = model._meta.pk.get_internal_type()
        if pk_type == "UUIDField":
            u = _as_uuid(key)
            if u and model._base_manager.filter(pk=u).exists():
                return label, str(u)
        elif key.isdigit() and model._base_manager.filter(pk=int(key)).exists():
            return label, key
        field = BUSINESS_FIELDS.get(label)
        if field:
            obj = model._base_manager.filter(**{field: ref}).only("pk").first()
            if obj:
                return label, str(obj.pk)
    return "", ""


def link_fields(source: str, reference: str, link=None) -> dict:
    """The source_type/source_id to store on a new entry."""
    if link is not None:
        return {"source_type": link._meta.label_lower, "source_id": str(link.pk)}
    label, pk = resolve_source(source, reference)
    return {"source_type": label, "source_id": pk}


def attach(entry, obj) -> None:
    """Point an existing entry at `obj` (used when the record is created after the entry)."""
    type(entry).objects.filter(pk=entry.pk).update(
        source_type=obj._meta.label_lower, source_id=str(obj.pk),
        reference=entry.reference or str(obj.pk),
    )
    entry.source_type, entry.source_id = obj._meta.label_lower, str(obj.pk)


# --------------------------------------------------------------------------- #
# History backfill
# --------------------------------------------------------------------------- #
def _match_unreferenced_withdrawal(entry):
    """Old withdrawal debits were written before their Withdrawal existed (no reference):
    match the Withdrawal of the same user and amount created within a few seconds."""
    Withdrawal = apps.get_model("wallets", "Withdrawal")
    BalanceTransaction = type(entry)
    user_id = entry.balance.user_id
    window = dt.timedelta(seconds=15)
    taken = BalanceTransaction.objects.filter(
        source_type="wallets.withdrawal", balance__user_id=user_id, entry_type=entry.entry_type,
        source=entry.source,
    ).values_list("source_id", flat=True)
    cand = (Withdrawal.objects.filter(
        user_id=user_id, amount=entry.amount,
        created_at__gte=entry.created_at - window, created_at__lte=entry.created_at + window,
    ).exclude(pk__in=[_as_uuid(x) for x in taken if _as_uuid(x)]).order_by("created_at").first())
    return cand


def backfill_links(stdout=None) -> dict:
    """Link every unlinked entry; returns counts. Idempotent."""
    BalanceTransaction = apps.get_model("wallets", "BalanceTransaction")
    stats = {"checked": 0, "linked": 0, "unlinked": 0, "by_source_unlinked": {}}
    qs = BalanceTransaction.objects.select_related("balance").filter(source_type="").order_by("created_at")
    for e in qs.iterator(chunk_size=500):
        stats["checked"] += 1
        label, pk = resolve_source(e.source, e.reference)
        if not label and e.source in ("withdrawal", "family_accrual_release") and not e.reference:
            wd = _match_unreferenced_withdrawal(e)
            if wd:
                label, pk = "wallets.withdrawal", str(wd.pk)
        if label:
            BalanceTransaction.objects.filter(pk=e.pk).update(source_type=label, source_id=pk)
            stats["linked"] += 1
        else:
            stats["unlinked"] += 1
            stats["by_source_unlinked"][e.source] = stats["by_source_unlinked"].get(e.source, 0) + 1
    return stats


def backfill_balance_after() -> dict:
    """Recompute running balance_after for every balance from its entries (oldest first).

    The running total is anchored on the CURRENT balance (the authoritative number): the
    opening balance = current − Σ(credits − debits). For a balance whose entries fully
    explain it, the opening is 0. Returns {balances, entries, unexplained} where
    `unexplained` lists balances whose opening is not 0 (money that moved without an entry —
    surfaced later as a reconciliation exception, never hidden)."""
    UserBalance = apps.get_model("wallets", "UserBalance")
    BalanceTransaction = apps.get_model("wallets", "BalanceTransaction")
    out = {"balances": 0, "entries": 0, "unexplained": []}
    for bal in UserBalance.objects.all().iterator():
        entries = list(BalanceTransaction.objects.filter(balance=bal).order_by("created_at", "id"))
        net = sum((e.amount if e.entry_type == "credit" else -e.amount) for e in entries) if entries else Decimal("0")
        current = bal.current_balance or Decimal("0")
        opening = current - net
        running = opening
        with transaction.atomic():
            for e in entries:
                running += e.amount if e.entry_type == "credit" else -e.amount
                if e.balance_after != running:
                    BalanceTransaction.objects.filter(pk=e.pk).update(balance_after=running)
                out["entries"] += 1
        out["balances"] += 1
        if opening != 0:
            out["unexplained"].append({"user_id": str(bal.user_id), "opening": str(opening)})
    return out
