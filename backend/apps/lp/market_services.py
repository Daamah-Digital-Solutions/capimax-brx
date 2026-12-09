"""
LP secondary-market settlement — Phase 6 Wave 2 (SPEC §3.8; SECONDARY_MARKET_SURFACE.md).

The real, on-chain LP market: investors list ownership tokens (escrow-locked), approved
LPs buy them, and a purchase ATOMICALLY:
  * checks + debits the buyer LP's internal balance,
  * credits the seller's internal balance with the net proceeds (a reselling LP's LP units
    are paid back to its LP balance instead, apps/lp/accounting.py),
  * TRANSFERS the tokens on-chain seller→buyer (signed with the SELLER's custodial key),
  * consumes the escrow lock + moves the OwnershipToken positions to match the chain,
  * writes WalletTransaction "transfer" rows with the REAL tx hash, and
  * creates the LP's holding record.

This FIXES the old Supabase bug where a "purchase" marked the listing completed and
created a holding but never moved tokens on-chain nor debited the seller
(SECONDARY_MARKET_SURFACE.md §3.4). We mirror the minting discipline exactly: the chain
call happens under a row lock inside transaction.atomic(), DB state is written only
after a confirmed receipt, and we NEVER fabricate a tx hash.

Fee is BACKEND-CONFIGURABLE via settings.LP_MARKET_FEE_PERCENT (locked decision #3).

Off-plan decision 6 — the LP exit is PLATFORM-PRICED: the seller can't set a price. The
request is quoted at the current unit price minus LP_EXIT_DISCOUNT_PERCENT, the liquidity
fee (LP_MARKET_FEE_PERCENT) is deducted from it, and it stays open LP_EXIT_TTL_MINUTES. A unit
price change closes every open request on that property, and a request quoted at an older
price is never funded, even one that slipped past the closing. Listings from before the rule
(pricing="seller") keep the terms they were listed with.
"""
from __future__ import annotations

import logging
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.chain import service as chain_service
from apps.chain.exceptions import ChainError
from apps.notifications.services import NotificationType, notify
from apps.properties.models import Property
from apps.wallets.models import OwnershipToken, UserWallet, WalletTransaction
from apps.wallets.services import (
    units_held,
    credit_user_balance,
    get_or_create_custodial_wallet,
    load_custodial_signer,
)

from . import accounting as lp_accounting
from .models import LiquidityProvider, LPHolding, LPMarketListing, LPStatus, LPTransaction

log = logging.getLogger(__name__)


class InsufficientTokensError(APIException):
    status_code = 422
    default_detail = "You do not have enough unlocked tokens to list."
    default_code = "insufficient_tokens"


class InsufficientBalanceError(APIException):
    status_code = 402
    default_detail = "Insufficient LP balance for this purchase."
    default_code = "insufficient_balance"


class ListingUnavailableError(APIException):
    status_code = 409
    default_detail = "This listing is no longer available."
    default_code = "listing_unavailable"


class NotDeployedError(APIException):
    status_code = 409
    default_detail = "This property's token contract is not deployed; cannot settle on-chain."
    default_code = "contract_not_deployed"


