"""
DF-04 — client money separated from platform revenue.

`PlatformLedgerEntry` holds three independent books derived from the source records:

* revenue       — the platform's own fees, net of what it gives back (Pronova discount, the
                  LP's share of trading fees, refunded instant-payout fees);
* client_money  — cash that entered or left the platform from/to the outside world
                  (deposits, direct gateway purchases, the net amount actually paid out on a
                  withdrawal — the instant fee kept back is revenue, not cash out);
* payable       — amounts the platform allocated to parties and credited to their wallets:
                  owner/developer sale proceeds, broker commissions, investor distributions.
                  It is a FLOW book (what was allocated in a period, by party); the money then
                  sits in the party's wallet until withdrawn, so it is never added to client
                  money a second time and has no "outstanding" balance of its own.

Every entry is dated with an immutable event time (minted / succeeded / credited / delivered /
created) — never `updated_at` — so a closed period re-extracts to the same figures (P-04).

Each entry is keyed by (book, category, source record), so projecting the same record again
updates its entry instead of adding one, and a record that stops qualifying (refunded,
cancelled) loses its entry. The SAME `project()` runs live (post-commit signal) and for the
history since launch (`backfill()`), so the figures can never drift apart (P-02).
"""
from __future__ import annotations

from decimal import Decimal

import logging

from django.apps import apps
from django.db import IntegrityError, transaction

from .models import PlatformLedgerEntry as PLE

ZERO = Decimal("0")
logger = logging.getLogger(__name__)
Book, Cat = PLE.Book, PLE.Category


def _label(obj):
    return obj._meta.label_lower


def _is_test(user=None, prop=None) -> bool:
    return bool(getattr(user, "is_test", False) or getattr(prop, "is_test", False))


def _property_by_slug(slug):
    if not slug:
        return None
    Property = apps.get_model("properties", "Property")
    return Property.objects.filter(slug=slug).only("id", "is_test", "country", "legal_entity").first()


def _account_of(obj):
    """The platform bank account the money went through (deposits, withdrawals, LP money), if known."""
    try:
        return getattr(obj, "platform_account", None)
    except Exception:  # noqa: BLE001 — a dangling FK reads as unknown
        return None


def entity_for(prop, acct) -> str:
    """D4 — which legal entity an entry belongs to: the property's own entity (SPV) when it has
    one, else the entity holding the platform bank account the money went through, else the
    platform's operating entity (settings.CONTROL_PLATFORM_ENTITY; blank until it is set)."""
    from django.conf import settings

    return ((getattr(prop, "legal_entity", "") if prop is not None else "")
            or (acct.legal_entity if acct is not None else "")
            or getattr(settings, "CONTROL_PLATFORM_ENTITY", "") or "")


def _sync(obj, wanted: list[dict]):
    """Make the ledger entries of `obj` exactly `wanted` (each: book, category, amount, …)."""
    from .refs import ref

    st, sid = _label(obj), str(obj.pk)
    acct = _account_of(obj)
    keep = set()
    for w in wanted:
        amount = Decimal(w["amount"]).quantize(Decimal("0.01"))
        if amount == 0:
            continue
        keep.add((w["book"], w["category"]))
        prop = w.get("property")
        party = w.get("party")
        key = dict(book=w["book"], category=w["category"], source_type=st, source_id=sid)
        defaults = dict(
            amount_usd=amount, currency=w.get("currency") or "USD",
            amount_original=w.get("amount_original"), fx_rate=w.get("fx_rate"),
            fx_date=w.get("fx_date"), occurred_at=w["at"], party=party,
            property=prop, source_ref=ref(obj)[:40], memo=(w.get("memo") or "")[:255],
            legal_entity=entity_for(prop, acct)[:160],
            country=((getattr(prop, "country", "") if prop else "") or (acct.country if acct else "") or "")[:80],
            is_test=_is_test(party, prop),
        )
        try:
            with transaction.atomic():
                PLE.objects.update_or_create(**key, defaults=defaults)
        except IntegrityError:
            # Two processes projected the same record at once — the other insert won; update it.
            PLE.objects.filter(**key).update(**defaults)
    stale = PLE.objects.filter(source_type=st, source_id=sid)
    for e in stale:
        if (e.book, e.category) not in keep:
            e.delete()


# --------------------------------------------------------------------------- #
# Projectors — one per source model
# --------------------------------------------------------------------------- #
def _investment(inv):
    from apps.investments.models import RESALE_PAYMENT_METHODS

    out = []
    # A partial plan sale (PLAN_SPLIT_METHOD) moves part of the original purchase fee onto the
    # new investment, which keeps the original minted_at — so the fee stays booked once, at
    # the original sale date, split across the two records.
    if (inv.payment_status == "completed" and inv.payment_method not in RESALE_PAYMENT_METHODS
            and not inv.refunded_at):
        net = (inv.fee_amount or ZERO) - (inv.discount_amount or ZERO)
        out.append(dict(book=Book.REVENUE, category=Cat.PURCHASE_FEE, amount=net,
                        at=inv.minted_at or inv.created_at, party=inv.user, property=inv.property,
                        memo=f"Purchase fee {inv.token_amount} {inv.token_symbol}"
                             + (f" (Pronova discount −{inv.discount_amount})" if inv.discount_amount else "")))
    return out


