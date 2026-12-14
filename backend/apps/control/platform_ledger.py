"""
DF-04 — client money separated from platform revenue.

`PlatformLedgerEntry` holds three independent books derived from the source records:

* revenue       — the platform's own fees, net of what it gives back (Pronova discount, the
                  LP's share of trading fees, refunded instant-payout fees);
* client_money  — clients' money: cash that entered or left the platform from/to the outside
                  world (deposits, direct gateway purchases net of the fee inside them, crypto paid
                  short and returned to the wallet, the net amount paid out on a withdrawal, cash a
                  gateway refunded) and every fee the platform then took out of it (a fee paid from a
                  wallet or a balance leaves client money as it enters revenue — never in both);
* payable       — amounts the platform allocated to parties and credited to their wallets:
                  owner/developer sale proceeds, broker commissions, investor distributions.
                  It is a FLOW book (what was allocated in a period, by party); the money then
                  sits in the party's wallet until withdrawn, so it is never added to client
                  money a second time and has no "outstanding" balance of its own.

Every entry is dated with an immutable event time (minted / succeeded / credited / delivered /
created) — never `updated_at` — so a closed period re-extracts to the same figures as long as its
records do not change. One later change does reach back: a purchase refunded to the wallet after
its period loses the fee booked on its purchase date, and its payment's client money grows by that
fee. A gateway refund, by contrast, is booked on its own date and never moves an earlier period.
A change that reaches back is what an approved copy's comparison shows and a recorded correction
explains (P-04, M14-C5).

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
from django.db.models import Q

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
        if _fee_from_client_money(inv):
            out.append(_from_client_money(out[-1]))
    return out


def _purchase_method(inv):
    """How a purchase was paid — a part of a plan sold on follows the purchase it was split from."""
    from apps.investments.models import PLAN_SPLIT_METHOD, Investment

    for _ in range(20):
        if inv is None or inv.payment_method != PLAN_SPLIT_METHOD:
            break
        plan = inv.installment_plan
        origin = plan.split_from if plan is not None else None
        if origin is None:
            break
        inv = Investment.objects.filter(installment_plan=origin).order_by("created_at").first()
    return inv.payment_method if inv is not None else None


def _fee_from_client_money(inv) -> bool:
    """Whether a purchase's fee came out of money clients held: a wallet purchase, or a part of a plan
    whose charge is counted on its original purchase (that charge's client money keeps the part's fee).
    Not a Nova Sukuk purchase (no money entered client money), nor a fee inside the buyer's own card or
    crypto charge — and a card / crypto purchase with no confirmed charge has nothing to take it from."""
    from apps.investments.models import PLAN_SPLIT_METHOD
    from apps.investments.services import BALANCE_METHOD, SUKUK_METHOD

    if inv.payment_method == PLAN_SPLIT_METHOD:
        return _purchase_method(inv) != SUKUK_METHOD
    return inv.payment_method == BALANCE_METHOD


def _direct_payment(**flt):
    """Succeeded gateway charges that paid a record straight (not through a wallet top-up)."""
    return apps.get_model("payments", "Payment").objects.filter(status="succeeded", deposit__isnull=True, **flt)


def _from_client_money(fee: dict) -> dict:
    """The client-money side of a fee paid out of money clients held."""
    return dict(fee, book=Book.CLIENT_MONEY, category=Cat.FEE_TO_REVENUE, amount=-Decimal(fee["amount"]),
                memo=f"{fee.get('memo') or 'Fee'} — paid from client money")


def _installment_payment(ip):
    out = []
    if ip.status == "paid" and (ip.fee_amount or ZERO) > 0:
        plan = ip.plan
        out.append(dict(book=Book.REVENUE, category=Cat.INSTALLMENT_FEE, amount=ip.fee_amount,
                        at=ip.paid_at or ip.due_date, party=plan.investor,
                        property=plan.property,
                        memo=f"Installment {ip.sequence} fee"))
        # paid by its own gateway charge, or by an early payoff charge anchored on it or an earlier row
        from django.db.models import Q

        direct = _direct_payment().filter(
            Q(installment_payment=ip) | Q(is_installment_payoff=True, installment_payment__plan_id=ip.plan_id,
                                          installment_payment__sequence__lte=ip.sequence))
        if not direct.exists():
            out.append(_from_client_money(out[-1]))
    return out


def _secondary_listing(lst):
    out = []
    if lst.status == "completed":
        net = (lst.platform_fee_amount or ZERO) + (lst.seller_fee_amount or ZERO) - (lst.lp_fee_share_amount or ZERO)
        out.append(dict(book=Book.REVENUE, category=Cat.SECONDARY_FEE, amount=net,
                        at=lst.completed_at or lst.created_at, party=lst.seller,
                        property=_property_by_slug(lst.property_id),
                        memo=f"Secondary sale {lst.token_amount} {lst.token_symbol}"))
        out.append(_from_client_money(out[-1]))   # paid out of the buyer's and seller's balances
    return out


def _lp_listing(lst):
    out = []
    if lst.status == "completed":
        net = (lst.platform_fee_amount or ZERO) - (lst.lp_fee_share_amount or ZERO)
        out.append(dict(book=Book.REVENUE, category=Cat.LP_FEE, amount=net,
                        at=lst.completed_at or lst.created_at, party=lst.seller,
                        property=_property_by_slug(lst.property_id),
                        memo=f"LP market sale {lst.token_amount} {lst.token_symbol}"))
        out.append(_from_client_money(out[-1]))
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
            out.append(_from_client_money(out[-1]))   # kept back out of the client's withdrawal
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
    inv = pay.investment
    party, prop = _payer_and_property(pay)
    if pay.status == "succeeded" and not pay.deposit_id:
        gross = pay.amount_usd or pay.received_amount or pay.amount
        # The charge includes the platform's fee, which is booked as REVENUE by `_investment` /
        # `_installment_payment`. Client money is the rest — otherwise the fee would sit in both books.
        # A purchase refunded to the wallet earned no fee: the whole charge is the client's.
        refunded_to_wallet = inv is not None and bool(inv.refunded_at) and not pay.installment_payment_id
        amount = gross - (ZERO if refunded_to_wallet else _fee_in_payment(pay))
        crypto = bool(pay.pay_currency) and pay.pay_amount
        if crypto:
            # keep the coin amount in step with the USD figure (same share of what was paid)
            coin = coin_amount_paid(pay) or pay.pay_amount
            original = (Decimal(coin) * amount / gross).quantize(Decimal("0.00000001")) if gross else coin
        else:
            original = amount
        out.append(dict(book=Book.CLIENT_MONEY, category=Cat.PURCHASE, amount=amount,
                        at=pay.succeeded_at or pay.created_at, party=party, property=prop,
                        currency=(pay.pay_currency.upper() if crypto else (pay.currency or "usd").upper()),
                        amount_original=original,
                        fx_rate=pay.fx_rate, fx_date=pay.fx_date,
                        memo=f"{pay.provider} payment"))
    return out


def _payer(pay):
    ip = pay.installment_payment if pay.installment_payment_id else None
    if ip is not None:
        return ip.plan.investor
    dep = pay.deposit if pay.deposit_id else None
    return dep.user if dep is not None else None


def _payer_and_property(pay):
    """Who paid and for which property. An installment charge also names the plan's first purchase,
    so the plan's current holder comes first (a plan taken over is paid by its taker)."""
    ip = pay.installment_payment if pay.installment_payment_id else None
    if ip is not None:
        return ip.plan.investor, ip.plan.property
    inv = pay.investment if pay.investment_id else None
    if inv is not None:
        return inv.user, inv.property
    return _payer(pay), None