# --------------------------------------------------------------------------- #
# Fee (backend-configurable, locked decision #3)
# --------------------------------------------------------------------------- #
def compute_fees(total_value: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    """Return (fee_percent, platform_fee_amount, net_amount) from the backend config."""
    pct = Decimal(str(settings.LP_MARKET_FEE_PERCENT))
    fee = (total_value * pct / Decimal("100")).quantize(Decimal("0.01"), ROUND_HALF_UP)
    net = (total_value - fee).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return pct, fee, net


def exit_terms() -> dict:
    """The platform's LP exit terms (decision 6), for the API and the UI."""
    from apps.secondary_market import fees

    return {
        "discount_percent": float(settings.LP_EXIT_DISCOUNT_PERCENT),
        "fee_percent": float(settings.LP_MARKET_FEE_PERCENT),
        "ttl_minutes": int(settings.LP_EXIT_TTL_MINUTES),
        # The peer secondary market's resale fee, paid by the buyer on top of the price.
        "secondary_fee_percent": float(settings.SECONDARY_MARKET_FEE_PERCENT),
        # The full 2026-11 schedule (seller / buyer / platform / LP share per deal).
        **fees.schedule(),
    }


def quote(prop: Property, token_amount: int) -> dict:
    """The platform price for selling `token_amount` units of `prop` to an LP right now."""
    reference = Decimal(prop.token_price)
    discount = Decimal(str(settings.LP_EXIT_DISCOUNT_PERCENT))
    unit_price = (reference * (Decimal("100") - discount) / Decimal("100")).quantize(
        Decimal("0.01"), ROUND_HALF_UP
    )
    total = (Decimal(token_amount) * unit_price).quantize(Decimal("0.01"), ROUND_HALF_UP)
    fee_pct, fee, net = compute_fees(total)
    from apps.secondary_market import fees

    return {
        "reference_price": reference,
        "discount_percent": discount,
        "unit_price": unit_price,
        "total_value": total,
        "fee_percent": fee_pct,
        "fee": fee,
        "net": net,
        # 2026-11: the buying LP's share of the seller's fee.
        "lp_share_percent": fees.lp_share_pct(),
        "lp_share": fees.lp_market(total)["lp_share"],
    }


def stale_reason(listing: LPMarketListing, now=None) -> str | None:
    """Why an open platform-priced request can no longer be funded (None = it can)."""
    if listing.pricing != LPMarketListing.Pricing.PLATFORM:
        return None
    if listing.expires_at and listing.expires_at <= (now or timezone.now()):
        return "expired"
    current = Property.objects.filter(slug=listing.property_id).values_list(
        "token_price", flat=True
    ).first()
    if current is None or Decimal(current) != Decimal(listing.reference_price or 0):
        return "price_changed"
    return None


def close_request(listing: LPMarketListing, reason: str) -> None:
    """
    Close an open exit request (caller holds its row lock): free the escrowed units, mark it
    expired with the reason, and tell the seller when a price change closed it.
    """
    _release_escrow(listing)
    listing.status = LPMarketListing.Status.EXPIRED
    listing.cancelled_at = timezone.now()
    listing.notes = (
        "Closed: the unit price changed." if reason == "price_changed"
        else "Expired: the quote lapsed."
    )
    listing.save(update_fields=["status", "cancelled_at", "notes", "updated_at"])
    lp_accounting.sync_listed(listing.seller, listing.property_id)
    if reason == "price_changed":
        notify(
            listing.seller, NotificationType.LP_EXIT_CLOSED,
            params={"property": listing.property_name, "tokens": listing.token_amount},
            action_url="/lp-market",
        )


def close_stale_requests(*, property_slug=None) -> int:
    """Close every open platform-priced request that expired or whose price moved."""
    open_ids = LPMarketListing.objects.filter(
        status=LPMarketListing.Status.LISTED, pricing=LPMarketListing.Pricing.PLATFORM,
    )
    if property_slug is not None:
        open_ids = open_ids.filter(property_id=property_slug)
    closed = 0
    for pk in list(open_ids.values_list("pk", flat=True)):
        with transaction.atomic():
            listing = (
                LPMarketListing.objects.select_for_update()
                .filter(pk=pk, status=LPMarketListing.Status.LISTED).first()
            )
            reason = stale_reason(listing) if listing else None
            if reason:
                close_request(listing, reason)
                closed += 1
    return closed


def close_requests_for_price_change(prop: Property) -> int:
    """
    Called by record_price inside its transaction, BEFORE it locks the property (lock order:
    open liquidity requests → property): every open platform-priced request on the property
    is closed, since it was quoted at the price that is being replaced.
    """
    closed = 0
    for listing in (
        LPMarketListing.objects.select_for_update()
        .filter(
            property_id=prop.slug, status=LPMarketListing.Status.LISTED,
            pricing=LPMarketListing.Pricing.PLATFORM,
        )
        .order_by("pk")
    ):
        close_request(listing, "price_changed")
        closed += 1
    return closed


class RequestClosedError(APIException):
    status_code = 409
    default_code = "REQUEST_CLOSED"

    def __init__(self, reason: str):
        super().__init__(detail={
            "code": "REQUEST_CLOSED",
            "reason": reason,
            "detail": (
                "This exit request was closed because the unit price changed."
                if reason == "price_changed"
                else "This exit request has expired."
            ),
        })


def _deployed_contract(property_slug: str) -> str:
    """The deployed PropertyToken address for a slug on THIS chain, or raise."""
    prop = Property.objects.filter(slug=property_slug).select_related("token_metadata").first()
    meta = getattr(prop, "token_metadata", None) if prop else None
    if not prop or not meta or not meta.deployed_contract_address:
        raise NotDeployedError()
    if meta.deployment_chain_id != int(settings.CHAIN_ID):
        raise NotDeployedError(
            detail="This property's token is deployed on a different chain."
        )
    return meta.deployed_contract_address


def _recompute_position(token: OwnershipToken, prop_slug: str) -> None:
    """Refresh an OwnershipToken's USD value + ownership % from the real supply."""
    prop = Property.objects.filter(slug=prop_slug).first()
    price = prop.token_price if prop else Decimal("100")
    supply = int(prop.token_supply or 0) if prop else 0
    token.token_value_usd = (Decimal(token.token_amount) * price).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    token.ownership_percentage = (
        (Decimal(token.token_amount) / Decimal(supply) * Decimal("100")).quantize(
            Decimal("0.000001"), rounding=ROUND_HALF_UP
        )
        if supply
        else Decimal("0")
    )


# --------------------------------------------------------------------------- #
# List (escrow-lock)
# --------------------------------------------------------------------------- #
def create_listing(*, user, data: dict) -> LPMarketListing:
    """
    Create a listing of the seller's UNLOCKED tokens and ESCROW-LOCK that amount so it
    can't be double-listed or transferred while the listing is active (locked decision #2).
    Enforces the supply invariant: a user can never list more than their unlocked balance.
    """
    property_id = data["property_id"]
    token_amount = int(data["token_amount"])
    if token_amount < 1:
        raise ValidationError({"token_amount": "Must list at least 1 token."})
    # Decision 6: the platform prices the request; any price sent by the client is ignored.
    prop = Property.objects.filter(slug=property_id).first()
    if prop is None:
        raise ValidationError({"property_id": "Property not found."})

    with transaction.atomic():
        wallet = UserWallet.objects.filter(user=user).first()
        if wallet is None:
            raise InsufficientTokensError(detail="You have no wallet / tokens to list.")
        position = (
            OwnershipToken.objects.select_for_update()
            .filter(wallet=wallet, property_id=property_id)
            .first()
        )
        # Units of a running installment plan are sold only as a whole position
        # (off-plan §6), so its paid-for units are left out here.
        from apps.installments.position import plan_bound_released

        available = (
            max(0, position.available_amount - plan_bound_released(user.pk, property_id))
            if position else 0
        )
        if available < token_amount:
            raise InsufficientTokensError(
                detail=f"Only {available} unlocked token(s) available to list."
            )

        q = quote(prop, token_amount)

        # Escrow-lock the listed amount.
        position.locked_amount = int(position.locked_amount) + token_amount
        position.save(update_fields=["locked_amount", "updated_at"])

        listing = LPMarketListing.objects.create(
            seller=user,
            property_id=property_id,
            property_name=data.get("property_name") or position.property_name,
            token_symbol=data.get("token_symbol") or position.token_symbol,
            token_amount=token_amount,
            unit_price=q["unit_price"],
            total_value=q["total_value"],
            platform_fee_percent=q["fee_percent"],
            platform_fee_amount=q["fee"],
            net_amount=q["net"],
            lp_fee_share_percent=q["lp_share_percent"],
            lp_fee_share_amount=q["lp_share"],
            pricing=LPMarketListing.Pricing.PLATFORM,
            reference_price=q["reference_price"],
            discount_percent=q["discount_percent"],
            expires_at=timezone.now() + timezone.timedelta(minutes=int(settings.LP_EXIT_TTL_MINUTES)),
            status=LPMarketListing.Status.LISTED,
            notes=data.get("notes") or None,
        )
    return listing


# --------------------------------------------------------------------------- #
# Cancel (unlock)
# --------------------------------------------------------------------------- #
def cancel_listing(*, user, listing_id) -> LPMarketListing:
    """Seller-scoped cancel → release the escrow lock. Idempotent on a non-listed row."""
    with transaction.atomic():
        listing = (
            LPMarketListing.objects.select_for_update()
            .filter(pk=listing_id, seller=user)
            .first()
        )
        if listing is None:
            raise ListingUnavailableError(detail="Listing not found.")
        if listing.status != LPMarketListing.Status.LISTED:
            return listing  # already cancelled/sold — nothing to unlock

        _release_escrow(listing)
        listing.status = LPMarketListing.Status.CANCELLED
        listing.cancelled_at = timezone.now()
        listing.save(update_fields=["status", "cancelled_at", "updated_at"])
        lp_accounting.sync_listed(user, listing.property_id)
    return listing


def _release_escrow(listing: LPMarketListing) -> None:
    """Decrement the seller's lock by this listing's amount (floored at 0)."""
    if listing.plan_id is not None:
        return  # plan units hold no escrow (apps/installments/split.py)
    wallet = UserWallet.objects.filter(user=listing.seller).first()
    if wallet is None:
        return
    position = (
        OwnershipToken.objects.select_for_update()
        .filter(wallet=wallet, property_id=listing.property_id)
        .first()
    )
    if position is None:
        return
    position.locked_amount = max(0, int(position.locked_amount) - int(listing.token_amount))
    position.save(update_fields=["locked_amount", "updated_at"])


# --------------------------------------------------------------------------- #
# Purchase (atomic on-chain settlement — the core)
# --------------------------------------------------------------------------- #
def purchase_listing(*, buyer_user, listing_id) -> dict:
    """
    An approved LP buys a listing. Atomic + idempotent:
      1. lock the listing; if already completed → return {already: True} (transfer once).
      2. require an approved LP buyer with sufficient internal balance (else 402, NO transfer).
      3. resolve the deployed contract; load the SELLER's custodial signer.
      4. TRANSFER tokens on-chain seller→buyer wallet (real tx) — under the lock.
      5. debit LP balance, credit seller proceeds, move OwnershipToken positions to
         match the chain, consume escrow, write WalletTransaction 'transfer' rows,
         create the LPHolding, mark the listing completed.
    Never fabricates a tx; on any pre-transfer failure nothing moves.
    """
    with transaction.atomic():
        listing = (
            LPMarketListing.objects.select_for_update().filter(pk=listing_id).first()
        )
        if listing is None:
            raise ListingUnavailableError(detail="Listing not found.")
        if listing.status == LPMarketListing.Status.COMPLETED:
            return {"completed": True, "already": True,
                    "tx_hash": listing.settlement_tx_hash}
        if listing.status != LPMarketListing.Status.LISTED:
            raise ListingUnavailableError()
        # Decision 6: a request quoted at an older price (or lapsed) is never funded — it is
        # closed here instead, and the closing commits.
        reason = stale_reason(listing)
        if reason:
            close_request(listing, reason)
            return {"completed": False, "closed": True, "reason": reason}
        if listing.plan_id is not None:
            return _purchase_plan_part(listing, buyer_user)

        # Buyer must be an APPROVED LP (also gated by HasActivatedLP at the view).
        lp = (
            LiquidityProvider.objects.select_for_update()
            .filter(user=buyer_user, status=LPStatus.APPROVED)
            .first()
        )
        if lp is None:
            raise PermissionDenied("Only approved LPs can purchase.")
        if buyer_user == listing.seller:
            raise ValidationError({"listing": "You cannot buy your own listing."})

        total = listing.total_value
        if lp.current_balance < total:
            raise InsufficientBalanceError()

        # Seller side: wallet + the escrow-locked position.
        seller_wallet = UserWallet.objects.filter(user=listing.seller).first()
        if seller_wallet is None:
            raise ListingUnavailableError(detail="Seller wallet missing.")
        seller_pos = (
            OwnershipToken.objects.select_for_update()
            .filter(wallet=seller_wallet, property_id=listing.property_id)
            .first()
        )
        if seller_pos is None or seller_pos.token_amount < listing.token_amount:
            raise ListingUnavailableError(detail="Seller no longer holds these tokens.")

        contract_address = _deployed_contract(listing.property_id)

        # Buyer gets a custodial wallet on demand (LPs aren't auto-walleted at KYB).
        buyer_wallet, _created = get_or_create_custodial_wallet(lp.user)

        # ---- REAL on-chain transfer, signed with the SELLER's custodial key ---- #
        signer = load_custodial_signer(seller_wallet)
        try:
            result = chain_service.transfer(
                contract_address, signer, buyer_wallet.wallet_address,
                int(listing.token_amount),
            )
        except ChainError:
            # Chain failed → nothing below runs; the atomic block rolls back. No fake tx.
            log.exception("LP-market on-chain transfer failed for listing %s", listing.pk)
            raise
        finally:
            del signer  # drop the signer (and its key) promptly

        tx_hash = result["tx_hash"]
        block = result.get("block_number")
        chain_id = result.get("chain_id")

        # ---- Settle cash: debit LP, credit seller (net) ---- #
        lp.current_balance = lp.current_balance - total
        lp.save(update_fields=["current_balance", "updated_at"])
        LPTransaction.objects.create(
            lp=lp, tx_type="purchase", amount=total, currency="USD",
            status=LPTransaction.TxStatus.COMPLETED,
            notes=f"LP-market purchase of listing {listing.pk}",
            processed_at=timezone.now(),
            source_type="lp.lpmarketlisting", source_id=str(listing.pk),
        )
        # A reselling LP's LP units are paid back to its LP balance; the rest to the wallet.
        to_wallet = lp_accounting.book_sale(
            seller=listing.seller, property_slug=listing.property_id,
            units=listing.token_amount, proceeds=listing.net_amount, market="lp",
            reference=f"LP market listing {listing.pk}", source=("lp.lpmarketlisting", str(listing.pk)),
        )
        if to_wallet > 0:
            credit_user_balance(
                listing.seller, to_wallet, source="lp_market_sale",
                reference=str(listing.pk),
                memo=f"Sale of {listing.token_amount} {listing.token_symbol}",
            )

        # ---- Move OwnershipToken positions to match the chain ---- #
        seller_pos.token_amount = int(seller_pos.token_amount) - int(listing.token_amount)
        seller_pos.locked_amount = max(
            0, int(seller_pos.locked_amount) - int(listing.token_amount)
        )
        _recompute_position(seller_pos, listing.property_id)
        if seller_pos.token_amount == 0:
            seller_pos.status = OwnershipToken.Status.SOLD
        seller_pos.save()

        buyer_pos, _bp_created = (
            OwnershipToken.objects.select_for_update().get_or_create(
                wallet=buyer_wallet,
                property_id=listing.property_id,
                defaults={
                    "property_name": listing.property_name,
                    "token_symbol": listing.token_symbol,
                    "token_amount": 0,
                },
            )
        )
        buyer_pos.token_amount = int(buyer_pos.token_amount) + int(listing.token_amount)
        buyer_pos.property_name = listing.property_name
        buyer_pos.token_symbol = listing.token_symbol
        buyer_pos.status = OwnershipToken.Status.ACTIVE
        _recompute_position(buyer_pos, listing.property_id)
        buyer_pos.save()

        # Record the buyer's cost basis (a completed Investment row) so portfolio return%
        # is correct for LP-acquired tokens. NO money flow change — the LP balance was
        # already debited above; this only RECORDS the price paid. Idempotent via the
        # completed-status guard at the top of this function. Local import avoids any
        # import cycle (investments.services never imports this module).
        from apps.investments.services import record_acquisition_cost

        record_acquisition_cost(
            user=buyer_user, property_slug=listing.property_id,
            property_name=listing.property_name, token_symbol=listing.token_symbol,
            token_amount=listing.token_amount, amount_paid=total,
            wallet=buyer_wallet, source="lp_market",
        )

        # ---- WalletTransaction 'transfer' rows (REAL chain values) ---- #
        from apps.wallets.chain_log import log_transfer

        log_transfer(seller_wallet, buyer_wallet, tx_hash=tx_hash, block=block, chain_id=chain_id,
                     amount=total, symbol=listing.token_symbol, units=int(listing.token_amount),
                     property_slug=listing.property_id, source=listing)

        # ---- LP holding + listing completion ---- #
        holding = LPHolding.objects.create(
            lp=lp, listing=listing,
            property_id=listing.property_id, property_name=listing.property_name,
            token_symbol=listing.token_symbol, token_amount=listing.token_amount,
            purchase_price=total, current_value=total,
            status=LPHolding.Status.HELD,
        )
        # The buying LP's share of the seller's fee (2026-11 schedule; 0 on older requests).
        lp_accounting.book_fee_share(
            user=lp.user, amount=listing.lp_fee_share_amount,
            note=f"Share of the seller's fee on {listing.token_amount} {listing.token_symbol} "
                 f"(LP market listing {listing.pk})", source=("lp.lpmarketlisting", str(listing.pk)),
        )
        now = timezone.now()
        listing.status = LPMarketListing.Status.COMPLETED
        listing.lp = lp
        listing.purchased_at = now
        listing.completed_at = now
        listing.settlement_tx_hash = tx_hash
        listing.seller_units_after = units_held(listing.seller_id, listing.property_id)   # D14
        listing.save(update_fields=[
            "status", "lp", "purchased_at", "completed_at", "settlement_tx_hash",
            "seller_units_after", "updated_at",
        ])
        lp_accounting.sync_listed(listing.seller, listing.property_id)

        # Phase 10: notify BOTH parties (replay-safe — completed-guard returns early on
        # a re-run). The buyer is the LP user.
        notify(
            listing.seller, NotificationType.SECONDARY_SALE_SELLER,
            params={"property": listing.property_name, "tokens": listing.token_amount,
                    "amount": str(listing.net_amount)},
            action_url="/secondary-market",
        )
        notify(
            lp.user, NotificationType.SECONDARY_SALE_BUYER,
            params={"property": listing.property_name, "tokens": listing.token_amount},
            action_url="/portfolio",
        )

    return {
        "completed": True,
        "tx_hash": tx_hash,
        "block_number": block,
        "holding_id": str(holding.id),
        "explorer_tx": result.get("explorer_tx"),
    }


# --------------------------------------------------------------------------- #
# Part of an installment plan sold to an LP (apps/installments/split.py). Platform-priced like
# any exit request: units × (unit price − discount) − the installments the LP takes over =
# the cash the LP pays; the liquidity fee comes off the seller's cash. No escrow — the plan's
# units can't be sold one by one, and units already offered elsewhere are not free.
# --------------------------------------------------------------------------- #
def _plan_quote(plan, units: int, prop: Property, *, inv=None) -> dict:
    from apps.installments.split import part_figures

    q = quote(prop, units)
    from apps.secondary_market import fees

    f = part_figures(plan, units, q["unit_price"], inv=inv, fee_percent=q["fee_percent"])
    return {**q, "cash": f["cash"], "fee": f["fee"], "net": f["seller_net"],
            "lp_share": fees.lp_market(f["cash"])["lp_share"],
            "assumed_principal": f["remaining_principal"], "figures": f}


def create_plan_listing(*, user, plan_id, units) -> LPMarketListing:
    """Offer `units` of the caller's ACTIVE installment plan to the LPs."""
    from apps.installments.models import InstallmentPayment, InstallmentPlan
    from apps.installments.position import plan_investment
    from apps.installments.split import check_part

    with transaction.atomic():
        list(InstallmentPayment.objects.select_for_update().filter(plan_id=plan_id).order_by("sequence"))
        plan = InstallmentPlan.objects.select_for_update().filter(pk=plan_id, investor=user).first()
        if plan is None:
            raise ValidationError({"plan_id": "Installment plan not found."})
        inv = plan_investment(plan)
        check_part(plan, units, inv=inv)
        units = int(units)
        prop = plan.property
        q = _plan_quote(plan, units, prop, inv=inv)
        if q["cash"] <= 0:
            raise ValidationError({
                "code": "below_remaining",
                "detail": "At the liquidity price these units don't cover their remaining installments.",
            })
        symbol = (
            OwnershipToken.objects.filter(wallet__user=user, property_id=prop.slug)
            .values_list("token_symbol", flat=True).first()
        ) or inv.token_symbol
        return LPMarketListing.objects.create(
            seller=user,
            property_id=prop.slug,
            property_name=prop.name,
            token_symbol=symbol,
            token_amount=units,
            unit_price=q["unit_price"],
            total_value=q["cash"],
            platform_fee_percent=q["fee_percent"],
            platform_fee_amount=q["fee"],
            net_amount=q["net"],
            lp_fee_share_percent=q["lp_share_percent"],
            lp_fee_share_amount=q["lp_share"],
            pricing=LPMarketListing.Pricing.PLATFORM,
            reference_price=q["reference_price"],
            discount_percent=q["discount_percent"],
            expires_at=timezone.now() + timezone.timedelta(minutes=int(settings.LP_EXIT_TTL_MINUTES)),
            plan=plan,
            assumed_principal=q["assumed_principal"],
            status=LPMarketListing.Status.LISTED,
        )


def refresh_plan_listings(plan, *, closed: bool = False) -> None:
    """
    An installment of `plan` was paid (the caller holds the plan's lock): re-quote its open LP
    requests on the new figures, or close them once the plan is paid off.
    """
    for listing in LPMarketListing.objects.select_for_update().filter(
        plan=plan, status=LPMarketListing.Status.LISTED,
    ):
        if closed:
            listing.status = LPMarketListing.Status.CANCELLED
            listing.cancelled_at = timezone.now()
            listing.notes = "Closed: the installment plan was fully paid."
            listing.save(update_fields=["status", "cancelled_at", "notes", "updated_at"])
            continue
        prop = Property.objects.get(slug=listing.property_id)
        q = _plan_quote(plan, int(listing.token_amount), prop)
        listing.total_value = q["cash"]
        listing.platform_fee_amount = q["fee"]
        listing.net_amount = q["net"]
        if Decimal(listing.lp_fee_share_percent):
            listing.lp_fee_share_amount = q["lp_share"]
        listing.assumed_principal = q["assumed_principal"]
        listing.save(update_fields=[
            "total_value", "platform_fee_amount", "net_amount", "lp_fee_share_amount",
            "assumed_principal", "updated_at",
        ])


def _purchase_plan_part(listing: LPMarketListing, buyer_user) -> dict:
    """
    An approved LP buys an open plan-part request (the caller holds the listing lock inside its
    atomic block and has checked the quote is fresh). Then: plan rows → plan → positions.
    """
    from apps.installments.models import InstallmentPayment, InstallmentPlan
    from apps.installments.position import plan_investment
    from apps.installments.split import check_part, split_plan
    from apps.secondary_market.services import PositionChangedError

    list(InstallmentPayment.objects.select_for_update().filter(plan_id=listing.plan_id).order_by("sequence"))
    plan = InstallmentPlan.objects.select_for_update().get(pk=listing.plan_id)
    lp = (
        LiquidityProvider.objects.select_for_update()
        .filter(user=buyer_user, status=LPStatus.APPROVED).first()
    )
    if lp is None:
        raise PermissionDenied("Only approved LPs can purchase.")
    if buyer_user == listing.seller:
        raise ValidationError({"listing": "You cannot buy your own listing."})
    if plan.investor_id != listing.seller_id:
        raise ListingUnavailableError(detail="This plan is no longer available.")
    units = int(listing.token_amount)
    inv = plan_investment(plan)
    try:
        check_part(plan, units, inv=inv, exclude_lp=listing.pk)
    except ValidationError:
        raise ListingUnavailableError(
            detail="This plan can't be sold right now (an installment is overdue or its units moved)."
        )
    prop = plan.property
    q = _plan_quote(plan, units, prop, inv=inv)
    if q["cash"] != Decimal(listing.total_value) or q["cash"] <= 0:
        raise PositionChangedError(q["figures"])
    cash = q["cash"]
    if lp.current_balance < cash:
        raise InsufficientBalanceError()

    seller_wallet = UserWallet.objects.filter(user=listing.seller).first()
    if seller_wallet is None:
        raise ListingUnavailableError(detail="Seller wallet missing.")
    contract_address = _deployed_contract(listing.property_id)
    buyer_wallet, _created = get_or_create_custodial_wallet(lp.user)

    signer = load_custodial_signer(seller_wallet)
    try:
        result = chain_service.transfer(contract_address, signer, buyer_wallet.wallet_address, units)
    except ChainError:
        log.exception("LP-market on-chain transfer failed for plan listing %s", listing.pk)
        raise
    finally:
        del signer
    tx_hash, block, chain_id = result["tx_hash"], result.get("block_number"), result.get("chain_id")

    lp.current_balance = lp.current_balance - cash
    lp.save(update_fields=["current_balance", "updated_at"])
    LPTransaction.objects.create(
        lp=lp, tx_type="purchase", amount=cash, currency="USD",
        status=LPTransaction.TxStatus.COMPLETED,
        notes=f"LP-market purchase of installment-plan units, listing {listing.pk}",
        processed_at=timezone.now(),
        source_type="lp.lpmarketlisting", source_id=str(listing.pk),
    )
    to_wallet = lp_accounting.book_sale(
        seller=listing.seller, property_slug=listing.property_id, units=units,
        proceeds=q["net"], market="lp", reference=f"LP market listing {listing.pk}",
        source=("lp.lpmarketlisting", str(listing.pk)),
    )
    if to_wallet > 0:
        credit_user_balance(
            listing.seller, to_wallet, source="lp_market_sale", reference=str(listing.pk),
            memo=f"Sale of {units} {listing.token_symbol} of an installment plan",
        )

    new_plan = split_plan(
        plan, units, lp.user, inv=inv, acquired_price=listing.unit_price, cost_source="lp_market",
    )

    from apps.wallets.chain_log import log_transfer

    log_transfer(seller_wallet, buyer_wallet, tx_hash=tx_hash, block=block, chain_id=chain_id,
                 amount=cash, symbol=listing.token_symbol, units=int(units),
                 property_slug=listing.property_id, source=listing)
    holding = LPHolding.objects.create(
        lp=lp, listing=listing, property_id=listing.property_id,
        property_name=listing.property_name, token_symbol=listing.token_symbol,
        token_amount=units, purchase_price=cash, current_value=cash,
        status=LPHolding.Status.HELD,
    )
    if Decimal(listing.lp_fee_share_percent):
        listing.lp_fee_share_amount = q["lp_share"]
        lp_accounting.book_fee_share(
            user=lp.user, amount=q["lp_share"],
            note=f"Share of the seller's fee on {units} {listing.token_symbol} "
                 f"(LP market listing {listing.pk})", source=("lp.lpmarketlisting", str(listing.pk)),
        )
    now = timezone.now()
    listing.status = LPMarketListing.Status.COMPLETED
    listing.lp = lp
    listing.purchased_at = now
    listing.completed_at = now
    listing.settlement_tx_hash = tx_hash
    listing.total_value = cash
    listing.platform_fee_amount = q["fee"]
    listing.net_amount = q["net"]
    listing.assumed_principal = q["assumed_principal"]
    listing.seller_units_after = units_held(listing.seller_id, listing.property_id)   # D14
    listing.save()
    lp_accounting.sync_listed(listing.seller, listing.property_id)

    notify(
        listing.seller, NotificationType.SECONDARY_SALE_SELLER,
        params={"property": listing.property_name, "tokens": units, "amount": str(q["net"])},
        action_url="/installments",
    )
    notify(
        lp.user, NotificationType.SECONDARY_SALE_BUYER,
        params={"property": listing.property_name, "tokens": units},
        action_url="/installments",
    )
    return {
        "completed": True,
        "tx_hash": tx_hash,
        "block_number": block,
        "holding_id": str(holding.id),
        "explorer_tx": result.get("explorer_tx"),
        "plan_id": str(new_plan.pk),
    }


# --------------------------------------------------------------------------- #
# Read helpers for the API
# --------------------------------------------------------------------------- #
def listings_for(user, *, is_approved_lp: bool):
    """(my_listings, market_listings) — market inventory only visible to approved LPs."""
    close_stale_requests()  # lapsed / re-priced requests never show as available
    mine = LPMarketListing.objects.filter(seller=user)
    market = (
        LPMarketListing.objects.filter(status=LPMarketListing.Status.LISTED)
        .exclude(seller=user)
        if is_approved_lp
        else LPMarketListing.objects.none()
    )
    return mine, market
