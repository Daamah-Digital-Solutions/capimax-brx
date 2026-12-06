"""
Payments API — Phase 5 Wave 1 (Stripe card). SPEC §6.

  POST /api/payments/stripe/create-intent/  Start a card payment for an investment
                                            (auth + KYC-approved). Returns the
                                            client_secret the browser confirms with
                                            Stripe directly. 503 when keys deferred.
  GET  /api/payments/stripe/config/         Browser-safe publishable key.
  POST /api/payments/stripe/webhook/        PUBLIC, SIGNATURE-VERIFIED. The ONLY path
                                            that completes payment + triggers mint.

Minting is gated on the signed webhook, never on a frontend success. Raw card data
never reaches this server (Stripe Elements tokenises it in the browser).
"""
import logging
import os

from django.conf import settings
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import KYCApprovedPermission
from apps.investments.models import Investment, PaymentStatus

from . import nowpayments_service, stripe_service
from .models import Payment, SukukCertificate
from .saved_cards import charge_kwargs
from .services import (
    get_or_create_payment,
    mark_payment_failed,
    process_successful_payment,
)

log = logging.getLogger(__name__)


class StripeConfigView(APIView):
    """Return the browser-safe publishable key (empty when Stripe is deferred)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(
            {
                "configured": stripe_service.is_configured(),
                "publishable_key": stripe_service.publishable_key(),
            }
        )


class CreateStripeIntentView(APIView):
    """
    Start a Stripe payment for one of the caller's investments. Serves BOTH the "card"
    method and the branded "pronova" rail — Pronova settles over the SAME Stripe charge but
    for the DISCOUNTED total (investment.settlement_amount already nets the platform-absorbed
    discount). Requires an approved KYC (investing is KYC-gated) + ownership of the investment.
    """

    permission_classes = [IsAuthenticated, KYCApprovedPermission]

    def post(self, request):
        investment_id = request.data.get("investment_id")
        if not investment_id:
            return Response(
                {"detail": "investment_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            investment = Investment.objects.get(id=investment_id, user=request.user)
        except (Investment.DoesNotExist, ValueError, Exception):
            return Response(
                {"detail": "Investment not found."}, status=status.HTTP_404_NOT_FOUND
            )

        if investment.payment_method not in ("card", "pronova"):
            return Response(
                {"detail": "This investment is not a card/Pronova payment."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if investment.payment_status not in (PaymentStatus.PENDING, PaymentStatus.PROCESSING):
            return Response(
                {"detail": "This investment is not awaiting payment."},
                status=status.HTTP_409_CONFLICT,
            )
        if not stripe_service.is_configured():
            return Response(
                {"configured": False, "code": "stripe_unconfigured",
                 "detail": "Card payments are not configured yet."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        # Charge the amount due for THIS payment = `settlement_amount` (token value + the
        # buyer-borne platform/management fee, LESS the platform-absorbed Pronova discount for
        # a pronova buy), so the charge equals the displayed total. For an installment this is
        # the down-payment + the full fee (charged once).
        payment = get_or_create_payment(
            investment, amount=investment.settlement_amount, currency="usd"
        )
        try:
            intent = stripe_service.create_payment_intent(
                amount=investment.settlement_amount,
                currency=payment.currency,
                metadata={"investment_id": str(investment.id), "payment_id": str(payment.id)},
                **charge_kwargs(request.user, (request.data or {}).get("saved_card_id")),
            )
        except stripe_service.StripeError:
            log.warning("Stripe intent creation failed for investment %s", investment.id)
            return Response(
                {"detail": "Could not start the payment. Please try again."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        payment.stripe_payment_intent_id = intent["id"]
        payment.save(update_fields=["stripe_payment_intent_id", "updated_at"])
        investment.payment_status = PaymentStatus.PROCESSING
        investment.save(update_fields=["payment_status", "updated_at"])

        return Response(
            {
                "client_secret": intent["client_secret"],
                "publishable_key": stripe_service.publishable_key(),
                "payment_id": str(payment.id),
                "investment_id": str(investment.id),
            }
        )


class StripeWebhookView(APIView):
    """
    Stripe webhook receiver — the AUTOMATION HINGE. PUBLIC + signature-verified.
    We act ONLY on a verified signature; an invalid/absent signature is rejected
    (400) and changes nothing. payment_intent.succeeded → complete + mint (idempotent);
    payment_intent.payment_failed → mark failed, no mint.
    """

    permission_classes = [AllowAny]
    authentication_classes = []  # truly public; never evaluate a JWT here

    def post(self, request):
        raw = request.body or b""
        signature = request.headers.get(stripe_service.SIGNATURE_HEADER, "")

        if not stripe_service.webhook_configured():
            return Response(
                {"detail": "Stripe webhook is not configured."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        from apps.control import gateway

        event = stripe_service.verify_and_parse_webhook(raw, signature)
        if event is None:
            log.warning("Rejected Stripe webhook with bad/absent signature.")
            gateway.record_unverified("stripe", raw)
            return Response(
                {"detail": "Invalid signature."}, status=status.HTTP_400_BAD_REQUEST
            )

        # Control Center DF-06: every verified notification is stored before it is acted on.
        logged = gateway.record_stripe(event)
        event_type = event.get("type", "")
        obj = (event.get("data") or {}).get("object") or {}
        intent_id = obj.get("id") or ""

        if event_type == "payment_intent.succeeded" and intent_id:
            try:
                process_successful_payment(intent_id)
            except Exception as exc:  # noqa: BLE001 - ack so Stripe stops retrying; logged
                log.exception("Error processing succeeded intent %s", intent_id)
                gateway.mark(logged, handled=False, error=f"{type(exc).__name__}: {exc}")
                return Response({"ok": True, "handled": False})
        elif event_type == "payment_intent.payment_failed" and intent_id:
            reason = (obj.get("last_payment_error") or {}).get("message", "")
            mark_payment_failed(intent_id, reason=reason)

        if event_type in gateway.STRIPE_REVERSALS:
            # Not processed automatically — left open so it shows up for manual review.
            gateway.mark(logged, handled=False, error="refund / dispute — needs manual review")
        else:
            gateway.mark(logged, handled=True)
        return Response({"ok": True})


# --------------------------------------------------------------------------- #
# NOW Payments (Phase 5 Wave 2 — crypto). Same architecture as Stripe above.
# --------------------------------------------------------------------------- #
def crypto_min_amount_block(amount, pay_currency):
    """
    Guard a crypto create against NOW's per-currency minimum. When NOW's minimum for
    `pay_currency` exceeds `amount` (USD), return a 400 Response carrying a localizable
    `amount_below_minimum` code + the whole-dollar minimum, so the client can tell the buyer
    the exact figure instead of the generic "couldn't start" error. Returns None when the
    payment may proceed — above the minimum, or the minimum is unknown (never block on a
    lookup failure; the create call remains the real gate).
    """
    import math

    min_usd = nowpayments_service.get_min_amount(pay_currency)
    if min_usd is not None and float(amount) < float(min_usd):
        min_display = math.ceil(float(min_usd))  # round UP to a whole dollar — safe + clean
        return Response(
            {
                "code": "amount_below_minimum",
                "detail": (
                    f"The minimum crypto payment for {pay_currency.upper()} is about "
                    f"${min_display}. Increase the amount or choose another currency."
                ),
                "min_amount": min_display,
                "currency": pay_currency,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    return None


class CreateNowPaymentsView(APIView):
    """
    Start a crypto payment for one of the caller's investments via NOW Payments.
    Requires approved KYC + ownership + a crypto-method, payable investment. Returns
    the REAL deposit address / amount / currency the user pays. 503 when deferred.
    """

    permission_classes = [IsAuthenticated, KYCApprovedPermission]

    def post(self, request):
        investment_id = request.data.get("investment_id")
        pay_currency = (request.data.get("pay_currency") or "").strip().lower()
        if not investment_id or not pay_currency:
            return Response(
                {"detail": "investment_id and pay_currency are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            investment = Investment.objects.get(id=investment_id, user=request.user)
        except (Investment.DoesNotExist, ValueError, Exception):
            return Response(
                {"detail": "Investment not found."}, status=status.HTTP_404_NOT_FOUND
            )
        if investment.payment_method != "crypto":
            return Response(
                {"detail": "This investment is not a crypto payment."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if investment.payment_status not in (PaymentStatus.PENDING, PaymentStatus.PROCESSING):
            return Response(
                {"detail": "This investment is not awaiting payment."},
                status=status.HTTP_409_CONFLICT,
            )
        if not nowpayments_service.is_configured():
            return Response(
                {"configured": False, "code": "nowpayments_unconfigured",
                 "detail": "Crypto payments are not configured yet."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        # Below NOW's per-currency minimum → tell the buyer the exact floor up front (before
        # creating a Payment row) instead of the generic "couldn't start" on the doomed create.
        below_min = crypto_min_amount_block(investment.settlement_amount, pay_currency)
        if below_min is not None:
            return below_min

        # Charge the amount due for THIS payment = the token value + the buyer-borne
        # platform/management fee (`settlement_amount`), so the charge equals the displayed
        # total. For an installment this is the down-payment + the full fee (charged once).
        payment = get_or_create_payment(
            investment, amount=investment.settlement_amount, currency="usd",
            provider="nowpayments",
        )
        ipn_url = request.build_absolute_uri(reverse("payments:nowpayments-ipn"))
        try:
            created = nowpayments_service.create_payment(
                price_amount=investment.settlement_amount,
                price_currency="usd",
                pay_currency=pay_currency,
                order_id=str(payment.id),
                ipn_callback_url=ipn_url,
            )
        except nowpayments_service.NowPaymentsError as exc:
            log.warning("NOW Payments create failed for investment %s: %s", investment.id, exc)
            return Response(
                {"detail": "Could not start the crypto payment. Please try again."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        payment.nowpayments_payment_id = created["payment_id"]
        payment.pay_currency = created["pay_currency"]
        payment.pay_address = created["pay_address"]
        payment.pay_amount = created["pay_amount"]
        payment.save(update_fields=[
            "nowpayments_payment_id", "pay_currency", "pay_address", "pay_amount",
            "updated_at",
        ])
        investment.payment_status = PaymentStatus.PROCESSING
        investment.save(update_fields=["payment_status", "updated_at"])

        return Response({
            "payment_id": created["payment_id"],
            "pay_address": created["pay_address"],
            "pay_amount": str(created["pay_amount"]) if created["pay_amount"] is not None else None,
            "pay_currency": created["pay_currency"],
            "investment_id": str(investment.id),
        })


# --------------------------------------------------------------------------- #
# Deposit / top-up — an external pay-in that CREDITS the user's internal balance
# (NOT a buy: no Investment, no mint). Reuses the SAME gated Stripe/NOW path; on the
# confirmed webhook/IPN the completion core routes a deposit Payment to a balance
# credit. Settlement-gated, idempotent, inert (503) until provider keys land.
# --------------------------------------------------------------------------- #
from decimal import Decimal, InvalidOperation  # noqa: E402

from apps.wallets.models import Deposit  # noqa: E402

MAX_DEPOSIT = Decimal("1000000")  # sanity cap on a single top-up


def _parse_deposit_amount(raw):
    """Return a positive 2-dp Decimal deposit amount, or (None, error_response)."""
    try:
        amount = Decimal(str(raw)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return None, Response(
            {"detail": "A valid amount is required."}, status=status.HTTP_400_BAD_REQUEST
        )
    if amount <= 0 or amount > MAX_DEPOSIT:
        return None, Response(
            {"detail": "Amount must be greater than 0 and within limits."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return amount, None


def _resolve_deposit_target(request):
    """
    Where a confirmed top-up credits: ("wallet" | "lp", None) or (None, error Response).
    "lp" (fund the caller's Liquidity Provider operating balance) requires an APPROVED LP
    profile; anything unknown falls back to the ordinary wallet balance.
    """
    target = (request.data.get("target") or "wallet").strip().lower()
    if target not in ("wallet", "lp"):
        target = "wallet"
    if target == "lp":
        from apps.lp.models import LiquidityProvider, LPStatus

        is_lp = LiquidityProvider.objects.filter(
            user=request.user, status=LPStatus.APPROVED
        ).exists()
        if not is_lp:
            return None, Response(
                {"detail": "An approved Liquidity Provider profile is required to deposit "
                           "to the LP balance."},
                status=status.HTTP_400_BAD_REQUEST,
            )
    return target, None


class CreateDepositStripeIntentView(APIView):
    """
    Start a Stripe card payment to TOP UP the caller's balance. KYC-gated (matches the
    buy flow). On the confirmed webhook the balance is credited — never here. 503 when
    Stripe keys are deferred (honest, not a silent success).
    """

    permission_classes = [IsAuthenticated, KYCApprovedPermission]

    def post(self, request):
        amount, err = _parse_deposit_amount(request.data.get("amount"))
        if err:
            return err
        target, terr = _resolve_deposit_target(request)
        if terr:
            return terr
        if not stripe_service.is_configured():
            return Response(
                {"configured": False, "code": "stripe_unconfigured",
                 "detail": "Card payments are not configured yet."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        deposit = Deposit.objects.create(
            user=request.user, amount=amount, payment_method="card", target=target
        )
        payment = Payment.objects.create(
            deposit=deposit, provider="stripe", amount=amount, currency="usd"
        )
        try:
            intent = stripe_service.create_payment_intent(
                amount=amount, currency=payment.currency,
                metadata={"deposit_id": str(deposit.id), "payment_id": str(payment.id)},
                **charge_kwargs(request.user, (request.data or {}).get("saved_card_id")),
            )
        except stripe_service.StripeError:
            log.warning("Stripe deposit intent creation failed for user %s", request.user.id)
            return Response(
                {"detail": "Could not start the deposit. Please try again."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        payment.stripe_payment_intent_id = intent["id"]
        payment.save(update_fields=["stripe_payment_intent_id", "updated_at"])
        return Response(
            {
                "client_secret": intent["client_secret"],
                "publishable_key": stripe_service.publishable_key(),
                "payment_id": str(payment.id),
                "deposit_id": str(deposit.id),
            }
        )


class CreateNowInvoiceView(APIView):
    """
    Start a crypto payment for an investment via a NOW Payments HOSTED INVOICE. Returns a
    NOW-hosted `invoice_url` — the customer opens it, picks the coin, and pays on NOW's branded
    page (address/QR + countdown + live status), instead of our own bare-address screen.
    Settlement stays gated on the signature-verified IPN, matched back here by order_id.
    KYC-gated; 503 when NOW keys are deferred.
    """

    permission_classes = [IsAuthenticated, KYCApprovedPermission]

    def post(self, request):
        investment_id = request.data.get("investment_id")
        if not investment_id:
            return Response(
                {"detail": "investment_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            investment = Investment.objects.get(id=investment_id, user=request.user)
        except (Investment.DoesNotExist, ValueError, Exception):
            return Response(
                {"detail": "Investment not found."}, status=status.HTTP_404_NOT_FOUND
            )
        if investment.payment_method != "crypto":
            return Response(
                {"detail": "This investment is not a crypto payment."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if investment.payment_status not in (PaymentStatus.PENDING, PaymentStatus.PROCESSING):
            return Response(
                {"detail": "This investment is not awaiting payment."},
                status=status.HTTP_409_CONFLICT,
            )
        if not nowpayments_service.is_configured():
            return Response(
                {"configured": False, "code": "nowpayments_unconfigured",
                 "detail": "Crypto payments are not configured yet."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        # Below NOW's (flat, ~USD) minimum → the hosted page would offer no payable coin, so
        # stop up front with the exact floor (checked against a representative stablecoin).
        below_min = crypto_min_amount_block(investment.settlement_amount, "usdttrc20")
        if below_min is not None:
            return below_min

        payment = get_or_create_payment(
            investment, amount=investment.settlement_amount, currency="usd",
            provider="nowpayments",
        )
        ipn_url = request.build_absolute_uri(reverse("payments:nowpayments-ipn"))
        base = settings.FRONTEND_URL.rstrip("/")
        try:
            created = nowpayments_service.create_invoice(
                price_amount=investment.settlement_amount,
                price_currency="usd",
                order_id=str(payment.id),
                ipn_callback_url=ipn_url,
                success_url=f"{base}/portfolio",
                cancel_url=f"{base}/marketplace",
            )
        except nowpayments_service.NowPaymentsError as exc:
            log.warning("NOW invoice create failed for investment %s: %s", investment.id, exc)
            return Response(
                {"detail": "Could not start the crypto payment. Please try again."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        investment.payment_status = PaymentStatus.PROCESSING
        investment.save(update_fields=["payment_status", "updated_at"])
        return Response({
            "invoice_url": created["invoice_url"],
            "invoice_id": created["invoice_id"],
            "investment_id": str(investment.id),
        })


class CreateDepositNowPaymentsView(APIView):
    """
    Start a crypto payment (NOW Payments) to TOP UP the caller's balance. KYC-gated.
    Returns the REAL deposit address / amount the user pays; the balance is credited
    only on the confirmed IPN. 503 when NOW keys are deferred.
    """

    permission_classes = [IsAuthenticated, KYCApprovedPermission]

    def post(self, request):
        amount, err = _parse_deposit_amount(request.data.get("amount"))
        if err:
            return err
        pay_currency = (request.data.get("pay_currency") or "").strip().lower()
        if not pay_currency:
            return Response(
                {"detail": "pay_currency is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        target, terr = _resolve_deposit_target(request)
        if terr:
            return terr
        if not nowpayments_service.is_configured():
            return Response(
                {"configured": False, "code": "nowpayments_unconfigured",
                 "detail": "Crypto payments are not configured yet."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        # Below NOW's per-currency minimum → surface the exact floor before creating any rows.
        below_min = crypto_min_amount_block(amount, pay_currency)
        if below_min is not None:
            return below_min

        deposit = Deposit.objects.create(
            user=request.user, amount=amount, payment_method="crypto", target=target
        )
        payment = Payment.objects.create(
            deposit=deposit, provider="nowpayments", amount=amount, currency="usd"
        )
        ipn_url = request.build_absolute_uri(reverse("payments:nowpayments-ipn"))
        try:
            created = nowpayments_service.create_payment(
                price_amount=amount, price_currency="usd", pay_currency=pay_currency,
                order_id=str(payment.id), ipn_callback_url=ipn_url,
            )
        except nowpayments_service.NowPaymentsError as exc:
            log.warning("NOW deposit create failed for user %s: %s", request.user.id, exc)
            return Response(
                {"detail": "Could not start the crypto deposit. Please try again."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        payment.nowpayments_payment_id = created["payment_id"]
        payment.pay_currency = created["pay_currency"]
        payment.pay_address = created["pay_address"]
        payment.pay_amount = created["pay_amount"]
        payment.save(update_fields=[
            "nowpayments_payment_id", "pay_currency", "pay_address", "pay_amount",
            "updated_at",
        ])
        return Response({
            "payment_id": created["payment_id"],
            "pay_address": created["pay_address"],
            "pay_amount": str(created["pay_amount"]) if created["pay_amount"] is not None else None,
            "pay_currency": created["pay_currency"],
            "deposit_id": str(deposit.id),
        })


class CreateDepositNowInvoiceView(APIView):
    """
    TOP-UP the caller's balance via a NOW Payments HOSTED INVOICE — returns a NOW-hosted
    `invoice_url` the caller completes on NOW's branded page (pick coin + pay). The balance is
    credited only on the confirmed IPN, matched back by order_id. KYC-gated; 503 when deferred.
    """

    permission_classes = [IsAuthenticated, KYCApprovedPermission]

    def post(self, request):
        amount, err = _parse_deposit_amount(request.data.get("amount"))
        if err:
            return err
        target, terr = _resolve_deposit_target(request)
        if terr:
            return terr
        if not nowpayments_service.is_configured():
            return Response(
                {"configured": False, "code": "nowpayments_unconfigured",
                 "detail": "Crypto payments are not configured yet."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        below_min = crypto_min_amount_block(amount, "usdttrc20")
        if below_min is not None:
            return below_min

        deposit = Deposit.objects.create(
            user=request.user, amount=amount, payment_method="crypto", target=target
        )
        payment = Payment.objects.create(
            deposit=deposit, provider="nowpayments", amount=amount, currency="usd"
        )
        ipn_url = request.build_absolute_uri(reverse("payments:nowpayments-ipn"))
        base = settings.FRONTEND_URL.rstrip("/")
        try:
            created = nowpayments_service.create_invoice(
                price_amount=amount, price_currency="usd", order_id=str(payment.id),
                ipn_callback_url=ipn_url,
                success_url=f"{base}/portfolio", cancel_url=f"{base}/portfolio",
            )
        except nowpayments_service.NowPaymentsError as exc:
            log.warning("NOW deposit invoice failed for user %s: %s", request.user.id, exc)
            return Response(
                {"detail": "Could not start the crypto deposit. Please try again."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response({
            "invoice_url": created["invoice_url"],
            "invoice_id": created["invoice_id"],
            "deposit_id": str(deposit.id),
        })


# --------------------------------------------------------------------------- #
# Manual BANK-transfer deposit. No automated pay-in rail exists for bank transfers (unlike
# Stripe/NOW), so this is admin-reviewed like the Nova certificate: the user wires funds to the
# platform account, quotes the returned reference, and uploads a proof; an admin verifies it and
# approves → the balance is credited via the SAME gated, idempotent `_credit_deposit` core.
# --------------------------------------------------------------------------- #
_PROOF_MAX_BYTES = 10 * 1024 * 1024  # 10 MB
_PROOF_ALLOWED_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}


def _bank_details():
    """The platform's receiving-account details (server env; blank until Yahia sets them)."""
    return {
        "bank_name": getattr(settings, "BANK_DEPOSIT_BANK_NAME", "") or "",
        "account_name": getattr(settings, "BANK_DEPOSIT_ACCOUNT_NAME", "") or "",
        "account_number": getattr(settings, "BANK_DEPOSIT_ACCOUNT_NUMBER", "") or "",
        "iban": getattr(settings, "BANK_DEPOSIT_IBAN", "") or "",
        "swift": getattr(settings, "BANK_DEPOSIT_SWIFT", "") or "",
        "address": getattr(settings, "BANK_DEPOSIT_ADDRESS", "") or "",
        "routing_number": getattr(settings, "BANK_DEPOSIT_ROUTING_NUMBER", "") or "",
        "intermediary_swift": getattr(settings, "BANK_DEPOSIT_INTERMEDIARY_SWIFT", "") or "",
        "beneficiary_address": getattr(settings, "BANK_DEPOSIT_BENEFICIARY_ADDRESS", "") or "",
        "note": getattr(settings, "BANK_DEPOSIT_NOTE", "") or "",
    }