def _installment_payment(ip):
    out = []
    if ip.status == "paid" and (ip.fee_amount or ZERO) > 0:
        plan = ip.plan
        out.append(dict(book=Book.REVENUE, category=Cat.INSTALLMENT_FEE, amount=ip.fee_amount,
                        at=ip.paid_at or ip.due_date, party=plan.investor,
                        property=plan.property,
                        memo=f"Installment {ip.sequence} fee"))
    return out


def _secondary_listing(lst):
    out = []
    if lst.status == "completed":
        net = (lst.platform_fee_amount or ZERO) + (lst.seller_fee_amount or ZERO) - (lst.lp_fee_share_amount or ZERO)
        out.append(dict(book=Book.REVENUE, category=Cat.SECONDARY_FEE, amount=net,
                        at=lst.completed_at or lst.created_at, party=lst.seller,
                        property=_property_by_slug(lst.property_id),
                        memo=f"Secondary sale {lst.token_amount} {lst.token_symbol}"))
    return out


def _lp_listing(lst):
    out = []
    if lst.status == "completed":
        net = (lst.platform_fee_amount or ZERO) - (lst.lp_fee_share_amount or ZERO)
        out.append(dict(book=Book.REVENUE, category=Cat.LP_FEE, amount=net,
                        at=lst.completed_at or lst.created_at, party=lst.seller,
                        property=_property_by_slug(lst.property_id),
                        memo=f"LP market sale {lst.token_amount} {lst.token_symbol}"))
    return out


def _withdrawal(wd):
    BalanceTransaction = apps.get_model("wallets", "BalanceTransaction")
    out = []
    if wd.status == "completed":
        from django.db.models import Sum

        # The payout sends (amount − instant fee). If the instant payout then fails, the fee is
        # credited back to the wallet (and fee_amount reset to 0) — but the cash that left is
        # still amount − original fee. So: original fee = max(fee_amount, refunded); cash out =
        # amount − original fee; revenue = original fee − refunded.
        refunded = BalanceTransaction.objects.filter(
            source="instant_fee_refund", reference=str(wd.pk)).aggregate(s=Sum("amount"))["s"] or ZERO
        original_fee = max(wd.fee_amount or ZERO, refunded)
        fee_kept = original_fee - refunded
        out.append(dict(book=Book.CLIENT_MONEY, category=Cat.WITHDRAWAL, amount=-((wd.amount or ZERO) - original_fee),
                        at=wd.processed_at or wd.created_at, party=wd.user,
                        memo=f"Withdrawal {wd.reference}"))
        if fee_kept > 0:
            out.append(dict(book=Book.REVENUE, category=Cat.WITHDRAWAL_FEE, amount=fee_kept,
                            at=wd.processed_at or wd.created_at, party=wd.user,
                            memo=f"Instant payout fee {wd.reference}"))
    return out


def _lp_transaction(tx):
    out = []
    if tx.status == "completed" and tx.tx_type == "withdrawal":
        out.append(dict(book=Book.CLIENT_MONEY, category=Cat.WITHDRAWAL, amount=-(tx.amount or ZERO),
                        at=tx.processed_at or tx.created_at, party=tx.lp.user,
                        memo="Liquidity provider withdrawal"))
    return out


def _deposit(dep):
    out = []
    if dep.status == "completed" and dep.credited:
        out.append(dict(book=Book.CLIENT_MONEY, category=Cat.DEPOSIT, amount=dep.amount,
                        at=dep.credited_at or dep.created_at, party=dep.user,
                        memo=f"Top-up ({dep.payment_method})"))
    return out


def _fee_in_payment(pay) -> Decimal:
    """The platform fee carried inside a gateway charge (what revenue books for the same money).

    * purchase / down payment — the investment's fee less the Pronova discount (settlement_amount);
    * one installment          — that row's installment fee;
    * early payoff             — the fees of every row it settled (the anchor row and all after it;
                                 rows are paid in sequence, so those were exactly the unpaid ones).
    """
    ip = getattr(pay, "installment_payment", None)
    if ip is not None:
        if pay.is_installment_payoff:
            from django.db.models import Sum

            return ip.plan.payments.filter(sequence__gte=ip.sequence).aggregate(
                s=Sum("fee_amount"))["s"] or ZERO
        return ip.fee_amount or ZERO
    inv = pay.investment
    if inv is None:
        return ZERO
    from apps.investments.models import RESALE_PAYMENT_METHODS

    if inv.payment_method in RESALE_PAYMENT_METHODS:
        return ZERO
    return (inv.fee_amount or ZERO) - (inv.discount_amount or ZERO)


