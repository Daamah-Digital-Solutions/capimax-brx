"""
DF-07 — currencies & exchange rates kept with every converted transaction.

The reporting currency is USD. A card payment is charged in USD (rate 1). A crypto payment
is priced in USD and paid in a coin: the coin amount, the USD value that arrived and the
implied rate (USD per coin) on the settlement date are stored on the Payment, so any later
report shows the original currency, the rate and its date. `FxRate` holds reference rates
for any other currency added later (P-06).
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP



def payment_fx(pay):
    """(amount_usd, fx_rate, fx_date) for a succeeded payment, or None.

    Crypto: the rate is the gateway's quote — USD price ÷ coin amount asked (`amount /
    pay_amount`, dated the day the payment was opened); the USD that arrived is `received_amount` (NOW: price × actually_paid ÷
    pay_amount), so an under/over-payment changes the USD value, never the rate. The coin
    amount actually paid is therefore amount_usd ÷ fx_rate.
    """
    if pay.status != "succeeded":
        return None
    when = (pay.succeeded_at or pay.created_at).date()
    usd = pay.received_amount if pay.received_amount is not None else pay.amount
    if pay.pay_currency and pay.pay_amount:
        rate = (Decimal(pay.amount) / Decimal(pay.pay_amount)).quantize(Decimal("0.0000000001"), rounding=ROUND_HALF_UP)
        # D19: the rate is the gateway's quote, fixed when the payment was opened — its date is the
        # quote date, not the (possibly later) settlement date.
        return Decimal(usd), rate, pay.created_at.date()
    if (pay.currency or "usd").lower() == "usd":
        return Decimal(usd), Decimal("1"), when
    from .models import FxRate

    fx = FxRate.objects.filter(currency=pay.currency.upper(), rate_date__lte=when).order_by("-rate_date").first()
    if fx is None:
        return None  # surfaced by data quality: converted amount without a rate
    return (Decimal(pay.amount) * fx.rate_to_usd).quantize(Decimal("0.01")), fx.rate_to_usd, fx.rate_date


def coin_amount_paid(pay):
    """Crypto actually paid, derived from the USD received and the quote rate."""
    if not (pay.pay_currency and pay.amount_usd is not None and pay.fx_rate):
        return None
    return (Decimal(pay.amount_usd) / Decimal(pay.fx_rate)).quantize(Decimal("0.00000001"))


def coin_from_events(pay):
    """(coin, coin amount quoted) a NOWPayments notification reported for this payment, or None.

    Since crypto moved to NOW's hosted invoice the coin is chosen on NOW's page, so the platform
    learns it only from the notification (`pay_currency`, `pay_amount`)."""
    from .models import PaymentEvent

    for e in (PaymentEvent.objects.filter(payment=pay, provider="nowpayments", signature_valid=True)
              .order_by("-received_at").only("payload")[:20]):
        p = e.payload or {}
        coin, amount = str(p.get("pay_currency") or "").strip(), p.get("pay_amount")
        try:
            amount = Decimal(str(amount)) if amount not in (None, "") else None
        except Exception:  # noqa: BLE001
            amount = None
        if coin and amount and amount > 0:
            return coin.lower(), amount
    return None


def fill_coin(pay) -> dict:
    """Keep the coin a crypto payment was made in (from the gateway's notification) on the payment."""
    if pay.provider != "nowpayments" or (pay.pay_currency and pay.pay_amount):
        return {}
    got = coin_from_events(pay)
    if not got:
        return {}
    pay.pay_currency, pay.pay_amount = got
    return {"pay_currency": got[0], "pay_amount": got[1]}


def fill_payment(pay, now=None) -> bool:
    """Stamp `succeeded_at` once (first time the payment is seen succeeded) and keep the USD
    value / rate / rate date in step with what arrived. Never moves `succeeded_at`."""
    from django.utils import timezone

    updates = fill_coin(pay)
    if pay.status != "succeeded":
        if updates:
            type(pay).objects.filter(pk=pay.pk).update(**updates)
        return bool(updates)
    if pay.succeeded_at is None:
        pay.succeeded_at = now or timezone.now()
        updates["succeeded_at"] = pay.succeeded_at
    got = payment_fx(pay)
    if got:
        usd, rate, when = got
        if (pay.amount_usd, pay.fx_rate, pay.fx_date) != (usd, rate, when):
            pay.amount_usd, pay.fx_rate, pay.fx_date = usd, rate, when
            updates.update(amount_usd=usd, fx_rate=rate, fx_date=when)
    if not updates:
        return False
    type(pay).objects.filter(pk=pay.pk).update(**updates)
    return True


def refresh(pk) -> None:
    from apps.payments.models import Payment

    from . import platform_ledger

    p = Payment.objects.filter(pk=pk).first()
    if p is not None and fill_payment(p):
        platform_ledger.project(p)


def on_payment_saved(sender, instance, **kwargs):
    if instance.status in ("succeeded", "failed"):
        from .hooks import after_commit

        pk = instance.pk
        after_commit(lambda: refresh(pk), "payment fx")


def backfill() -> int:
    """History: `succeeded_at` = the last change of a payment already succeeded before this
    field existed (best evidence available; documented in the data dictionary)."""
    from apps.payments.models import Payment

    n = 0
    for p in Payment.objects.filter(status="succeeded").iterator():
        n += fill_payment(p, now=p.updated_at)
    # a crypto payment that did not complete still names the coin it was (partly) paid in
    for p in Payment.objects.filter(provider="nowpayments", pay_currency="").exclude(status="succeeded").iterator():
        n += fill_payment(p)
    return n