def _bank_configured(d=None):
    d = d or _bank_details()
    return bool(d["iban"] or d["account_number"])


class BankDepositDetailsView(APIView):
    """Return the platform's bank-transfer details the user wires funds to. `configured` is
    false (and details omitted) until the platform account is set in the server env."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        d = _bank_details()
        if not _bank_configured(d):
            return Response({"configured": False})
        return Response({"configured": True, **d})


def _validate_proof(upload):
    """Return an error string if the proof is missing / oversize / a disallowed type, else None."""
    if upload is None:
        return "A payment-proof file is required."
    if upload.size and upload.size > _PROOF_MAX_BYTES:
        return f"File too large (max {_PROOF_MAX_BYTES // (1024 * 1024)} MB)."
    ext = os.path.splitext(upload.name or "")[1].lower()
    if ext not in _PROOF_ALLOWED_EXT:
        return f"Disallowed file type '{ext or 'unknown'}'. Upload a PDF or an image."
    return None


class CreateBankDepositView(APIView):
    """
    Create a PENDING manual bank-transfer deposit with the uploaded proof (KYC-gated). Credits
    NOTHING now — an admin reviews the proof and approves later (→ `approve_bank_deposit` →
    `_credit_deposit`). Returns the reference the user must quote in their transfer.

      POST /api/payments/deposit/bank/   multipart: amount, [target], file
    """

    permission_classes = [IsAuthenticated, KYCApprovedPermission]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        amount, err = _parse_deposit_amount(request.data.get("amount"))
        if err:
            return err
        target, terr = _resolve_deposit_target(request)
        if terr:
            return terr
        if not _bank_configured():
            return Response(
                {"configured": False, "code": "bank_unconfigured",
                 "detail": "Bank transfers are not configured yet."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        upload = request.FILES.get("file")
        verror = _validate_proof(upload)
        if verror:
            return Response({"detail": verror}, status=status.HTTP_400_BAD_REQUEST)

        deposit = Deposit.objects.create(
            user=request.user, amount=amount, payment_method="bank", target=target,
            proof_file=upload,
        )
        # Human reference the user quotes in the transfer so the admin can match it.
        deposit.reference = f"DEP-{str(deposit.id).split('-')[0].upper()}"
        deposit.save(update_fields=["reference", "updated_at"])
        from apps.notifications.services import NotificationType, notify

        notify(
            request.user, NotificationType.DEPOSIT_RECEIVED,
            params={"amount": str(deposit.amount), "reference": deposit.reference},
            action_url="/wallet",
        )
        from apps.notifications.admin_alerts import notify_admins

        notify_admins(
            "bank_deposit", obj=deposit,
            summary=(
                f"{request.user.email} uploaded a bank transfer proof for ${deposit.amount} "
                f"(reference {deposit.reference}). Match it with the bank statement, then approve."
            ),
        )
        return Response(
            {"deposit_id": str(deposit.id), "reference": deposit.reference, "status": deposit.status},
            status=status.HTTP_201_CREATED,
        )


class NowPaymentsIpnView(APIView):
    """
    NOW Payments IPN receiver — the AUTOMATION HINGE. PUBLIC + signature-verified.
    Acts ONLY on a verified signature; invalid/absent → 400, no state change.
    Terminal SUCCESS (finished/confirmed) → complete + mint (idempotent across the
    waiting→confirming→confirmed→finished sequence); failed/expired/refunded → mark
    failed, no mint. In-flight statuses are acknowledged with no action.
    """

    permission_classes = [AllowAny]
    authentication_classes = []  # truly public; never evaluate a JWT here

    def post(self, request):
        raw = request.body or b""
        signature = request.headers.get(nowpayments_service.IPN_SIGNATURE_HEADER, "")

        if not nowpayments_service.ipn_configured():
            return Response(
                {"detail": "NOW Payments IPN is not configured."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        from apps.control import gateway

        payload = nowpayments_service.verify_ipn(raw, signature)
        if payload is None:
            log.warning("Rejected NOW Payments IPN with bad/absent signature.")
            gateway.record_unverified("nowpayments", raw)
            return Response(
                {"detail": "Invalid signature."}, status=status.HTTP_400_BAD_REQUEST
            )

        info = nowpayments_service.parse_ipn(payload)
        # Control Center DF-06: every verified notification is stored before it is acted on.
        logged = gateway.record_now(payload, info)
        pid = info["payment_id"]
        state = info["payment_status"]
        if not pid:
            gateway.mark(logged, handled=False, error="no payment id")
            return Response({"ok": True, "handled": False})

        order_id = info.get("order_id", "")
        try:
            # Settles on the amount that actually ARRIVED (apps/payments/crypto_amounts.py).
            # order_id lets the hosted-invoice flow match back to its Payment (the bare
            # payment id isn't known until the customer picks a coin on NOW's page).
            from .crypto_amounts import handle_now_ipn

            handle_now_ipn(pid, order_id, state, payload)
        except Exception as exc:  # noqa: BLE001 - ack so NOW stops retrying; logged (→ alert)
            log.exception("Error processing NOW payment %s", pid)
            gateway.mark(logged, handled=False, error=f"{type(exc).__name__}: {exc}")
            return Response({"ok": True, "handled": False})
        gateway.mark(logged, handled=True)
        return Response({"ok": True})


# --------------------------------------------------------------------------- #
# Nova certificate (sukuk) — the manual, admin-approved payment rail. The buyer creates a
# PENDING sukuk investment (POST /api/investments/ with payment_method="sukuk"), then
# uploads the certificate here. Settlement is gated on ADMIN approval (Django admin →
# sukuk_service.approve_certificate → settle_investment) — NEVER on this upload, NEVER a mint.
# The PDF is PRIVATE: served only via the self-scoped / staff-gated download below (never
# public /media/), mirroring the KYC/KYB document vaults.
# --------------------------------------------------------------------------- #
_SUKUK_MAX_BYTES = 10 * 1024 * 1024  # 10 MB
_SUKUK_ALLOWED_EXT = {".pdf"}
_SUKUK_ALLOWED_CT = {"application/pdf"}


def _validate_certificate(upload):
    """Return an error string if the upload is missing / oversize / not a PDF, else None."""
    if upload is None:
        return "A certificate PDF is required."
    if upload.size and upload.size > _SUKUK_MAX_BYTES:
        return f"File too large (max {_SUKUK_MAX_BYTES // (1024 * 1024)} MB)."
    ext = os.path.splitext(upload.name or "")[1].lower()
    if ext not in _SUKUK_ALLOWED_EXT:
        return f"Disallowed file type '{ext or 'unknown'}'. Only PDF is accepted."
    content_type = getattr(upload, "content_type", None)
    if content_type and content_type not in _SUKUK_ALLOWED_CT:
        return f"Disallowed content type '{content_type}'. Only PDF is accepted."
    return None


class SukukCertificateUploadView(APIView):
    """
    Attach the Nova/Sukuk certificate to the caller's OWN pending sukuk investment
    (multipart). Self-scoped + KYC-gated (mirrors the buy flow). Creates the certificate
    `pending` — it does NOT settle or mint; an admin reviews + approves later.

      POST /api/payments/sukuk/<investment_id>/certificate/
      multipart: file=<PDF>, [sukuk_id, issuer, claimed_value, validity_date]
    """

    permission_classes = [IsAuthenticated, KYCApprovedPermission]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, investment_id):
        investment = get_object_or_404(Investment, pk=investment_id, user=request.user)
        if investment.payment_method != "sukuk":
            return Response(
                {"detail": "This investment is not a Nova certificate purchase."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if investment.payment_status != PaymentStatus.PENDING:
            return Response(
                {"detail": "This investment is not awaiting a certificate."},
                status=status.HTTP_409_CONFLICT,
            )
        if SukukCertificate.objects.filter(investment=investment).exists():
            return Response(
                {"detail": "A certificate has already been submitted for this investment."},
                status=status.HTTP_409_CONFLICT,
            )
        # The units are held for 30 minutes after the purchase starts; a certificate sent
        # later is accepted only while they are still available.
        from apps.investments.services import available_tokens

        if investment.token_amount > available_tokens(investment.property, exclude=investment):
            return Response(
                {"code": "sold_out",
                 "detail": "These units are no longer available. Please start a new purchase."},
                status=status.HTTP_409_CONFLICT,
            )

        upload = request.FILES.get("file")
        error = _validate_certificate(upload)
        if error:
            return Response({"detail": error}, status=status.HTTP_400_BAD_REQUEST)

        # Optional reviewer metadata (buyer-supplied claims only; NOT the settled amount).
        raw_value = request.data.get("claimed_value")
        try:
            claimed = Decimal(str(raw_value)).quantize(Decimal("0.01")) if raw_value else None
        except (InvalidOperation, TypeError, ValueError):
            claimed = None
        validity = request.data.get("validity_date") or None

        cert = SukukCertificate.objects.create(
            investment=investment,
            file=upload,
            file_size=getattr(upload, "size", None),
            file_type=getattr(upload, "content_type", "") or "",
            sukuk_id=(request.data.get("sukuk_id") or "")[:100],
            issuer=(request.data.get("issuer") or "")[:200],
            claimed_value=claimed,
            validity_date=validity if validity else None,
        )
        from apps.notifications.admin_alerts import notify_admins

        notify_admins(
            "sukuk_certificate", obj=cert,
            summary=(
                f"{request.user.email} uploaded a Nova certificate to pay for "
                f"{investment.token_amount} unit(s) of {investment.property_name} "
                f"(${investment.amount_invested})."
            ),
        )
        return Response(
            {"id": str(cert.id), "investment_id": str(investment.id), "status": cert.status},
            status=status.HTTP_201_CREATED,
        )


class SukukCertificateDownloadView(APIView):
    """
    Stream a Nova certificate PDF. PRIVATE — only the owning buyer OR a staff reviewer may
    fetch it (anyone else gets 404); certificates never live at a public /media/ URL.

      GET /api/payments/sukuk/<cert_id>/file/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, cert_id):
        cert = get_object_or_404(
            SukukCertificate.objects.select_related("investment"), pk=cert_id
        )
        if not (request.user.is_staff or cert.investment.user_id == request.user.id):
            return Response(status=status.HTTP_404_NOT_FOUND)  # don't reveal existence
        if not cert.file:
            return Response({"detail": "No file."}, status=status.HTTP_404_NOT_FOUND)
        return FileResponse(
            cert.file.open("rb"), as_attachment=True,
            filename=f"sukuk_certificate_{cert.investment_id}.pdf",
        )