REFUND_EVENTS = {"stripe": {"event_type": "charge.refunded"}, "nowpayments": {"status": "refunded"}}


def _payment_event(ev):
    """Cash a gateway handed back to the payer after the payment succeeded — one entry per refund
    notification, dated by it, so a later refund never moves an earlier period. Stripe reports the
    charge's cumulative refunded amount on each `charge.refunded` (an entry is what it adds to the
    largest reported before it); NOWPayments' `refunded` returns the whole payment. Not booked: a
    dispute (contested, not returned) and NOWPayments' `partially_refunded` (its notification does
    not state the refunded amount) — both stay exceptions for finance."""
    from django.db.models import Max

    from .models import PaymentEvent

    pay = ev.payment if ev.payment_id else None
    flt = REFUND_EVENTS.get(ev.provider)
    if (pay is None or pay.status != "succeeded" or not ev.signature_valid or ev.is_duplicate or not flt
            or any(getattr(ev, k) != v for k, v in flt.items())):
        return []
    gross = Decimal(pay.amount_usd or pay.received_amount or pay.amount or 0)
    earlier = (PaymentEvent.objects.filter(payment=pay, signature_valid=True, is_duplicate=False, **flt)
               .filter(Q(received_at__lt=ev.received_at) | Q(received_at=ev.received_at, pk__lt=ev.pk)))
    if ev.provider == "stripe":
        before = min(Decimal(earlier.aggregate(a=Max("amount"))["a"] or 0), gross)
        usd = min(Decimal(ev.amount or 0), gross) - before
    else:
        usd = ZERO if earlier.exists() else gross
    if usd <= 0:
        return []
    party, prop = _payer_and_property(pay)
    return [dict(book=Book.CLIENT_MONEY, category=Cat.GATEWAY_REFUND, amount=-usd, at=ev.received_at,
                 party=party, property=prop, memo=f"{pay.provider} refund to the payer")]