def _payment(pay):
    from .fx import coin_amount_paid

    """Money paid straight through a gateway for a purchase or an installment (top-ups are
    booked from their Deposit, so they are not counted twice)."""
    out = []
    if pay.status == "succeeded" and not pay.deposit_id:
        gross = pay.amount_usd or pay.received_amount or pay.amount
        inv = pay.investment
        # The charge includes the platform's fee, which is booked as REVENUE by `_investment` /
        # `_installment_payment`. Client money is the rest — otherwise the fee would sit in both books.
        amount = gross - _fee_in_payment(pay)
        crypto = bool(pay.pay_currency) and pay.pay_amount
        if crypto:
            # keep the coin amount in step with the USD figure (same share of what was paid)
            coin = coin_amount_paid(pay) or pay.pay_amount
            original = (Decimal(coin) * amount / gross).quantize(Decimal("0.00000001")) if gross else coin
        else:
            original = amount
        out.append(dict(book=Book.CLIENT_MONEY, category=Cat.PURCHASE, amount=amount,
                        at=pay.succeeded_at or pay.created_at, party=inv.user if inv else None,
                        property=inv.property if inv else None,
                        currency=(pay.pay_currency.upper() if crypto else (pay.currency or "usd").upper()),
                        amount_original=original,
                        fx_rate=pay.fx_rate, fx_date=pay.fx_date,
                        memo=f"{pay.provider} payment"))
    return out


def _transfer(t):
    out = []
    if t.status == "delivered" and (t.fee_amount or ZERO) > 0:
        out.append(dict(book=Book.REVENUE, category=Cat.TRANSFER_FEE, amount=t.fee_amount,
                        at=t.delivered_at or t.created_at, party=t.sender,
                        property=_property_by_slug(t.property_slug),
                        memo=f"{t.kind} {t.reference} fee"))
    return out


def _owner_credit(entry):
    out = []
    if entry.source == "primary_sale":
        prop = None
        if entry.source_type == "investments.investment":
            inv = apps.get_model("investments", "Investment").objects.filter(pk=entry.source_id).first()
            prop = inv.property if inv else None
        elif entry.source_type == "installments.installmentpayment":
            ip = apps.get_model("installments", "InstallmentPayment").objects.filter(pk=entry.source_id).first()
            prop = ip.plan.property if ip else None
        out.append(dict(book=Book.PAYABLE, category=Cat.OWNER_PAYABLE, amount=entry.amount,
                        at=entry.created_at, party=entry.balance.user, property=prop, memo=entry.memo))
    return out


def _commission(c):
    return [dict(book=Book.PAYABLE, category=Cat.BROKER_PAYABLE, amount=c.commission,
                 at=c.created_at, party=c.broker.user, property=_property_by_slug(c.property_slug),
                 memo=f"Commission {c.rate_applied or '—'}% on {c.gross}")]


def _distribution(d):
    out = []
    if d.status == "paid":
        out.append(dict(book=Book.PAYABLE, category=Cat.DISTRIBUTION, amount=d.pool_amount_usd,
                        at=d.created_at, property=_property_by_slug(d.property_id),
                        memo=f"Distribution {d.period_label}"))
    return out


PROJECTORS = {
    "investments.investment": _investment,
    "installments.installmentpayment": _installment_payment,
    "secondary_market.secondarymarketlisting": _secondary_listing,
    "lp.lpmarketlisting": _lp_listing,
    "wallets.withdrawal": _withdrawal,
    "lp.lptransaction": _lp_transaction,
    "wallets.deposit": _deposit,
    "payments.payment": _payment,
    "transfers.unittransfer": _transfer,
    "wallets.balancetransaction": _owner_credit,
    "broker.brokercommission": _commission,
    "distributions.distribution": _distribution,
}


def project(obj) -> None:
    fn = PROJECTORS.get(_label(obj))
    if fn is None:
        return
    from . import audit

    with audit.suspended():  # derived data; the source change itself is audited
        _sync(obj, fn(obj))


def project_by_ref(label, pk) -> None:
    model = apps.get_model(label)
    obj = model._base_manager.filter(pk=pk).first()
    if obj is not None:
        project(obj)
    else:
        from . import audit

        with audit.suspended():
            PLE.objects.filter(source_type=label, source_id=str(pk)).delete()


def on_saved(sender, instance, **kwargs):
    label = sender._meta.label_lower
    if label not in PROJECTORS:
        return
    if label == "wallets.balancetransaction" and instance.source != "primary_sale":
        return
    from .hooks import after_commit

    pk = instance.pk
    after_commit(lambda: project_by_ref(label, pk), f"ledger {label}")


def backfill(stdout=None) -> dict:
    counts = {}
    for label in PROJECTORS:
        model = apps.get_model(label)
        qs = model._base_manager.all()
        if label == "wallets.balancetransaction":
            qs = qs.filter(source="primary_sale")
        n = 0
        for obj in qs.iterator(chunk_size=500):
            project(obj)
            n += 1
        counts[label] = n
    return counts
