"""
DF-06 — payment-gateway events log.

Every Stripe webhook and NOWPayments IPN that reaches the platform is stored (raw payload +
the parsed essentials) BEFORE it is acted on, then marked handled / failed. Duplicates
(same Stripe event id, or the same NOW payment reporting the same status again) and
reversals (refunds, disputes, cancellations) are flagged for reconciliation (M09).

Logging can never break a webhook: every function here swallows its own errors.
"""
from __future__ import annotations

import json
import logging
from decimal import Decimal, InvalidOperation

log = logging.getLogger(__name__)

# Money actually taken back (or contested) after it was received. A dispute's later
# "closed"/"updated" events and refund status updates are follow-ups of the same reversal.
STRIPE_REVERSALS = {"charge.refunded", "charge.dispute.created"}
# A cancelled intent is a reversal only if the payment had succeeded (else nothing was taken).
STRIPE_CANCEL = "payment_intent.canceled"
UNVERIFIED_HOURLY_CAP = 200   # beyond this, unsigned deliveries are only counted in the log
NOW_REVERSALS = {"refunded", "partially_refunded"}


def _dec(value):
    try:
        return Decimal(str(value)) if value not in (None, "") else None
    except (InvalidOperation, ValueError):
        return None


def record_unverified(provider: str, raw: bytes):
    """A delivery whose signature did not verify — kept (truncated) for security review."""
    from .models import PaymentEvent

    try:
        import datetime as dt
        import hashlib

        from django.utils import timezone

        raw = raw or b""
        recent = PaymentEvent.objects.filter(signature_valid=False,
                                             received_at__gte=timezone.now() - dt.timedelta(hours=1)).count()
        if recent >= UNVERIFIED_HOURLY_CAP:
            log.warning("Unverified %s delivery not stored (hourly cap reached)", provider)
            return None
        return PaymentEvent.objects.create(
            provider=provider, signature_valid=False, handled=False, handling_error="invalid signature",
            payload={"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
                     "head": raw[:300].decode("utf-8", "replace")})
    except Exception:
        log.exception("Could not record unverified %s event", provider)
        return None


def record_stripe(event: dict):
    from apps.payments.models import Payment

    from .models import PaymentEvent

    try:
        event_id = event.get("id") or ""
        event_type = event.get("type") or ""
        obj = (event.get("data") or {}).get("object") or {}
        intent_id = obj.get("payment_intent") or (obj.get("id") if str(obj.get("id", "")).startswith("pi_") else "")
        payment = Payment.objects.filter(stripe_payment_intent_id=intent_id).first() if intent_id else None
        amount = obj.get("amount_received") or obj.get("amount_refunded") or obj.get("amount")
        dup = bool(event_id) and PaymentEvent.objects.filter(provider="stripe", event_id=event_id).exists()
        return PaymentEvent.objects.create(
            provider="stripe", event_id=event_id, event_type=event_type, external_ref=intent_id or "",
            order_ref=(obj.get("metadata") or {}).get("payment_id", "") if isinstance(obj.get("metadata"), dict) else "",
            amount=(_dec(amount) / 100) if _dec(amount) is not None else None,  # Stripe: minor units
            currency=(obj.get("currency") or "").upper(), status=obj.get("status") or "",
            signature_valid=True, payment=payment, is_duplicate=dup,
            is_reversal=(event_type in STRIPE_REVERSALS
                         or (event_type == STRIPE_CANCEL and payment is not None and payment.status == "succeeded")),
            payload=json.loads(json.dumps(event, default=str)),
        )
    except Exception:
        log.exception("Could not record Stripe event")
        return None


def record_now(payload: dict, info: dict):
    from .models import PaymentEvent

    try:
        pid = str(info.get("payment_id") or "")
        state = info.get("payment_status") or ""
        order_id = info.get("order_id") or ""
        from apps.payments.models import Payment

        payment = Payment.objects.filter(nowpayments_payment_id=pid).first() if pid else None
        if payment is None and order_id:
            try:  # read-only lookup; the IPN handler itself backfills the payment id
                payment = Payment.objects.filter(id=order_id).first()
            except Exception:
                payment = None
        dup = bool(pid) and PaymentEvent.objects.filter(
            provider="nowpayments", external_ref=pid, status=state, signature_valid=True).exists()
        return PaymentEvent.objects.create(
            provider="nowpayments", event_id=f"{pid}:{state}", event_type=f"payment.{state}",
            external_ref=pid, order_ref=order_id,
            amount=_dec(payload.get("actually_paid") or payload.get("pay_amount")),
            currency=str(payload.get("pay_currency") or "").upper(), status=state,
            signature_valid=True, payment=payment if hasattr(payment, "pk") else None,
            is_duplicate=dup, is_reversal=state in NOW_REVERSALS,
            payload=json.loads(json.dumps(payload, default=str)),
        )
    except Exception:
        log.exception("Could not record NOW event")
        return None


def mark(event, *, handled: bool, error: str = ""):
    if event is None:
        return
    try:
        type(event).objects.filter(pk=event.pk).update(handled=handled, handling_error=(error or "")[:255])
    except Exception:
        log.exception("Could not mark payment event")