def _refund_events(pay):
    from .models import PaymentEvent

    flt = REFUND_EVENTS.get(pay.provider)
    return PaymentEvent.objects.filter(payment=pay, **flt) if flt else PaymentEvent.objects.none()


def _transfer(t):
    out = []
    if t.status == "delivered" and (t.fee_amount or ZERO) > 0:
        out.append(dict(book=Book.REVENUE, category=Cat.TRANSFER_FEE, amount=t.fee_amount,
                        at=t.delivered_at or t.created_at, party=t.sender,
                        property=_property_by_slug(t.property_slug),
                        memo=f"{t.kind} {t.reference} fee"))
        out.append(_from_client_money(out[-1]))   # paid from the sender's wallet
    return out


def _balance_entry(entry):
    if entry.source == "crypto_underpaid_refund":
        return _returned_to_wallet(entry)
    return _owner_credit(entry)


def _returned_to_wallet(entry):
    """Crypto paid short of a purchase: the purchase was cancelled and what arrived went back to the
    payer's wallet — cash that entered the platform and is now client money, booked in USD (what the
    wallet received) on the day each amount was returned."""
    Payment = apps.get_model("payments", "Payment")
    pid = (entry.reference or "").split(":")[0]
    pay = Payment.objects.filter(pk=pid).first() if _is_uuid(pid) else None
    prop = None
    if pay is not None:
        prop = _payer_and_property(pay)[1]
    return [dict(book=Book.CLIENT_MONEY, category=Cat.PURCHASE, amount=entry.amount, at=entry.created_at,
                 party=entry.balance.user, property=prop,
                 memo=f"{pay.provider if pay else 'crypto'} payment below the amount due — returned to the wallet")]


def _is_uuid(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
    except (TypeError, ValueError):
        return False
    return True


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
    "wallets.balancetransaction": _balance_entry,
    "control.paymentevent": _payment_event,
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
        if _label(obj) == "investments.investment":
            # the purchase's charge keeps the client's money net of the purchase's (current) fee
            for p in _direct_payment(investment=obj, installment_payment__isnull=True):
                _sync(p, _payment(p))
        elif _label(obj) == "installments.installmentpayment":
            from django.db.models import Q as _Q

            for p in _direct_payment().filter(
                    _Q(installment_payment=obj) | _Q(is_installment_payoff=True, installment_payment__plan_id=obj.plan_id,
                                                     installment_payment__sequence__lte=obj.sequence)):
                _sync(p, _payment(p))
        if _label(obj) == "payments.payment":
            for ev in _refund_events(obj):   # refunds are capped at what the payment took
                _sync(ev, _payment_event(ev))
            # whether a fee came out of client money depends on how it was paid
            if obj.investment_id:
                inv = apps.get_model("investments", "Investment").objects.filter(pk=obj.investment_id).first()
                if inv is not None:
                    _sync(inv, _investment(inv))
            if obj.installment_payment_id:
                IP = apps.get_model("installments", "InstallmentPayment")
                ip = IP.objects.select_related("plan").filter(pk=obj.installment_payment_id).first()
                rows = ([ip] if ip is not None and not obj.is_installment_payoff else
                        IP.objects.filter(plan_id=ip.plan_id, sequence__gte=ip.sequence) if ip is not None else [])
                for r in rows:
                    _sync(r, _installment_payment(r))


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
    from .hooks import after_commit

    # what a gateway reports changes the payment's entries (its coin, and its refunds)
    payment_pk = instance.payment_id if label == "control.paymentevent" else None
    if payment_pk:
        ev_pk = instance.pk
        after_commit(lambda: project_by_ref("control.paymentevent", ev_pk), "ledger control.paymentevent")
        def _again():
            from . import fx

            fx.refresh(payment_pk)   # a notification may name the coin paid in
            project_by_ref("payments.payment", payment_pk)

        after_commit(_again, "ledger payments.payment")
        return
    if label not in PROJECTORS:
        return
    if label == "wallets.balancetransaction" and instance.source not in BALANCE_SOURCES:
        return

    pk = instance.pk
    after_commit(lambda: project_by_ref(label, pk), f"ledger {label}")


BALANCE_SOURCES = ("primary_sale", "crypto_underpaid_refund")


def backfill(stdout=None) -> dict:
    counts = {}
    for label in PROJECTORS:
        model = apps.get_model(label)
        qs = model._base_manager.all()
        if label == "wallets.balancetransaction":
            qs = qs.filter(source__in=BALANCE_SOURCES)
        elif label == "control.paymentevent":
            qs = qs.filter(Q(event_type="charge.refunded") | Q(status="refunded"))
        n = 0
        for obj in qs.iterator(chunk_size=500):
            project(obj)
            n += 1
        counts[label] = n
    return counts
