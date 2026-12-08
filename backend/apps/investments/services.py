"""
Investment + minting services — Phase 3 Wave 2 (SPEC §4.1).

create_investment() ports process-investment; mint_investment() ports mint-tokens.
Token economics follow the LOCKED policy (price per-property, ownership from the real
token_supply). Payment is SIMULATED (flagged); minting is REAL on-chain — we NEVER
record a tx that didn't happen on a chain.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from apps.certificates.services import sync_certificate
from apps.chain import service as chain_service
from apps.chain.exceptions import ChainError
from apps.notifications.services import NotificationType, notify
from apps.properties.models import Property
from apps.wallets.models import OwnershipToken, UserWallet, WalletTransaction

from .models import PLAN_SPLIT_METHOD, RESALE_PAYMENT_METHODS, Investment, PaymentStatus

log = logging.getLogger(__name__)

# Sanity bound from SPEC §4.1 step 1 (amount $1–$10M). Min is enforced as >= 1 token.
MAX_AMOUNT_USD = Decimal("10000000")

# One-active-per-property: the DB has a partial unique index allowing AT MOST ONE in-flight
# (pending/processing) Investment per (user, property). A genuinely-abandoned webhook-gated
# (card/crypto/Pronova) attempt that never confirmed is expired to FAILED on the next create for the
# same (user, property) — after this many minutes — so a retry isn't blocked. A real payment
# confirms well within it. Sukuk (admin-reviewed) + balance (auto-settle) are NEVER expired.
# Override via settings.INVESTMENT_STALE_INFLIGHT_MINUTES.
DEFAULT_STALE_INFLIGHT_MINUTES = 30

# Methods whose completion + mint are driven by a real PSP webhook (NOT simulated at
# creation). Phase 5 Wave 1: card (Stripe). Wave 2: crypto (NOW Payments IPN). ALSO the
# gate for INSTALLMENTS (a plan's down-payment must settle via a real PSP — card/crypto only).
WEBHOOK_PAID_METHODS = {"card", "crypto"}

# Pronova (temporary rail): a branded, discounted method that settles over the SAME Stripe
# charge as card, but stays a DISTINCT payment_method end-to-end (its own discount_amount,
# separately reported, swappable for on-chain PRN later). Deferred + stale-inflight-swept like
# card/crypto — but NOT an installment method (a Pronova buy is always full-amount).
PRONOVA_METHOD = "pronova"

# PSP-settled, webhook-gated, abandonable methods → DEFERRED at creation (no simulated
# auto-complete/mint) and swept by the stale-inflight expiry: card + crypto + Pronova. Kept
# SEPARATE from WEBHOOK_PAID_METHODS so widening the PSP set never widens the installment gate.
PSP_INFLIGHT_METHODS = {"card", "crypto", PRONOVA_METHOD}

# Reinvestment funding: spend the investor's accrued internal balance (distribution /
# sale yield in UserBalance) instead of a PSP charge. NOT webhook-gated — settlement IS
# the successful in-ledger debit, so it takes the same auto-complete + auto-mint path as
# a settled buy. Same price/fees/owner/broker as a normal buy — NO bonus/discount
# (deferred product decision; DECISIONS.md "Reinvestments").
BALANCE_METHOD = "balance"
REINVESTMENT_SOURCE = "reinvestment"

# Nova certificate (Sukuk) funding: the buyer uploads a certificate; settlement is gated
# on ADMIN approval (apps.payments.sukuk_service), NOT a PSP webhook and NOT the simulated
# auto-complete. So a sukuk buy is DEFERRED at creation (stays PENDING, no mint) exactly
# like a card/crypto buy, then settled by approve_certificate → settle_investment.
SUKUK_METHOD = "sukuk"

# Methods that can fund an installment plan's DOWN-PAYMENT. Widened from the old card/crypto-
# only gate: every charge-capable method works because the down-payment settles through the
# SAME installment-aware mint (mint_investment: FULL-MINT-THEN-LOCK + plan activation). card /
# crypto / Pronova — plus Apple/Google Pay, which reach the server as payment_method "card" —
# settle on the confirmed PSP webhook; balance settles INLINE (debited synchronously, there is
# no webhook); sukuk settles on ADMIN approval of the uploaded certificate.
INSTALLMENT_METHODS = {"card", "crypto", BALANCE_METHOD, PRONOVA_METHOD, SUKUK_METHOD}


class DuplicateInvestmentError(APIException):
    status_code = 409
    default_detail = "An investment for this property is already in progress."
    default_code = "duplicate_investment"


class OverPurchaseError(APIException):
    status_code = 422
    default_detail = "Requested tokens exceed the property's available supply."
    default_code = "over_purchase"


# Off-plan §3.4.1: a purchase price holds for this long; a payment confirmed later while the
# price (or availability) changed is refunded to the wallet instead of executed.
DEFAULT_RESERVATION_MINUTES = 30


class PriceChangedError(APIException):
    """The unit price changed while the buyer's page was open (off-plan §3.4.1)."""

    status_code = 409
    default_code = "PRICE_CHANGED"

    def __init__(self, current_price):
        super().__init__(
            detail={
                "code": "PRICE_CHANGED",
                "detail": "The unit price has changed. Please review the new amount and confirm again.",
                "current_price": str(current_price),
            }
        )


class PurchaseModeError(APIException):
    """The property's off-plan payment mode doesn't allow this way of buying (off-plan §4)."""

    status_code = 409

    def __init__(self, code: str):
        message = {
            "INSTALLMENTS_ONLY": "This property is sold through installment plans only.",
            "FULL_PAYMENT_ONLY": "This property is sold by full payment only.",
        }[code]
        super().__init__(detail={"code": code, "detail": message})


# --------------------------------------------------------------------------- #
# Fees — buyer-borne (Option A). The platform + management fee is charged to the BUYER
# on top of the token value, from the property's ADMIN-SET rates (Property.fee_platform
# + fee_management, apps/properties/models.py:186-188, editable in the Django admin).
# The owner receives the full token value (NO fee carve); the fee is the platform's.
# --------------------------------------------------------------------------- #
def fee_amount_for(prop: Property, base_amount) -> Decimal:
    """
    The buyer-borne platform + management fee for a token-value `base_amount`.

    Each fee is quantised to cents INDEPENDENTLY (platform, then management) and summed —
    mirroring the checkout display (src/pages/Checkout.tsx) EXACTLY, so the amount charged
    equals the amount shown. Reads the per-property admin rates (never hardcoded).
    """
    # Coerce via str() — the model's numeric defaults are Python floats on an unsaved
    # instance, and Decimal * float raises; Decimal(str(x)) is exact for both float + Decimal.
    base = Decimal(str(base_amount))
    platform_rate = Decimal(str(prop.fee_platform or "0"))
    management_rate = Decimal(str(prop.fee_management or "0"))
    platform = (base * platform_rate / Decimal("100")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    management = (base * management_rate / Decimal("100")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return platform + management


def pronova_discount_for(prop: Property, base_amount) -> Decimal:
    """
    The PLATFORM-ABSORBED Pronova discount for a settlement `base_amount` (the subtotal =
    token value + buyer-borne fee).

    Admin-set % per property (Property.fee_pronova_discount), quantised to cents
    (ROUND_HALF_UP) mirroring the checkout display EXACTLY, so the amount charged equals the
    amount shown. Reduces `settlement_amount` ONLY — the owner still receives the full token
    value. UNCAPPED: the discount may exceed the fee, so the platform's net (fee − discount)
    can go negative (an intended marketing subsidy; surfaced in the admin, not silent).
    """
    # str()-coerce: the model's numeric default is a float on an unsaved instance, and
    # Decimal * float raises; Decimal(str(x)) is exact for both float + Decimal.
    base = Decimal(str(base_amount))
    rate = Decimal(str(prop.fee_pronova_discount or "0"))
    return (base * rate / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def family_reinvest_eligible(user) -> bool:
    """A family-account owner (at least one active member) may reinvest at the family rate."""
    from apps.family.models import FamilyAccount

    return FamilyAccount.objects.filter(investor=user, status="active").exists()


def available_returns(user) -> Decimal:
    """
    The investor's returns not yet reinvested: every distribution credited to their wallet,
    less the part of earlier reinvestments already funded from returns. Deposits, sale
    proceeds and refunds are not returns.
    """
    from django.db.models import Sum

    from apps.distributions.services import DISTRIBUTION_SOURCE
    from apps.wallets.models import BalanceTransaction

    earned = BalanceTransaction.objects.filter(
        balance__user=user, entry_type=BalanceTransaction.EntryType.CREDIT, source=DISTRIBUTION_SOURCE,
    ).aggregate(s=Sum("amount"))["s"] or Decimal("0")
    used = Investment.objects.filter(user=user).exclude(
        payment_status=PaymentStatus.FAILED
    ).aggregate(s=Sum("reinvested_amount"))["s"] or Decimal("0")
    return max(Decimal("0"), Decimal(earned) - Decimal(used))


def reinvest_discount_for(user, value, *, family: bool) -> tuple[Decimal, Decimal]:
    """
    (rate %, discount) for a REINVESTMENT — a full purchase paid from the wallet through the
    explicit "Reinvest returns" path: REINVEST_DISCOUNT_PERCENT on the unit value, or
    FAMILY_REINVEST_DISCOUNT_PERCENT for a family-account owner who asks for it.
    Platform-absorbed like the Pronova discount (the owner still gets the full value).
    `value` is the part funded from returns (see available_returns).
    """
    if family:
        if not family_reinvest_eligible(user):
            raise ValidationError(
                {"reinvest_mode": "The family rate needs a family account with an active member."}
            )
        rate = Decimal(str(settings.FAMILY_REINVEST_DISCOUNT_PERCENT))
    else:
        rate = Decimal(str(settings.REINVEST_DISCOUNT_PERCENT))
    discount = (Decimal(str(value)) * rate / Decimal("100")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return rate, discount


# --------------------------------------------------------------------------- #
# Availability
# --------------------------------------------------------------------------- #
def sold_tokens(prop: Property) -> int:
    """
    Tokens already sold for a property = sum over its COMPLETED primary investments.
    Resale cost-basis rows are excluded — they move already-sold tokens between holders.
    """
    agg = (
        Investment.objects.filter(property=prop, payment_status=PaymentStatus.COMPLETED)
        .exclude(payment_method__in=RESALE_PAYMENT_METHODS)
        .aggregate(total=Sum("token_amount"))
    )
    return int(agg["total"] or 0)


def held_tokens(prop: Property, *, exclude=None) -> int:
    """
    Units held for buyers whose payment is still on its way, so nobody else can buy them
    meanwhile: a card / crypto / Pronova payment for its reservation window, a Nova Sukuk
    purchase for the same window while the certificate is uploaded and then for as long as
    the certificate is under review. `exclude` leaves one investment out (its own check).
    """
    from django.db.models import Q

    now = timezone.now()
    window = timedelta(minutes=DEFAULT_RESERVATION_MINUTES)
    qs = (
        Investment.objects.filter(
            property=prop, payment_status__in=[PaymentStatus.PENDING, PaymentStatus.PROCESSING],
        )
        .exclude(payment_method__in=RESALE_PAYMENT_METHODS)
        .filter(
            Q(reserved_until__gt=now)
            | Q(payment_method=SUKUK_METHOD, sukuk_certificate__status="pending")
            | Q(payment_method=SUKUK_METHOD, sukuk_certificate__isnull=True, created_at__gt=now - window)
        )
    )
    if exclude is not None:
        qs = qs.exclude(pk=getattr(exclude, "pk", exclude))
    return int(qs.aggregate(total=Sum("token_amount"))["total"] or 0)


def available_tokens(prop: Property, *, exclude=None) -> int:
    """Units anyone can still buy: supply − sold − held for payments on their way."""
    return max(
        0, int(prop.token_supply or 0) - sold_tokens(prop) - held_tokens(prop, exclude=exclude)
    )


# --------------------------------------------------------------------------- #
# Part A — process-investment
# --------------------------------------------------------------------------- #
def create_investment(
    *,
    user,
    prop: Property,
    token_amount: int,
    payment_method: str,
    is_installment: bool = False,
    down_payment_percent=None,
    n_installments=None,
    frequency="monthly",
    expected_unit_price=None,
    term_months=None,
    reinvest_mode: str = "standard",
    reinvest: bool = False,
) -> dict:
    """
    Create an investment per the LOCKED token-economics policy, simulate payment,
    create the provisional certificate, and auto-mint if the user has a wallet.

    INSTALLMENTS (Wave B): when `is_installment`, the FULL position is still recorded
    (token_amount + ownership from the full price), but the investment carries the
    installment plan + the DOWN-PAYMENT (`down_payment_amount`) — and `charge_amount`
    (the gated charge + the owner/broker credit basis) becomes the down-payment, not the
    full price. Installments are ALWAYS settlement-gated (card/crypto only); the full
    mint-then-LOCK + plan activation happen on the confirmed webhook (mint_investment).

    Returns {investment, tokens_minted, certificate_generated, payment_required}.
    Raises ValidationError / DuplicateInvestmentError / OverPurchaseError.
    """
    token_amount = int(token_amount)

    with transaction.atomic():
        # Serialize all investments for THIS property so the available-supply check
        # and creation can't race (prevents overselling the fixed supply).
        locked_prop = Property.objects.select_for_update().get(pk=prop.pk)

        supply = int(locked_prop.token_supply or 0)
        if supply <= 0:
            raise ValidationError(
                {"property": "This property has no token supply configured."}
            )

        # Policy 5: min 1 token, max = available tokens.
        if token_amount < 1:
            raise ValidationError({"token_amount": "Minimum investment is 1 token."})

        # Units already sold AND units held for other buyers' payments on their way.
        available = available_tokens(locked_prop)
        if token_amount > available:
            raise OverPurchaseError(
                detail=f"Only {available} token(s) remain for this property."
            )

        price = locked_prop.token_price  # Policy 1 & 6: per-property, admin-set
        # Off-plan §3.4.1: the buyer confirms the price they SAW. If it changed while their
        # page was open, refuse — the UI refreshes and asks them to confirm the new amount.
        if expected_unit_price is not None and Decimal(str(expected_unit_price)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        ) != Decimal(price):
            raise PriceChangedError(price)
        # Off-plan §4: the property's payment mode decides installments vs full payment.
        if is_installment and not locked_prop.allows_installments():
            raise PurchaseModeError("FULL_PAYMENT_ONLY")
        if not is_installment and not locked_prop.allows_full_payment():
            raise PurchaseModeError("INSTALLMENTS_ONLY")
        amount = (Decimal(token_amount) * price).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if amount > MAX_AMOUNT_USD:
            raise ValidationError(
                {"token_amount": f"Investment exceeds the ${MAX_AMOUNT_USD:,.0f} maximum."}
            )

        # Policy 3: ownership from the REAL token_supply (never /1000).
        ownership = (Decimal(token_amount) / Decimal(supply) * Decimal("100")).quantize(
            Decimal("0.000001"), rounding=ROUND_HALF_UP
        )

        # Buyer-borne fee (Option A): platform + management fee on the token value, from
        # the property's admin rates. Charged to the buyer ON TOP (settlement_amount);
        # the owner still receives the full token value. An installment plan replaces it
        # below with the installment fee on the down payment (off-plan §4).
        fee_amount = fee_amount_for(locked_prop, amount)

        # Installments (Wave B): build the plan + resolve the DOWN-PAYMENT. The full
        # `amount` above stays the position value (token_amount × price); the gated
        # charge is the down-payment. Any charge-capable method may fund it (INSTALLMENT_METHODS)
        # — the down-payment settles through the SAME installment-aware mint (FULL-MINT-THEN-LOCK
        # + plan activation), whether via a PSP webhook (card/crypto/Pronova, and Apple/Google as
        # "card"), an inline balance debit, or an admin-approved sukuk certificate. Computed
        # BEFORE the Pronova discount so the discount can use the down-payment as its basis.
        installment_plan = None
        down_payment_amount = None
        if is_installment:
            if payment_method not in INSTALLMENT_METHODS:
                raise ValidationError(
                    {"payment_method": "This payment method can't fund an installment plan."}
                )
            from apps.installments.services import build_installment_plan
            from apps.installments.terms import fee_for, resolve_term

            # Off-plan §4: only a term the property offers (default 6/12/18/24 months with
            # 30/25/20/15% down) — a down payment now + (term - 1) monthly installments, at the
            # unit price LOCKED here. The installment fee replaces the platform fee for a plan.
            months, term_pct = resolve_term(
                locked_prop, down_payment_percent=down_payment_percent,
                n_installments=n_installments, frequency=frequency, term_months=term_months,
            )
            fee_rate = Decimal(locked_prop.fee_installment)
            installment_plan = build_installment_plan(
                user, locked_prop,
                total_amount=amount,  # the FULL position value is the plan total
                down_payment_percent=term_pct,
                n_installments=months - 1,
                frequency="monthly",
                fee_rate=fee_rate,
                term_months=months,
                unit_price=price,
                units_total=token_amount,
            )
            down_payment_amount = installment_plan.down_payment_amount
            fee_amount = fee_for(down_payment_amount, fee_rate)  # charged with the down payment

        # Pronova (temporary rail): a PLATFORM-ABSORBED discount off the settlement subtotal
        # (the buyer pays less via Stripe; the owner still receives the FULL token value). The
        # basis is what's actually charged NOW + the buyer-borne fee — the full price for a
        # normal Pronova buy, the DOWN-PAYMENT for a Pronova installment. Non-Pronova → 0.
        discount_amount = Decimal("0")
        if payment_method == PRONOVA_METHOD:
            charged_basis = (
                down_payment_amount if is_installment and down_payment_amount is not None else amount
            )
            discount_amount = pronova_discount_for(locked_prop, charged_basis + fee_amount)
        # Reinvestment (client rules): paying from the wallet is just a payment method — full
        # price and fees. The discount applies only when the investor explicitly chose
        # "Reinvest returns", and only on the part of the unit value their returns cover.
        reinvested_amount = Decimal("0")
        if reinvest and payment_method == BALANCE_METHOD and not is_installment:
            reinvested_amount = min(amount, available_returns(user))
            if reinvested_amount > 0:
                _rate, discount_amount = reinvest_discount_for(
                    user, reinvested_amount, family=(reinvest_mode == "family"),
                )

        # One-active-per-property. First EXPIRE a genuinely-abandoned webhook-gated
        # (card/crypto/Pronova) attempt that never confirmed, so a retry can proceed; sukuk
        # (admin-reviewed) + balance (auto-settle) are excluded — their PENDING is a real
        # state we must not clobber. Runs under the per-property lock above → no race.
        stale_minutes = getattr(
            settings, "INVESTMENT_STALE_INFLIGHT_MINUTES", DEFAULT_STALE_INFLIGHT_MINUTES
        )
        stale_cutoff = timezone.now() - timezone.timedelta(minutes=stale_minutes)
        expired = Investment.objects.filter(
            user=user, property=locked_prop,
            payment_method__in=PSP_INFLIGHT_METHODS,
            payment_status__in=[PaymentStatus.PENDING, PaymentStatus.PROCESSING],
            created_at__lt=stale_cutoff,
        ).update(payment_status=PaymentStatus.FAILED, updated_at=timezone.now())
        if expired:
            log.info(
                "Expired %d stale in-flight investment(s) for user %s / property %s",
                expired, user.pk, locked_prop.slug,
            )

        # Anything STILL in-flight for this (user, property) is a real, current attempt →
        # reject cleanly with 409 rather than letting the INSERT violate the partial unique
        # index (which surfaced as a 500). Under the property lock this check can't race.
        if Investment.objects.filter(
            user=user, property=locked_prop,
            payment_status__in=[PaymentStatus.PENDING, PaymentStatus.PROCESSING],
        ).exists():
            raise DuplicateInvestmentError()

        symbol = chain_service.token_symbol_for_slug(locked_prop.slug)

        investment = Investment.objects.create(
            user=user,
            property=locked_prop,
            property_name=locked_prop.name,
            amount_invested=amount,
            token_amount=token_amount,
            token_symbol=symbol,
            price_per_token=price,
            ownership_percentage=ownership,
            payment_method=payment_method,
            payment_status=PaymentStatus.PENDING,
            is_installment=is_installment,
            down_payment_amount=down_payment_amount,
            fee_amount=fee_amount,
            discount_amount=discount_amount,
            reinvested_amount=reinvested_amount,
            installment_plan=installment_plan,
            # Webhook-settled (PSP) buys hold the price for the reservation window only.
            reserved_until=(
                timezone.now() + timezone.timedelta(minutes=getattr(
                    settings, "INVESTMENT_RESERVATION_MINUTES", DEFAULT_RESERVATION_MINUTES
                ))
                if payment_method in PSP_INFLIGHT_METHODS
                else None
            ),
        )

        # Reinvestment (internal-balance funding): debit the investor's UserBalance for the
        # full price INSIDE this atomic block, so an insufficient balance rolls the whole
        # creation back (nothing moves). The successful debit IS the settlement — no PSP, no
        # webhook — so the buy then takes the same auto-complete + auto-mint path below.
        # Same price/fees/owner/broker as a normal buy (it IS a normal buy, balance-funded).
        if payment_method == BALANCE_METHOD:
            from apps.wallets.services import InsufficientBalance, debit_user_balance

            # Debit the full settlement (token value + buyer-borne fee) so a reinvestment
            # is charged the SAME displayed total as a card/crypto buy. Inside this atomic
            # block: an insufficient balance rolls the whole creation back (nothing moves).
            try:
                debit_user_balance(
                    user, investment.settlement_amount, source=REINVESTMENT_SOURCE,
                    reference=str(investment.id),
                    memo=(
                        f"{'Reinvestment' if reinvested_amount > 0 else 'Purchase'}: "
                        f"{token_amount} {symbol} of {locked_prop.slug}"
                    ),
                )
            except InsufficientBalance:
                raise ValidationError(
                    {"payment_method": "Insufficient wallet balance for this purchase."}
                )

        # Phase 5 Wave 1: REAL payment for the card method — AND the Pronova rail, which
        # settles over the SAME Stripe charge (see PRONOVA_METHOD) while staying a distinct
        # method. The investment stays PENDING here — a real Stripe charge + SIGNATURE-VERIFIED
        # webhook drives completion + mint (apps/payments). We never mint on a frontend success
        # and never pretend money moved.
        #
        # Other methods keep their interim SIMULATED behaviour this wave (no real PSP
        # yet): marked completed to drive the flow. ⚠️ Still simulated — Apple/Google Pay
        # remain their manual flows (Pronova now settles over the Stripe rail, above).
        # TODO(Payments Wave 2+): replace the simulated branch per method.
        # Installments are ALWAYS gated (real money; full-mint-then-lock on the webhook),
        # so they never take the simulated auto-complete/auto-mint branch. The Nova
        # certificate (sukuk) is admin-gated → deferred here, settled on approval.
        defer_payment = (
            (payment_method in PSP_INFLIGHT_METHODS)
            or is_installment
            or payment_method == SUKUK_METHOD
        )
        # Balance is real money debited synchronously above — there is NO webhook to complete
        # it, so it must settle INLINE even for an installment down-payment (the completion +
        # the installment-aware mint-then-LOCK + plan activation happen right here via
        # mint_investment, exactly as the webhook does for a card/crypto down-payment).
        if payment_method == BALANCE_METHOD:
            defer_payment = False
        if not defer_payment:
            investment.payment_status = PaymentStatus.COMPLETED
            investment.save(update_fields=["payment_status", "updated_at"])

        # Certificate with REAL property/SPV/fee data (no PDF — Wave 3): issued now only when
        # the payment is already confirmed; a deferred payment gets it when it settles.
        certificate = sync_certificate(investment)

    # Auto-mint AFTER commit (mint does its own network call + atomic recording).
    # For deferred-payment methods (card) we do NOT mint here — the webhook will,
    # once the real charge is confirmed.
    tokens_minted = False
    if not defer_payment:
        wallet = UserWallet.objects.filter(user=user).first()
        if wallet is not None:
            try:
                result = mint_investment(investment)
                tokens_minted = bool(result.get("minted"))
            except ChainError:
                # Chain unavailable/misconfigured — leave for a later manual mint.
                # NEVER fabricate a tx; tokens_minted stays False.
                tokens_minted = False

    return {
        "investment": investment,
        "tokens_minted": tokens_minted,
        "certificate_generated": certificate is not None,
        "payment_required": defer_payment,
    }


# --------------------------------------------------------------------------- #
# Owner earnings — Phase 7 Wave D.
# On a COMPLETED primary token sale, credit the property OWNER's internal balance
# (UserBalance) with the NET proceeds = gross − (platform + management fees), reusing
# the same balance/ledger stack investors & LPs use. Runs inside the mint atomic block
# so the credit commits with the mint. Idempotent (one credit per investment) and safe
# when the property has no linked owner (admin-seeded properties).
# --------------------------------------------------------------------------- #
OWNER_PRIMARY_SALE_SOURCE = "primary_sale"


def credit_owner_share(inv: Investment, prop: Property, *, gross, reference, memo=None):
    """
    Reusable owner-credit core: credit the property owner for one `gross` tranche of the
    token value, exactly once (idempotent on (source="primary_sale", `reference`)).

    Buyer-borne fees (Option A): the platform + management fee is charged to the BUYER at
    settlement, NOT carved out of the owner — so the owner is credited the FULL `gross`
    (the token value actually paid at this tranche). Returns the amount credited, or None
    when skipped (no linked owner / already credited / non-positive).

    Two callers share this core, each with a DISTINCT reference so their idempotency keys
    never collide: the down-payment/full-purchase path keys on the investment id; each
    installment (Wave C) keys on its InstallmentPayment id. So credits accrue as money
    actually arrives, tranche by tranche.
    """
    from apps.wallets.models import BalanceTransaction
    from apps.wallets.services import credit_user_balance

    # LOCKED #5: admin-seeded property with no owner → credit no one (skip safely).
    # (No platform-account routing this wave — flagged in DECISIONS.md.)
    if not prop.submitted_by_id:
        return None

    # Keyed idempotency guard: a given (source, reference) can only ever write ONE
    # primary_sale credit, even on webhook replay.
    if BalanceTransaction.objects.filter(
        source=OWNER_PRIMARY_SALE_SOURCE, reference=reference
    ).exists():
        return None

    # Option A (buyer-borne fees): the platform + management fee is charged to the BUYER
    # at settlement (Investment.fee_amount), so the owner receives the FULL token value —
    # no fee is carved out of the owner's proceeds here. The property's fee rates now drive
    # only the buyer's surcharge (services.fee_amount_for), not an owner deduction.
    net = Decimal(gross).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if net <= 0:
        return None

    credit_user_balance(
        prop.submitted_by, net,
        source=OWNER_PRIMARY_SALE_SOURCE,
        reference=reference,
        memo=memo or f"Primary sale: {inv.token_amount} {inv.token_symbol} of {prop.slug}",
    )
    return net


def _credit_owner_for_primary_sale(inv: Investment, prop: Property):
    """
    Credit the owner's net for the amount ACTUALLY PAID at this settlement: the full price
    for a normal buy, the DOWN-PAYMENT for an installment (`charge_amount`). Keyed on the
    investment id. Unchanged for normal buys (charge_amount == amount_invested). Wave C
    credits each later installment via `credit_owner_share` keyed on the installment id.
    """
    return credit_owner_share(
        inv, prop, gross=inv.charge_amount, reference=str(inv.id)
    )


# --------------------------------------------------------------------------- #
# Broker commission — Phase 12 Wave B.
# On a COMPLETED primary sale by an investor who was REFERRED by a broker, credit that
# broker a configurable % (BrokerProfile.commission_rate, default 5) of the GROSS amount.
# PLATFORM-BORNE + ADDITIVE: this does NOT reduce the investor's tokens or the owner's net
# (it's an extra, separately-funded credit). Runs inside the SAME mint atomic block as the
# owner credit, idempotent (one credit per investment), safe when there's no referring
# broker / the broker isn't active. NO platform-account debit is modeled in v1 (flagged in
# DECISIONS.md, like the null-owner primary-sale case).
# --------------------------------------------------------------------------- #
BROKER_COMMISSION_SOURCE = "broker_commission"


def credit_broker_share(inv: Investment, *, gross, reference, memo=None):
    """
    Reusable broker-commission core: credit the investor's referring broker their
    commission on one `gross` tranche, exactly once (idempotent on
    (source="broker_commission", `reference`)).

    Returns (broker, commission) when credited, or None when skipped (no referring broker /
    broker not approved / already credited / non-positive). PLATFORM-BORNE + ADDITIVE —
    NEVER touches the investor's tokens or the owner's net. As with the owner credit, the
    down-payment/full path keys on the investment id and each installment (Wave C) keys on
    its InstallmentPayment id, so the broker accrues commission as money actually arrives.
    """
    from apps.broker.models import BrokerCommission, BrokerProfile, BrokerStatus
    from apps.wallets.models import BalanceTransaction
    from apps.wallets.services import credit_user_balance

    # LOCKED #2a/#6: only when the investing user was referred by a broker.
    profile = getattr(inv.user, "profile", None)
    if profile is None or profile.referred_by_broker_id is None:
        return None

    # LOCKED #2b/#6: the referring broker must be currently APPROVED/active.
    broker = BrokerProfile.objects.filter(pk=profile.referred_by_broker_id).first()
    if broker is None or broker.status != BrokerStatus.APPROVED:
        return None

    # LOCKED #3: keyed idempotency — one broker_commission credit per (source, reference),
    # even on webhook/mint replay (mirrors the owner-credit guard exactly).
    if BalanceTransaction.objects.filter(
        source=BROKER_COMMISSION_SOURCE, reference=reference
    ).exists():
        return None

    # RATE RESOLUTION (Broker Listings): the PER-PROPERTY rate first
    # (Property.broker_commission_rate), falling back to the broker's OWN rate
    # (BrokerProfile.commission_rate) when the property's is null — NOT a platform setting.
    prop = inv.property
    prop_rate = getattr(prop, "broker_commission_rate", None)
    rate = Decimal(prop_rate if prop_rate is not None else (broker.commission_rate or 0))

    # LOCKED #1: commission = paid amount × rate% — platform-borne + additive, off the
    # amount ACTUALLY PAID this tranche, independent of the owner's fee math.
    gross = Decimal(gross)
    commission = (gross * rate / Decimal("100")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    if commission <= 0:
        return None

    credit_user_balance(
        broker.user, commission,
        source=BROKER_COMMISSION_SOURCE,
        reference=reference,
        memo=memo or f"Referral commission ({rate}%): {inv.token_symbol} of {prop.slug}",
    )

    # STAMP the structured, append-only commission record in the SAME atomic block. The
    # money-moving BalanceTransaction we just wrote is unique on (source, reference) by the
    # guard above, so fetch THAT row and tie the record to it (the idempotency anchor).
    # `rate_applied` is frozen at THIS rate — a later Property/broker rate change never
    # rewrites it.
    money_tx = BalanceTransaction.objects.filter(
        balance__user=broker.user, source=BROKER_COMMISSION_SOURCE, reference=reference,
    ).order_by("-created_at").first()
    BrokerCommission.objects.create(
        broker=broker,
        investment=inv,
        property_slug=prop.slug,
        property_name=prop.name,
        gross=gross,
        rate_applied=rate,
        commission=commission,
        balance_transaction=money_tx,
    )

    # LOCKED #4: bump the broker's accumulator in the SAME transaction (row-locked).
    locked = BrokerProfile.objects.select_for_update().get(pk=broker.pk)
    locked.total_commission_earned = (
        Decimal(locked.total_commission_earned or 0) + commission
    )
    locked.save(update_fields=["total_commission_earned", "updated_at"])
    return broker, commission


def _credit_broker_commission(inv: Investment):
    """
    Credit the referring broker on the amount ACTUALLY PAID at this settlement (full price
    normally, the down-payment for an installment — `charge_amount`), keyed on the
    investment id. Wave C credits each later installment via `credit_broker_share` keyed on
    the installment id.
    """
    return credit_broker_share(inv, gross=inv.charge_amount, reference=str(inv.id))


# --------------------------------------------------------------------------- #
# Part B — mint-tokens (REAL on-chain)
# --------------------------------------------------------------------------- #
def _deployed_on_this_chain(prop: Property):
    """Return the deployed contract address IFF it's on the chain we're connected to."""
    meta = getattr(prop, "token_metadata", None)
    if not meta or not meta.deployed_contract_address:
        return None
    if meta.deployment_chain_id != int(settings.CHAIN_ID):
        return None
    return meta.deployed_contract_address


def mint_investment(investment: Investment) -> dict:
    """
    Issue `token_amount` shares to the user's custodial wallet. Idempotent;
    serialized per-investment.

    Settlement follows the property: a property deployed on THIS chain gets a REAL
    on-chain mint (+ a WalletTransaction with the real tx hash); a ledger-only
    property settles the SAME OwnershipToken + owner/broker credits in our ledger,
    WITHOUT an on-chain tx — so buying ANY property produces a visible holding.

    Returns:
      {"minted": True, "already": True}                  already issued
      {"minted": True, "on_chain": True,  "tx_hash": …}  minted now (REAL tx)
      {"minted": True, "on_chain": False, "tx_hash": None} settled in the ledger
      {"minted": False, "reason": "no_wallet"}           pending (no custodial wallet)

    Never records a WalletTransaction that didn't occur on a chain.
    """
    with transaction.atomic():
        # Lock the investment row → idempotency + no concurrent double-mint of it.
        # NOTE: only select_related the NON-nullable `property` here — adding the
        # nullable `installment_plan` would LEFT-JOIN it and Postgres forbids
        # `FOR UPDATE` on the nullable side of an outer join. The plan is lazy-loaded
        # below, only on the installment path.
        inv = Investment.objects.select_for_update().select_related("property").get(
            pk=investment.pk
        )
        if inv.tokens_minted:
            return {"minted": True, "already": True}
        if inv.payment_status != PaymentStatus.COMPLETED:
            raise ValidationError(
                {"payment_status": "Investment payment is not completed."}
            )

        wallet = inv.wallet or UserWallet.objects.filter(user=inv.user).first()
        if wallet is None:
            return {"minted": False, "reason": "no_wallet"}

        prop = inv.property
        contract_address = _deployed_on_this_chain(prop)

        # A property deployed on THIS chain gets a REAL on-chain mint. A ledger-only
        # property (no deployed contract yet) settles the SAME way in our ledger —
        # the OwnershipToken + owner/broker credits below — but WITHOUT an on-chain tx,
        # so buying ANY property produces a visible holding (and pays owner/broker).
        # `result` is the chain receipt (on-chain) or None (ledger-only). Held under the
        # per-investment lock so a concurrent request for the SAME investment blocks
        # rather than double-minting.
        result = (
            chain_service.mint(contract_address, wallet.wallet_address, inv.token_amount)
            if contract_address
            else None
        )

        # Record the confirmed on-chain result (race-safe additive upsert).
        UserWallet.objects.select_for_update().get(pk=wallet.pk)  # serialize wallet writes
        supply = int(prop.token_supply or 0)
        token, _created = OwnershipToken.objects.select_for_update().get_or_create(
            wallet=wallet,
            property_id=prop.slug,
            defaults={
                "property_name": prop.name,
                "token_symbol": inv.token_symbol,
                "token_amount": 0,
            },
        )
        token.token_amount = token.token_amount + inv.token_amount
        token.token_value_usd = (Decimal(token.token_amount) * prop.token_price).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        token.ownership_percentage = (
            (Decimal(token.token_amount) / Decimal(supply) * Decimal("100")).quantize(
                Decimal("0.000001"), rounding=ROUND_HALF_UP
            )
            if supply
            else Decimal("0")
        )
        token.property_name = prop.name
        token.token_symbol = inv.token_symbol

        # FULL-MINT-THEN-LOCK (Installments Wave B): the FULL token_amount is minted in
        # ONE on-chain tx (above), but for an installment purchase only the DOWN-PAYMENT's
        # proportional share is RELEASED — the unpaid remainder is held LOCKED (reusing the
        # SAME OwnershipToken.locked_amount the LP/secondary markets honour, so locked
        # tokens can't be listed/sold). released = floor(down_paid / total × token_amount);
        # FLOOR so we NEVER release tokens that aren't paid for. Later installments (Wave C)
        # release the rest. A normal purchase locks nothing (released == token_amount).
        if inv.is_installment and inv.installment_plan_id:
            plan_total = Decimal(inv.installment_plan.total_amount)
            paid_now = Decimal(inv.charge_amount)
            released = (
                int((paid_now / plan_total * Decimal(inv.token_amount)).to_integral_value(rounding=ROUND_DOWN))
                if plan_total > 0
                else 0
            )
            released = max(0, min(int(inv.token_amount), released))
            locked_share = int(inv.token_amount) - released
            token.locked_amount = int(token.locked_amount) + locked_share

        # Nova Sukuk: the units the certificate paid for stay pledged to Nova Finance until
        # its clearance (the unpaid installment share is already locked above).
        if inv.payment_method == SUKUK_METHOD:
            from apps.payments.nova_pledge import pledge_units

            paid_units = int(inv.token_amount) - (
                locked_share if inv.is_installment and inv.installment_plan_id else 0
            )
            pledge_units(inv, wallet, token, paid_units)

        token.save()

        # Only an on-chain mint records a WalletTransaction — its tx_hash/block are
        # ALWAYS real chain values (wallets/models). A ledger-only settlement has no
        # tx to record; the OwnershipToken + Investment + BalanceTransaction are the
        # trail (the same shape seed_demo produces for ledger holdings).
        if result is not None:
            from apps.wallets.chain_log import log_mint

            log_mint(
                wallet,
                tx_hash=result["tx_hash"],          # REAL chain hash
                block=result.get("block_number"),   # REAL block
                chain_id=result.get("chain_id"),
                amount=inv.amount_invested, symbol=inv.token_symbol, units=int(inv.token_amount),
                property_slug=prop.slug, source=inv,
            )

        inv.tokens_minted = True
        inv.minted_at = timezone.now()
        inv.wallet = wallet
        inv.save(update_fields=["tokens_minted", "minted_at", "wallet", "updated_at"])

        # Installments Wave B: a CONFIRMED down-payment activates the plan (status active +
        # down_paid_at). In the SAME atomic block as the mint; idempotent (no-op if already
        # settled) and only reached once per investment (the tokens_minted guard above).
        if inv.is_installment and inv.installment_plan_id:
            from apps.installments.services import mark_down_payment_settled

            mark_down_payment_settled(inv.installment_plan)

        # The certificate follows the settlement: final now for a fully paid purchase, still
        # provisional while installments are owed or units are pledged to Nova Finance.
        sync_certificate(inv)

        # Phase 7 Wave D: a COMPLETED primary sale → credit the property owner the token
        # value actually paid at this settlement (the full price for a normal buy, the
        # down-payment for an installment). Buyer-borne fees (Option A): the fee was
        # charged to the buyer, so the owner receives the FULL token value (no fee carve).
        # SAME atomic block so the credit commits with the mint. Idempotent + null-safe.
        owner_net = _credit_owner_for_primary_sale(inv, prop)

        # Phase 12 Wave B: if this investor was referred by an active broker, credit the
        # broker their commission — ADDITIVE + platform-borne, in the SAME atomic block, so
        # it commits with the mint. Idempotent + null-safe. Does NOT alter `owner_net` or
        # the investor's tokens (computed/credited entirely independently above).
        broker_result = _credit_broker_commission(inv)

        # Phase 10: in-app notifications, inside the mint's atomic block so they commit
        # with it. Only reached once per investment (the `tokens_minted` guard above).
        notify(
            inv.user, NotificationType.INVESTMENT_MINTED,
            params={"property": prop.name, "slug": prop.slug, "tokens": inv.token_amount},
            action_url="/portfolio",
        )
        if owner_net is not None and prop.submitted_by_id:
            notify(
                prop.submitted_by, NotificationType.EARNINGS_CREDITED,
                params={"property": prop.name, "slug": prop.slug, "amount": str(owner_net)},
                action_url="/owner-wallet",
            )
        if broker_result is not None:
            broker, commission = broker_result
            notify(
                broker.user, NotificationType.BROKER_COMMISSION_CREDITED,
                params={"property": prop.name, "slug": prop.slug, "amount": str(commission)},
                action_url="/broker-dashboard",
            )

    return {
        "minted": True,
        "on_chain": result is not None,
        "tx_hash": result["tx_hash"] if result is not None else None,
        "block_number": result.get("block_number") if result is not None else None,
        "ownership_token_id": str(token.id),
        "owner_credited": None if owner_net is None else str(owner_net),
        "broker_credited": None if broker_result is None else str(broker_result[1]),
    }


REFUND_REASONS = {
    "expired": "the purchase had already expired before the payment arrived",
    "price_changed": "it arrived after your 30-minute reservation and the unit price had changed",
    "sold_out": "it arrived after your reservation and the units were no longer available",
}


def _late_settlement_blocker(inv: Investment):
    """Why a confirmed payment must be refunded instead of executed — or None. Caller holds the investment lock."""
    if inv.payment_status == PaymentStatus.FAILED:
        return "expired"
    if inv.reserved_until is None or timezone.now() <= inv.reserved_until:
        return None
    prop = Property.objects.select_for_update().get(pk=inv.property_id)
    if Decimal(prop.token_price) != Decimal(inv.price_per_token):
        return "price_changed"
    if inv.token_amount > available_tokens(prop, exclude=inv):
        return "sold_out"
    return None  # late, but same price and still available → execute normally


def _refund_to_wallet(inv: Investment, reason: str) -> None:
    """Credit what the buyer paid back to their wallet; void the buy (and its pending plan)."""
    from apps.installments.models import (
        InstallmentPayment,
        InstallmentPaymentStatus,
        InstallmentPlan,
        InstallmentPlanStatus,
    )
    from apps.notifications.models import Notification
    from apps.notifications.services import notify
    from apps.wallets.services import credit_user_balance

    amount = inv.settlement_amount
    credit_user_balance(
        inv.user, amount, source="purchase_refund", reference=str(inv.id),
        memo=f"Refund: {inv.token_amount} {inv.token_symbol} of {inv.property_name} ({reason})",
    )
    inv.payment_status = PaymentStatus.FAILED
    inv.refunded_at = timezone.now()
    inv.refund_reason = reason
    inv.save(update_fields=["payment_status", "refunded_at", "refund_reason", "updated_at"])
    if inv.installment_plan_id:
        # The down-payment never settled, so the plan never started: void it + its schedule.
        from apps.control.audit import audited_update

        voided = audited_update(
            InstallmentPlan.objects.filter(pk=inv.installment_plan_id, status=InstallmentPlanStatus.DRAFT),
            note="down payment refunded", status=InstallmentPlanStatus.CANCELLED,
        )
        if voided:
            audited_update(
                InstallmentPayment.objects.filter(
                    plan_id=inv.installment_plan_id, status=InstallmentPaymentStatus.PENDING),
                note="plan voided (down payment refunded)", status=InstallmentPaymentStatus.CANCELLED,
            )
    notify(
        inv.user, Notification.Type.PURCHASE_REFUNDED,
        params={
            "amount": f"{amount:,.2f}",
            "property": inv.property_name,
            "reason": REFUND_REASONS.get(reason, reason),
        },
        action_url="/wallet",
    )


def settle_investment(investment: Investment) -> dict:
    """
    Settle a COMPLETED buy: mark the investment `completed` (idempotent, row-locked) then
    mint. This is the SINGLE shared settlement step every non-simulated rail funnels
    through, so tokens, owner/broker credit, and the buyer-borne fee behave IDENTICALLY
    regardless of how the money arrived:
      * a confirmed PSP webhook/IPN  → apps.payments.services._complete_payment (card/crypto
        buy + installment down-payment),
      * an ADMIN-approved Nova certificate → apps.payments.sukuk_service.approve_certificate.
    Returns `mint_investment`'s result (mint is itself idempotent + null-safe on no-wallet).
    """
    with transaction.atomic():
        inv = Investment.objects.select_for_update().get(pk=investment.pk)
        if inv.refunded_at is not None:  # duplicate callback for an already-refunded buy
            return {"minted": False, "reason": "refunded"}
        # Webhook-safety + off-plan §3.4.1: never resurrect a FAILED investment (an abandoned
        # attempt the stale-inflight sweep expired, or one a PSP marked failed), and never
        # execute a payment that landed after its reservation at a since-changed price or
        # for units no longer available. The money was really captured, so it is refunded to
        # the buyer's wallet (idempotent via refunded_at) instead of being left stuck.
        blocker = _late_settlement_blocker(inv)
        if blocker:
            _refund_to_wallet(inv, blocker)
            log.warning("Refunded investment %s to wallet instead of settling (%s)", inv.pk, blocker)
            return {"minted": False, "reason": f"refunded_{blocker}"}
        if inv.payment_status != PaymentStatus.COMPLETED:
            inv.payment_status = PaymentStatus.COMPLETED
            inv.save(update_fields=["payment_status", "updated_at"])
        sync_certificate(inv)  # paid → the certificate is issued even if the mint is delayed
    return mint_investment(inv)


def plan_holding(plan):
    """The purchase row holding `plan` now: the latest open takeover of the whole plan, else the
    plan's own purchase (the original one, or a part bought from another plan) — None if closed."""
    taken = (Investment.objects.filter(assumed_plan=plan, closed_at__isnull=True, payment_status=PaymentStatus.COMPLETED)
             .order_by("-created_at").first())
    if taken is not None:
        return taken
    return (Investment.objects.filter(installment_plan=plan, is_installment=True, closed_at__isnull=True)
            .order_by("created_at").first())


def holding_figures(inv, plan) -> dict:
    """What a holding of `plan` stands at now (the Control Center's purchase figures):
    a takeover = the seller's cash at the takeover (value − the installments not paid before it,
    never below 0) + the installments paid since; the plan's own purchase = the down payment + the
    installments paid (a part bought from another plan: with the part already paid when bought)."""
    from apps.installments.models import InstallmentPaymentStatus as S

    rows = list(plan.payments.all())
    paid = [r for r in rows if r.status == S.PAID]
    zero = Decimal("0")
    if inv.assumed_plan_id == plan.pk:
        before = sum((Decimal(r.amount) for r in paid if r.paid_at and r.paid_at < inv.created_at), zero)
        owed_then = sum((Decimal(r.amount) for r in rows), zero) - before
        cash = max(zero, Decimal(inv.amount_invested) - owed_then)
        since = sum((Decimal(r.amount) for r in paid if r.paid_at and r.paid_at >= inv.created_at), zero)
        return {"paid": cash + since, "upfront": cash}
    down = Decimal(inv.down_payment_amount or 0) if inv.payment_status == PaymentStatus.COMPLETED else zero
    upfront = down
    if inv.payment_method == PLAN_SPLIT_METHOD:
        upfront += sum((Decimal(r.amount) for r in paid if r.paid_at and r.paid_at < inv.created_at), zero)
    return {"paid": down + sum((Decimal(r.amount) for r in paid), zero), "upfront": upfront}


def close_plan_holding(plan, at=None):
    """The whole plan changes hands: freeze its current holding as it stands (see the fields)."""
    inv = plan_holding(plan)
    if inv is None:
        return None
    f = holding_figures(inv, plan)
    Investment.objects.filter(pk=inv.pk).update(
        closed_at=at or timezone.now(), closed_units=inv.token_amount, closed_value=inv.amount_invested,
        closed_paid=f["paid"], closed_upfront=f["upfront"])
    return inv


def record_acquisition_cost(
    *, user, property_slug, property_name, token_symbol, token_amount,
    amount_paid, wallet=None, source, plan=None,
):
    """
    Record a COST-BASIS row (a completed `Investment`) for tokens acquired on the
    SECONDARY / LP market, so the portfolio's average-cost and return% are correct for
    ALL holdings — not only primary buys. Primary buys already create an Investment via
    `create_investment`; secondary/LP buys previously credited only an OwnershipToken.

    This does NOT move money or mint: the on-chain transfer + balance settlement already
    happened in the caller; this only RECORDS the price the buyer already paid. Idempotency
    is the caller's (settlement is guarded by the listing's completed-status check, so a
    re-run returns before reaching here). Returns the row, or None if the property/amount
    is unusable.
    """
    amount = Decimal(amount_paid)
    qty = int(token_amount)
    if qty <= 0 or amount <= 0:
        return None
    prop = Property.objects.filter(slug=property_slug).first()
    if prop is None:
        return None
    if plan is not None:
        close_plan_holding(plan)   # the seller's holding, frozen before the plan's rows move on
    inv = Investment.objects.create(
        user=user,
        property=prop,
        property_name=property_name,
        amount_invested=amount,
        token_amount=qty,
        token_symbol=token_symbol,
        price_per_token=(amount / Decimal(qty)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        ownership_percentage=Decimal("0"),
        payment_method=source,
        payment_status=PaymentStatus.COMPLETED,
        tokens_minted=True,
        minted_at=timezone.now(),
        wallet=wallet,
        assumed_plan=plan,
    )
    # Units that reach the investor by a market purchase, transfer or gift get their
    # ownership certificate at once — already fully paid, so it is final.
    sync_certificate(inv)
    return inv
