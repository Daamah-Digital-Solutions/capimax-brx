"""
Peer secondary-market settlement — Phase 6 Wave 3.

Mirrors apps/lp/market_services.py exactly, with two differences (locked decisions):
  * the buyer pays from their internal `UserBalance` (not the LP buying float), and
  * the buyer is any KYC-approved investor (not an approved LP) — gated at the view.

Escrow reuses `OwnershipToken.locked_amount`, which is SHARED with the LP market, so
the same tokens can never be listed on both markets at once (single-market
exclusivity falls out of the shared available-balance check). The on-chain transfer
is the SAME seller-signed `apps.chain.transfer`. Atomic + idempotent; never a fake tx.

Fee = settings.SECONDARY_MARKET_FEE_PERCENT (default 1%), paid by the BUYER on top of the
price; the seller receives the full price (off-plan decision 5). Listings made before that
rule (fee_payer="seller") settle on the terms they were listed with.

Off-plan §6 — POSITION sale: an active installment plan is listed and sold as ONE position.
The buyer pays the seller (units × price − remaining principal) + the resale fee, and takes
over the plan: its units (paid and locked), its remaining installments and their dates.
"""
from __future__ import annotations

import logging
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from apps.chain import service as chain_service
from apps.chain.exceptions import ChainError
from apps.notifications.services import NotificationType, notify
# Reuse the generic, stateless helpers from the LP market (contract resolution +
# position revaluation) so the two markets stay consistent.
from apps.lp.market_services import (
    InsufficientTokensError,
    ListingUnavailableError,
    NotDeployedError,
    _deployed_contract,
    _recompute_position,
)
from apps.wallets.models import OwnershipToken, UserWallet, WalletTransaction
from apps.wallets.services import (
    units_held,
    InsufficientBalance,
    credit_user_balance,
    debit_user_balance,
    get_or_create_custodial_wallet,
    load_custodial_signer,
)

from .models import SecondaryMarketListing

log = logging.getLogger(__name__)


class InsufficientBalanceError(APIException):
    status_code = 402
    default_detail = "Insufficient balance for this purchase."
    default_code = "insufficient_balance"


class PositionChangedError(APIException):
    """The position's figures moved since the buyer saw them (off-plan §6.6)."""

    status_code = 409
    default_code = "POSITION_CHANGED"

    def __init__(self, figures: dict):
        super().__init__(
            detail={
                "code": "POSITION_CHANGED",
                "detail": "The position's figures have changed. Please review them and confirm again.",
                "cash": str(figures["cash"]),
                "fee": str(figures["fee"]),
                "buyer_total": str(figures["buyer_total"]),
            }
        )


def compute_fees(total_value: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    """
    (fee_percent, platform_fee_amount, net_amount) from the peer-market config. The buyer
    pays the fee on top, so the seller's net is the full price.
    """
    pct = Decimal(str(settings.SECONDARY_MARKET_FEE_PERCENT))
    fee = (total_value * pct / Decimal("100")).quantize(Decimal("0.01"), ROUND_HALF_UP)
    net = Decimal(total_value).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return pct, fee, net


def _party_type(user) -> str:
    lp = getattr(user, "liquidity_provider", None)
    return "lp" if (lp and lp.status == "approved") else "investor"


# --------------------------------------------------------------------------- #
# List (escrow-lock) — shares OwnershipToken.locked_amount with the LP market.
# --------------------------------------------------------------------------- #
def create_listing(*, user, data: dict) -> SecondaryMarketListing:
    property_id = data["property_id"]
    token_amount = int(data["token_amount"])
    if token_amount < 1:
        raise ValidationError({"token_amount": "Must list at least 1 token."})
    unit_price = Decimal(str(data.get("unit_price") or 100))

    with transaction.atomic():
        wallet = UserWallet.objects.filter(user=user).first()
        if wallet is None:
            raise InsufficientTokensError(detail="You have no wallet / tokens to list.")
        position = (
            OwnershipToken.objects.select_for_update()
            .filter(wallet=wallet, property_id=property_id)
            .first()
        )
        # available_amount already nets out tokens locked by the LP market → a block
        # listed there can't be relisted here (single-market exclusivity). Units of a running
        # installment plan are sold only as a whole position (off-plan §6), so its paid-for
        # units are left out too.
        from apps.installments.position import plan_bound_released

        available = (
            max(0, position.available_amount - plan_bound_released(user.pk, property_id))
            if position else 0
        )
        if available < token_amount:
            raise InsufficientTokensError(
                detail=f"Only {available} unlocked token(s) available to list."
            )

        total_value = (Decimal(token_amount) * unit_price).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        # 2026-11 fee schedule: the buyer pays its fee on top, the seller its own fee out of
        # the price — none on an LP's LP-market units, where the LP gets a share of the
        # buyer's fee instead. Worked out again at settlement from the units sold then.
        from apps.lp import accounting as lp_accounting

        from . import fees

        split = fees.secondary(
            total_value, token_amount, lp_accounting.lp_units_held(user, property_id),
        )

        position.locked_amount = int(position.locked_amount) + token_amount
        position.save(update_fields=["locked_amount", "updated_at"])

        listing = SecondaryMarketListing.objects.create(
            seller=user,
            seller_type=_party_type(user),
            property_id=property_id,
            property_name=data.get("property_name") or position.property_name,
            token_symbol=data.get("token_symbol") or position.token_symbol,
            token_amount=token_amount,
            unit_price=unit_price,
            total_value=total_value,
            platform_fee_percent=split["buyer_fee_percent"],
            platform_fee_amount=split["buyer_fee"],
            net_amount=split["seller_net"],
            fee_payer=SecondaryMarketListing.FeePayer.BOTH,
            seller_fee_percent=split["seller_fee_percent"],
            seller_fee_amount=split["seller_fee"],
            lp_units=split["lp_units"],
            lp_fee_share_amount=split["lp_share"],
            status=SecondaryMarketListing.Status.LISTED,
            notes=data.get("notes") or None,
        )
    return listing


def cancel_listing(*, user, listing_id) -> SecondaryMarketListing:
    with transaction.atomic():
        _lock_plan_of(listing_id)  # position listings: payments → plan → listing
        listing = (
            SecondaryMarketListing.objects.select_for_update()
            .filter(pk=listing_id, seller=user)
            .first()
        )
        if listing is None:
            raise ListingUnavailableError(detail="Listing not found.")
        if listing.status != SecondaryMarketListing.Status.LISTED:
            return listing
        _release_escrow(listing)
        listing.status = SecondaryMarketListing.Status.CANCELLED
        listing.cancelled_at = timezone.now()
        listing.save(update_fields=["status", "cancelled_at", "updated_at"])
        from apps.lp.accounting import sync_listed

        sync_listed(user, listing.property_id)
    return listing


def _escrow_amount(listing: SecondaryMarketListing) -> int:
    """
    Units this listing holds in the seller's escrow. A unit listing holds all its units. A
    position listing holds the plan's PAID units (its unpaid units are locked by the plan
    itself); installments settled while it is listed keep their units in escrow.
    """
    if listing.plan_id is None:
        return int(listing.token_amount)
    if listing.plan_part:
        return 0  # a part listing holds no escrow (apps/installments/split.py)
    from apps.installments.services import _down_paid, _released_for

    plan = listing.plan
    paid = _down_paid(plan) + sum(
        (Decimal(p.amount) for p in plan.payments.all() if p.status == "paid"), Decimal("0")
    )
    return _released_for(paid, Decimal(plan.total_amount), int(listing.token_amount))


def _release_escrow(listing: SecondaryMarketListing) -> None:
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
    escrow = _escrow_amount(listing)
    position.locked_amount = max(0, int(position.locked_amount) - escrow)
    position.save(update_fields=["locked_amount", "updated_at"])


# --------------------------------------------------------------------------- #
# Purchase (atomic on-chain settlement; buyer pays from UserBalance)
# --------------------------------------------------------------------------- #
def purchase_listing(*, buyer_user, listing_id, expected_cash=None, expected_fee=None,
                     units=None) -> dict:
    head = SecondaryMarketListing.objects.filter(pk=listing_id).only("plan_id", "plan_part").first()
    if head is not None and head.plan_id is not None and head.plan_part:
        return buy_plan_part(
            buyer_user=buyer_user, listing_id=listing_id, units=units,
            expected_cash=expected_cash, expected_fee=expected_fee,
        )
    if head is not None and head.plan_id is not None:
        return buy_position(
            buyer_user=buyer_user, listing_id=listing_id,
            expected_cash=expected_cash, expected_fee=expected_fee,
        )
    with transaction.atomic():
        listing = (
            SecondaryMarketListing.objects.select_for_update().filter(pk=listing_id).first()
        )
        if listing is None:
            raise ListingUnavailableError(detail="Listing not found.")
        if listing.status == SecondaryMarketListing.Status.COMPLETED:
            return {"completed": True, "already": True,
                    "tx_hash": listing.settlement_tx_hash}
        if listing.status != SecondaryMarketListing.Status.LISTED:
            raise ListingUnavailableError()
        if buyer_user == listing.seller:
            raise ValidationError({"listing": "You cannot buy your own listing."})

        total = listing.total_value
        buyer_pays = listing.buyer_total  # + the resale fee when the buyer carries it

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

        buyer_wallet, _created = get_or_create_custodial_wallet(buyer_user)

        # Debit the buyer FIRST (rolls back the whole tx on a shortfall → no transfer).
        try:
            debit_user_balance(
                buyer_user, buyer_pays, source="secondary_market_purchase",
                reference=str(listing.pk),
                memo=f"Buy {listing.token_amount} {listing.token_symbol}",
            )
        except InsufficientBalance:
            raise InsufficientBalanceError()

        tx_hash, block, chain_id, explorer_tx, on_chain = _transfer(
            listing, seller_wallet, buyer_wallet, int(listing.token_amount)
        )

        # Credit the seller's net proceeds (a reselling LP's LP units go back to its LP
        # balance, apps/lp/accounting.py).
        from apps.lp import accounting as lp_accounting

        if listing.fee_payer == SecondaryMarketListing.FeePayer.BOTH:
            _settle_seller(listing, lp_accounting)
        else:
            # A listing made before the 2026-11 fee schedule settles on its own terms.
            to_wallet = lp_accounting.book_sale(
                seller=listing.seller, property_slug=listing.property_id,
                units=listing.token_amount, proceeds=listing.net_amount, market="secondary",
                reference=f"secondary listing {listing.pk}", source=("secondary_market.secondarymarketlisting", str(listing.pk)),
            )
            if to_wallet > 0:
                credit_user_balance(
                    listing.seller, to_wallet, source="secondary_market_sale",
                    reference=str(listing.pk),
                    memo=f"Sale of {listing.token_amount} {listing.token_symbol}",
                )

        # Move OwnershipToken positions to match the chain.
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
        # is correct for secondary-acquired tokens. NO money flow change — the debit above
        # already happened; this only RECORDS the price paid. Idempotent via the
        # completed-status guard at the top of this function. Local import avoids any
        # import cycle (investments.services never imports this module).
        from apps.investments.services import record_acquisition_cost

        record_acquisition_cost(
            user=buyer_user, property_slug=listing.property_id,
            property_name=listing.property_name, token_symbol=listing.token_symbol,
            token_amount=listing.token_amount, amount_paid=total,
            wallet=buyer_wallet, source="secondary_market",
        )

        from apps.wallets.chain_log import log_transfer

        log_transfer(seller_wallet, buyer_wallet, tx_hash=tx_hash, block=block, chain_id=chain_id,
                     amount=total, symbol=listing.token_symbol, units=int(listing.token_amount),
                     property_slug=listing.property_id, source=listing)

        now = timezone.now()
        listing.status = SecondaryMarketListing.Status.COMPLETED
        listing.buyer = buyer_user
        listing.buyer_type = _party_type(buyer_user)
        listing.purchased_at = now
        listing.completed_at = now
        listing.settlement_tx_hash = tx_hash
        listing.seller_units_after = units_held(listing.seller_id, listing.property_id)   # D14
        listing.save(update_fields=[
            "status", "buyer", "buyer_type", "purchased_at", "completed_at",
            "settlement_tx_hash", "seller_units_after", "updated_at",
        ])
        lp_accounting.sync_listed(listing.seller, listing.property_id)

        # Phase 10: notify BOTH parties (replay-safe — the completed-guard above returns
        # early on a re-run). Inside the atomic block so they commit with settlement.
        notify(
            listing.seller, NotificationType.SECONDARY_SALE_SELLER,
            params={"property": listing.property_name, "tokens": listing.token_amount,
                    "amount": str(listing.net_amount)},
            action_url="/secondary-market",
        )
        notify(
            buyer_user, NotificationType.SECONDARY_SALE_BUYER,
            params={"property": listing.property_name, "tokens": listing.token_amount},
            action_url="/portfolio",
        )

    return {
        "completed": True,
        "tx_hash": tx_hash,
        "block_number": block,
        "explorer_tx": explorer_tx,
        "on_chain": on_chain,
    }


def _settle_seller(listing, lp_accounting) -> None:
    """
    Pay the seller of a 2026-11 listing (fees.secondary): the fee split is worked out again from
    the LP units the seller holds now. LP units are paid back to the LP balance at their full
    value plus the LP's share of the buyer's fee; the seller's own units go to the wallet less
    the seller's fee. The buyer's fee was fixed when the listing was made and is not touched.
    """
    from . import fees

    units = int(listing.token_amount)
    lp_units = min(units, lp_accounting.lp_units_held(listing.seller, listing.property_id))
    split = fees.secondary(listing.total_value, units, lp_units)
    split_buyer_fee = Decimal(listing.platform_fee_amount)
    if lp_units:
        lp_accounting.book_sale(
            seller=listing.seller, property_slug=listing.property_id, units=lp_units,
            proceeds=split["lp_value"], market="secondary",
            reference=f"secondary listing {listing.pk}", source=("secondary_market.secondarymarketlisting", str(listing.pk)),
        )
        lp_accounting.book_fee_share(
            user=listing.seller, amount=split["lp_share"],
            note=f"Share of the buyer's fee on {lp_units} {listing.token_symbol} "
                 f"(secondary listing {listing.pk})", source=("secondary_market.secondarymarketlisting", str(listing.pk)),
        )
    to_wallet = split["total"] - split["lp_value"] - split["seller_fee"]
    if to_wallet > 0:
        credit_user_balance(
            listing.seller, to_wallet, source="secondary_market_sale",
            reference=str(listing.pk),
            memo=f"Sale of {units - lp_units} {listing.token_symbol}",
        )
    listing.seller_fee_percent = split["seller_fee_percent"]
    listing.seller_fee_amount = split["seller_fee"]
    listing.net_amount = split["seller_net"]
    listing.lp_units = lp_units
    listing.lp_fee_share_amount = split["lp_share"]
    listing.platform_fee_amount = split_buyer_fee
    listing.save(update_fields=[
        "seller_fee_percent", "seller_fee_amount", "net_amount", "lp_units",
        "lp_fee_share_amount", "updated_at",
    ])


def _transfer(listing, seller_wallet, buyer_wallet, amount: int):
    """
    Move `amount` units seller → buyer: on-chain when the property's token contract is
    deployed, otherwise an OFF-CHAIN custodial settlement (client note 14) where the
    OwnershipToken positions are the ledger of record. Non-deployed / demo / pre-launch
    inventory has no contract, so we settle the positions instead of hard-blocking the trade.
    No fake tx is ever emitted: off-chain rows carry an explicit "offchain:" marker, never a
    fabricated hash. Returns (tx_hash, block, chain_id, explorer_tx, on_chain).
    """
    try:
        contract_address = _deployed_contract(listing.property_id)
    except NotDeployedError:
        return f"offchain:{listing.pk}", None, None, None, False

    # REAL on-chain transfer, signed with the SELLER's custodial key.
    signer = load_custodial_signer(seller_wallet)
    try:
        result = chain_service.transfer(
            contract_address, signer, buyer_wallet.wallet_address, int(amount)
        )
    except ChainError:
        log.exception("Peer-market on-chain transfer failed for listing %s", listing.pk)
        raise
    finally:
        del signer
    return (
        result["tx_hash"], result.get("block_number"), result.get("chain_id"),
        result.get("explorer_tx"), True,
    )


# --------------------------------------------------------------------------- #
# Off-plan §6 — POSITION sale (a whole active installment plan).
# Lock order (no deadlock with the installment settlement, which locks a payment row and
# then its plan): plan's payment rows → plan → listing → positions → balances.
# --------------------------------------------------------------------------- #
def _lock_plan_of(listing_id):
    """Lock the payment rows + plan of a position listing (no-op for a unit listing)."""
    from apps.installments.models import InstallmentPayment, InstallmentPlan

    plan_id = (
        SecondaryMarketListing.objects.filter(pk=listing_id)
        .values_list("plan_id", flat=True).first()
    )
    if plan_id is None:
        return None
    list(InstallmentPayment.objects.select_for_update().filter(plan_id=plan_id).order_by("sequence"))
    return InstallmentPlan.objects.select_for_update().get(pk=plan_id)


def _current_price(property_slug) -> Decimal:
    from apps.properties.models import Property

    prop = Property.objects.filter(slug=property_slug).only("token_price").first()
    return Decimal(prop.token_price) if prop else Decimal("0")


def create_position_listing(*, user, plan_id, price_per_unit=None) -> SecondaryMarketListing:
    """
    List the caller's whole ACTIVE installment plan as one position at `price_per_unit`
    (default: the current unit price). The cash the seller would receive must be above 0,
    i.e. the price must cover the remaining principal. Escrows the plan's paid units.
    """
    from apps.installments.models import InstallmentPayment, InstallmentPlan
    from apps.installments.position import block_reason, plan_investment, position_figures

    with transaction.atomic():
        list(InstallmentPayment.objects.select_for_update().filter(plan_id=plan_id).order_by("sequence"))
        plan = (
            InstallmentPlan.objects.select_for_update()
            .filter(pk=plan_id, investor=user).first()
        )
        if plan is None:
            raise ValidationError({"plan_id": "Installment plan not found."})
        if SecondaryMarketListing.objects.filter(
            plan=plan, status=SecondaryMarketListing.Status.LISTED
        ).exists():
            raise ValidationError({"plan_id": "This position is already listed."})

        slug = plan.property.slug
        price = Decimal(str(price_per_unit)) if price_per_unit else _current_price(slug)
        if price <= 0:
            raise ValidationError({"price_per_unit": "Enter a price above 0."})
        inv = plan_investment(plan)
        figures = position_figures(plan, price, inv=inv)
        reason = block_reason(plan, inv, figures)
        if reason == "below_remaining":
            floor = (figures["remaining_principal"] / figures["units"]).quantize(Decimal("0.01"))
            raise ValidationError({
                "price_per_unit": (
                    f"The price must cover the remaining installments: above ${floor} per unit."
                ),
                "code": "below_remaining",
            })
        if reason is not None:
            raise ValidationError({"plan_id": f"This position can't be listed ({reason}).", "code": reason})

        wallet = UserWallet.objects.filter(user=user).first()
        position = (
            OwnershipToken.objects.select_for_update()
            .filter(wallet=wallet, property_id=slug).first()
            if wallet else None
        )
        units = figures["units"]
        paid_units = units - _plan_locked_units(plan, units)
        # The plan's paid units must still be free (not escrowed in a unit listing).
        if position is None or position.available_amount < paid_units:
            raise InsufficientTokensError(
                detail="Some of this plan's units are listed elsewhere. Cancel that listing first."
            )
        position.locked_amount = int(position.locked_amount) + paid_units
        position.save(update_fields=["locked_amount", "updated_at"])

        return SecondaryMarketListing.objects.create(
            seller=user,
            seller_type=_party_type(user),
            property_id=slug,
            property_name=plan.property.name,
            token_symbol=position.token_symbol,
            token_amount=units,
            unit_price=figures["price_per_unit"],
            total_value=figures["cash"],
            platform_fee_percent=figures["fee_percent"],
            platform_fee_amount=figures["fee"],
            **_plan_seller_terms(figures["cash"], units),
            plan=plan,
            position_value=figures["position_value"],
            paid_principal=figures["paid_principal"],
            assumed_principal=figures["remaining_principal"],
            status=SecondaryMarketListing.Status.LISTED,
        )


def _plan_locked_units(plan, units: int) -> int:
    """The plan's UNPAID units (locked by the plan itself)."""
    from apps.installments.services import _down_paid, _released_for

    paid = _down_paid(plan) + sum(
        (Decimal(p.amount) for p in plan.payments.all() if p.status == "paid"), Decimal("0")
    )
    return units - _released_for(paid, Decimal(plan.total_amount), units)


def _plan_seller_terms(cash, units: int) -> dict:
    """The seller's side of a plan listing under the 2026-11 schedule (fees.plan_sale)."""
    from . import fees

    split = fees.plan_sale(cash, units)
    return {
        "fee_payer": SecondaryMarketListing.FeePayer.BOTH,
        "seller_fee_percent": split["seller_fee_percent"],
        "seller_fee_amount": split["seller_fee"],
        "net_amount": split["seller_net"],
    }


def refresh_position_listing(listing: SecondaryMarketListing) -> None:
    """Re-derive an open position listing's figures (after an installment was paid)."""
    from apps.installments.position import position_figures
    from apps.installments.split import part_figures

    if listing.plan_part:
        figures = part_figures(listing.plan, int(listing.token_amount), listing.unit_price)
    else:
        figures = position_figures(listing.plan, listing.unit_price)
    listing.total_value = figures["cash"]
    listing.net_amount = figures["cash"]
    listing.platform_fee_percent = figures["fee_percent"]
    listing.platform_fee_amount = figures["fee"]
    if listing.fee_payer == SecondaryMarketListing.FeePayer.BOTH:
        terms = _plan_seller_terms(figures["cash"], int(listing.token_amount))
        listing.seller_fee_percent = terms["seller_fee_percent"]
        listing.seller_fee_amount = terms["seller_fee_amount"]
        listing.net_amount = terms["net_amount"]
    listing.position_value = figures["position_value"]
    listing.paid_principal = figures["paid_principal"]
    listing.assumed_principal = figures["remaining_principal"]
    listing.save(update_fields=[
        "total_value", "net_amount", "platform_fee_percent", "platform_fee_amount",
        "seller_fee_percent", "seller_fee_amount",
        "position_value", "paid_principal", "assumed_principal", "updated_at",
    ])


def close_position_listing(listing: SecondaryMarketListing) -> None:
    """
    The plan was paid off while listed: close the listing (its units are now plain units the
    holder sells like any others). Called by the installment settlement under its locks, after
    the plan already counts every unit as paid, so the whole position leaves escrow.
    """
    _release_escrow(listing)
    listing.status = SecondaryMarketListing.Status.CANCELLED
    listing.cancelled_at = timezone.now()
    listing.notes = "Closed: the installment plan was fully paid."
    listing.save(update_fields=["status", "cancelled_at", "notes", "updated_at"])


def buy_position(*, buyer_user, listing_id, expected_cash=None, expected_fee=None) -> dict:
    """
    Buy a whole position, atomically: the buyer pays the seller's cash + the resale fee, all
    the plan's units move to the buyer (its unpaid units stay locked for the plan), and the
    plan itself — remaining installments, dates, fees, any overdue row — becomes the buyer's.
    The buyer must confirm the cash and fee they saw; if either moved → POSITION_CHANGED.
    """
    from apps.installments.position import position_figures
    from apps.investments.services import record_acquisition_cost

    with transaction.atomic():
        plan = _lock_plan_of(listing_id)
        listing = SecondaryMarketListing.objects.select_for_update().filter(pk=listing_id).first()
        if listing is None or plan is None:
            raise ListingUnavailableError(detail="Listing not found.")
        if listing.status == SecondaryMarketListing.Status.COMPLETED:
            if listing.buyer_id == buyer_user.pk:  # a replay of the same purchase
                return {"completed": True, "already": True, "tx_hash": listing.settlement_tx_hash}
            raise ListingUnavailableError()
        if listing.status != SecondaryMarketListing.Status.LISTED:
            raise ListingUnavailableError()
        if buyer_user == listing.seller:
            raise ValidationError({"listing": "You cannot buy your own listing."})
        if plan.investor_id != listing.seller_id or plan.status != "active":
            raise ListingUnavailableError(detail="This position is no longer available.")

        figures = position_figures(plan, listing.unit_price)
        if expected_cash is None or expected_fee is None:
            raise ValidationError({
                "expected_cash": "Confirm the amount shown (expected_cash and expected_fee).",
            })
        if (
            Decimal(str(expected_cash)).quantize(Decimal("0.01")) != figures["cash"]
            or Decimal(str(expected_fee)).quantize(Decimal("0.01")) != figures["fee"]
        ):
            raise PositionChangedError(figures)
        if figures["cash"] <= 0:
            raise ListingUnavailableError(detail="This position is no longer available.")

        units = figures["units"]
        plan_locked = _plan_locked_units(plan, units)

        seller_wallet = UserWallet.objects.filter(user=listing.seller).first()
        buyer_wallet, _created = get_or_create_custodial_wallet(buyer_user)
        positions = {}
        for w in sorted((seller_wallet, buyer_wallet), key=lambda w: str(w.user_id)):
            pos, _ = OwnershipToken.objects.select_for_update().get_or_create(
                wallet=w, property_id=listing.property_id,
                defaults={
                    "property_name": listing.property_name,
                    "token_symbol": listing.token_symbol,
                    "token_amount": 0,
                },
            )
            positions[w.pk] = pos
        seller_pos = positions[seller_wallet.pk]
        buyer_pos = positions[buyer_wallet.pk]
        if int(seller_pos.token_amount) < units:
            raise ListingUnavailableError(detail="Seller no longer holds these units.")

        # Money: buyer pays cash + fee, seller receives the cash in full. Balances are locked
        # in user-id order.
        def _debit():
            try:
                debit_user_balance(
                    buyer_user, figures["buyer_total"], source="secondary_market_purchase",
                    reference=str(listing.pk),
                    memo=f"Buy installment position: {units} {listing.token_symbol}",
                )
            except InsufficientBalance:
                raise InsufficientBalanceError()

        from . import fees

        split = fees.plan_sale(figures["cash"], units)
        new_terms = listing.fee_payer == SecondaryMarketListing.FeePayer.BOTH
        seller_fee = split["seller_fee"] if new_terms else Decimal("0")

        def _credit():
            if figures["cash"] - seller_fee > 0:
                credit_user_balance(
                    listing.seller, figures["cash"] - seller_fee, source="secondary_market_sale",
                    reference=str(listing.pk),
                    memo=f"Sale of installment position: {units} {listing.token_symbol}",
                )

        for step in (sorted([(str(buyer_user.pk), _debit), (str(listing.seller_id), _credit)])):
            step[1]()

        tx_hash, block, chain_id, explorer_tx, on_chain = _transfer(
            listing, seller_wallet, buyer_wallet, units
        )

        # Units: all of them leave the seller (paid ones were in escrow, unpaid ones locked by
        # the plan); the buyer receives them with the plan's unpaid share still locked.
        seller_pos.token_amount = int(seller_pos.token_amount) - units
        seller_pos.locked_amount = max(0, int(seller_pos.locked_amount) - units)
        _recompute_position(seller_pos, listing.property_id)
        if seller_pos.token_amount == 0:
            seller_pos.status = OwnershipToken.Status.SOLD
        seller_pos.save()

        buyer_pos.token_amount = int(buyer_pos.token_amount) + units
        buyer_pos.locked_amount = int(buyer_pos.locked_amount) + plan_locked
        buyer_pos.property_name = listing.property_name
        buyer_pos.token_symbol = listing.token_symbol
        buyer_pos.status = OwnershipToken.Status.ACTIVE
        _recompute_position(buyer_pos, listing.property_id)
        buyer_pos.save()

        # The plan is the buyer's now: its remaining rows are debited from their wallet and
        # the reminders go to them (fresh — the seller's reminder doesn't carry over).
        plan.investor = buyer_user
        plan.save(update_fields=["investor", "updated_at"])
        plan.payments.filter(status__in=("pending", "missed")).update(
            reminder_sent_at=None, due_reminder_sent_at=None
        )

        # The buyer's cost basis is their entry price on ALL the units (paid now + assumed).
        record_acquisition_cost(
            user=buyer_user, property_slug=listing.property_id,
            property_name=listing.property_name, token_symbol=listing.token_symbol,
            token_amount=units, amount_paid=figures["position_value"],
            wallet=buyer_wallet, source="secondary_market", plan=plan,
        )

        from apps.wallets.chain_log import log_transfer

        log_transfer(seller_wallet, buyer_wallet, tx_hash=tx_hash, block=block, chain_id=chain_id,
                     amount=figures["cash"], symbol=listing.token_symbol, units=int(units),
                     property_slug=listing.property_id, source=listing)

        now = timezone.now()
        listing.status = SecondaryMarketListing.Status.COMPLETED
        listing.buyer = buyer_user
        listing.buyer_type = _party_type(buyer_user)
        listing.purchased_at = now
        listing.completed_at = now
        listing.settlement_tx_hash = tx_hash
        listing.total_value = figures["cash"]
        listing.net_amount = figures["cash"] - seller_fee
        listing.platform_fee_percent = figures["fee_percent"]
        listing.platform_fee_amount = figures["fee"]
        listing.seller_fee_percent = split["seller_fee_percent"] if new_terms else 0
        listing.seller_fee_amount = seller_fee
        listing.position_value = figures["position_value"]
        listing.paid_principal = figures["paid_principal"]
        listing.assumed_principal = figures["remaining_principal"]
        listing.seller_units_after = units_held(listing.seller_id, listing.property_id)   # D14
        listing.save()

        notify(
            listing.seller, NotificationType.SECONDARY_SALE_SELLER,
            params={"property": listing.property_name, "tokens": units,
                    "amount": str(figures["cash"])},
            action_url="/secondary-market",
        )
        notify(
            buyer_user, NotificationType.SECONDARY_SALE_BUYER,
            params={"property": listing.property_name, "tokens": units},
            action_url="/installments",
        )

    return {
        "completed": True,
        "tx_hash": tx_hash,
        "block_number": block,
        "explorer_tx": explorer_tx,
        "on_chain": on_chain,
        "plan_id": str(plan.pk),
    }


# --------------------------------------------------------------------------- #
# Part of an installment plan (apps/installments/split.py): the seller offers some of the
# plan's units, a buyer takes any number of them and gets a plan of their own for those units;
# what is not bought stays listed. Same lock order as the whole position.
# --------------------------------------------------------------------------- #
def create_part_listing(*, user, plan_id, units, price_per_unit=None) -> SecondaryMarketListing:
    """Offer `units` of the caller's ACTIVE plan at `price_per_unit` (default: today's price)."""
    from apps.installments.models import InstallmentPayment, InstallmentPlan
    from apps.installments.position import plan_investment
    from apps.installments.split import check_part, part_figures

    with transaction.atomic():
        list(InstallmentPayment.objects.select_for_update().filter(plan_id=plan_id).order_by("sequence"))
        plan = InstallmentPlan.objects.select_for_update().filter(pk=plan_id, investor=user).first()
        if plan is None:
            raise ValidationError({"plan_id": "Installment plan not found."})
        if SecondaryMarketListing.objects.filter(
            plan=plan, status=SecondaryMarketListing.Status.LISTED
        ).exists():
            raise ValidationError({
                "code": "already_listed",
                "detail": "This plan already has an open listing. Cancel it to list again.",
            })
        inv = plan_investment(plan)
        check_part(plan, units, inv=inv)
        units = int(units)
        slug = plan.property.slug
        price = Decimal(str(price_per_unit)) if price_per_unit else _current_price(slug)
        if price <= 0:
            raise ValidationError({"price_per_unit": "Enter a price above 0."})
        figures = part_figures(plan, units, price, inv=inv)
        if figures["cash"] <= 0:
            floor = (figures["remaining_principal"] / units).quantize(Decimal("0.01"))
            raise ValidationError({
                "code": "below_remaining",
                "price_per_unit": (
                    f"The price must cover the remaining installments: above ${floor} per unit."
                ),
            })
        symbol = (
            OwnershipToken.objects.filter(wallet__user=user, property_id=slug)
            .values_list("token_symbol", flat=True).first()
        ) or inv.token_symbol
        return SecondaryMarketListing.objects.create(
            seller=user,
            seller_type=_party_type(user),
            property_id=slug,
            property_name=plan.property.name,
            token_symbol=symbol,
            token_amount=units,
            unit_price=figures["price_per_unit"],
            total_value=figures["cash"],
            platform_fee_percent=figures["fee_percent"],
            platform_fee_amount=figures["fee"],
            **_plan_seller_terms(figures["cash"], units),
            plan=plan,
            plan_part=True,
            position_value=figures["position_value"],
            paid_principal=figures["paid_principal"],
            assumed_principal=figures["remaining_principal"],
            status=SecondaryMarketListing.Status.LISTED,
        )


def _part_units(listing, units) -> int:
    try:
        units = int(units)
    except (TypeError, ValueError):
        units = 0
    if units < 1:
        raise ValidationError({"code": "min_one_unit", "detail": "Choose at least 1 unit."})
    if units > int(listing.token_amount):
        raise ValidationError({
            "code": "exceeds_listed",
            "detail": f"Only {listing.token_amount} unit(s) are offered.",
        })
    return units


def quote_plan_part(*, listing_id, units) -> dict:
    """What a buyer of `units` of an open part listing pays now and continues to pay."""
    from apps.installments.split import part_figures

    listing = (
        SecondaryMarketListing.objects.select_related("plan")
        .filter(pk=listing_id, plan_part=True, status=SecondaryMarketListing.Status.LISTED)
        .first()
    )
    if listing is None:
        raise ListingUnavailableError()
    units = _part_units(listing, units)
    f = part_figures(listing.plan, units, listing.unit_price)
    return {
        "listing_id": str(listing.pk),
        "units": units,
        "units_offered": int(listing.token_amount),
        "price_per_unit": f["price_per_unit"],
        "position_value": f["position_value"],
        "paid_principal": f["paid_principal"],
        "assumed_principal": f["remaining_principal"],
        "cash": f["cash"],
        "fee_percent": f["fee_percent"],
        "fee": f["fee"],
        "buyer_total": f["buyer_total"],
        "remaining_charge": f["remaining_charge"],
        "frequency": listing.plan.frequency,
        "schedule": f["schedule"],
    }


def buy_plan_part(*, buyer_user, listing_id, units, expected_cash=None, expected_fee=None) -> dict:
    """
    Buy `units` of an open part listing, atomically: the buyer pays the cash for those units'
    paid share + the resale fee, the units move to the buyer, and the plan is split — the buyer
    continues their share of every remaining installment on its own plan. The buyer confirms
    the cash and fee they saw (POSITION_CHANGED if they moved). The rest stays listed.
    """
    import uuid
    from types import SimpleNamespace

    from apps.installments.position import plan_investment
    from apps.installments.split import check_part, part_figures, split_plan
    from apps.lp import accounting as lp_accounting

    with transaction.atomic():
        plan = _lock_plan_of(listing_id)
        listing = SecondaryMarketListing.objects.select_for_update().filter(pk=listing_id).first()
        if listing is None or plan is None or not listing.plan_part:
            raise ListingUnavailableError(detail="Listing not found.")
        if listing.status != SecondaryMarketListing.Status.LISTED:
            raise ListingUnavailableError()
        if buyer_user == listing.seller:
            raise ValidationError({"listing": "You cannot buy your own listing."})
        if plan.investor_id != listing.seller_id:
            raise ListingUnavailableError(detail="This plan is no longer available.")
        units = _part_units(listing, units)
        inv = plan_investment(plan)
        try:
            check_part(plan, units, inv=inv, exclude_secondary=listing.pk)
        except ValidationError as exc:
            code = (exc.detail or {}).get("code") if isinstance(exc.detail, dict) else None
            if code == "overdue_installments":
                raise ListingUnavailableError(
                    detail="This plan has an overdue installment; it can be bought once the seller pays it."
                )
            raise ListingUnavailableError(detail="This plan is no longer available.")

        figures = part_figures(plan, units, listing.unit_price, inv=inv)
        if expected_cash is None or expected_fee is None:
            raise ValidationError({
                "expected_cash": "Confirm the amount shown (expected_cash and expected_fee).",
            })
        if (
            Decimal(str(expected_cash)).quantize(Decimal("0.01")) != figures["cash"]
            or Decimal(str(expected_fee)).quantize(Decimal("0.01")) != figures["fee"]
        ):
            raise PositionChangedError(figures)
        if figures["cash"] <= 0:
            raise ListingUnavailableError(detail="This plan is no longer available.")

        seller_wallet = UserWallet.objects.filter(user=listing.seller).first()
        buyer_wallet, _created = get_or_create_custodial_wallet(buyer_user)
        if seller_wallet is None:
            raise ListingUnavailableError(detail="Seller wallet missing.")

        # D5: every money entry and the chain record point at the DEAL itself — the listing when
        # the whole of it sells, otherwise the completed record created for this part below.
        full = units == int(listing.token_amount)
        fill_id = uuid.uuid4()
        deal_id = listing.pk if full else fill_id
        entries = []

        # Money, balances locked in user-id order: the buyer pays cash + fee; the seller gets the
        # cash (to the LP balance for LP units, apps/lp/accounting.py, the rest to the wallet).
        def _debit():
            try:
                bal = debit_user_balance(
                    buyer_user, figures["buyer_total"], source="secondary_market_purchase",
                    reference=str(deal_id),
                    memo=f"Buy {units} {listing.token_symbol} of an installment plan",
                )
            except InsufficientBalance:
                raise InsufficientBalanceError()
            entries.append(getattr(bal, "_last_entry", None))

        from . import fees

        new_terms = listing.fee_payer == SecondaryMarketListing.FeePayer.BOTH
        lp_units = (
            min(units, lp_accounting.lp_units_held(listing.seller, listing.property_id))
            if new_terms else 0
        )
        split = fees.plan_sale(figures["cash"], units, lp_units)
        seller_fee = split["seller_fee"] if new_terms else Decimal("0")
        lp_share = split["lp_share"] if new_terms else Decimal("0")

        def _credit():
            # LP units at their full value to the LP balance (+ the LP's share of the buyer's
            # fee); the seller's own units to the wallet less the seller's fee.
            to_wallet = lp_accounting.book_sale(
                seller=listing.seller, property_slug=listing.property_id, units=units,
                proceeds=figures["cash"], market="secondary",
                reference=f"secondary listing {deal_id}",
                source=("secondary_market.secondarymarketlisting", str(deal_id)),
            ) if not new_terms else Decimal("0")
            if new_terms:
                if lp_units:
                    lp_accounting.book_sale(
                        seller=listing.seller, property_slug=listing.property_id, units=lp_units,
                        proceeds=split["lp_value"], market="secondary",
                        reference=f"secondary listing {deal_id}",
                        source=("secondary_market.secondarymarketlisting", str(deal_id)),
                    )
                    lp_accounting.book_fee_share(
                        user=listing.seller, amount=lp_share,
                        note=f"Share of the buyer's fee on {lp_units} {listing.token_symbol} "
                             f"(secondary listing {deal_id})",
                        source=("secondary_market.secondarymarketlisting", str(deal_id)),
                    )
                to_wallet = split["total"] - split["lp_value"] - seller_fee
            if to_wallet > 0:
                bal = credit_user_balance(
                    listing.seller, to_wallet, source="secondary_market_sale",
                    reference=str(deal_id),
                    memo=f"Sale of {units} {listing.token_symbol} of an installment plan",
                )
                entries.append(getattr(bal, "_last_entry", None))

        for step in sorted([(str(buyer_user.pk), _debit), (str(listing.seller_id), _credit)]):
            step[1]()

        tx_hash, block, chain_id, explorer_tx, on_chain = _transfer(
            SimpleNamespace(pk=fill_id, property_id=listing.property_id),
            seller_wallet, buyer_wallet, units,
        )
        new_plan = split_plan(
            plan, units, buyer_user, inv=inv, acquired_price=listing.unit_price,
            cost_source="secondary_market",
        )

        now = timezone.now()
        sale = dict(
            buyer=buyer_user, buyer_type=_party_type(buyer_user), purchased_at=now,
            completed_at=now, settlement_tx_hash=tx_hash, total_value=figures["cash"],
            net_amount=figures["cash"] - seller_fee, platform_fee_percent=figures["fee_percent"],
            seller_fee_percent=split["seller_fee_percent"] if new_terms else 0,
            seller_fee_amount=seller_fee, lp_units=lp_units, lp_fee_share_amount=lp_share,
            platform_fee_amount=figures["fee"], position_value=figures["position_value"],
            paid_principal=figures["paid_principal"],
            assumed_principal=figures["remaining_principal"],
            seller_units_after=units_held(listing.seller_id, listing.property_id),   # D14
        )
        if full:
            deal = listing
            for k, v in sale.items():
                setattr(listing, k, v)
            listing.status = SecondaryMarketListing.Status.COMPLETED
            listing.save()
        else:
            # The sale is its own completed record; the listing keeps offering the rest.
            deal = SecondaryMarketListing.objects.create(
                id=fill_id, seller=listing.seller, seller_type=listing.seller_type,
                property_id=listing.property_id, property_name=listing.property_name,
                token_symbol=listing.token_symbol, token_amount=units,
                unit_price=listing.unit_price, fee_payer=listing.fee_payer, plan=plan,
                plan_part=True, status=SecondaryMarketListing.Status.COMPLETED,
                listed_at=listing.listed_at, notes=f"Part of listing {listing.pk}",
                offered_units=int(listing.token_amount), **sale,
            )
            listing.token_amount = int(listing.token_amount) - units
            listing.save(update_fields=["token_amount", "updated_at"])
            listing.plan = plan
            refresh_position_listing(listing)

        if not full:
            # The part's record exists only now: point its money entries at it.
            from apps.control.ledger import attach

            for entry in filter(None, entries):
                attach(entry, deal)

        from apps.wallets.chain_log import log_transfer

        log_transfer(seller_wallet, buyer_wallet, tx_hash=tx_hash, block=block, chain_id=chain_id,
                     amount=figures["cash"], symbol=listing.token_symbol, units=int(units),
                     property_slug=listing.property_id, source=deal)
        lp_accounting.sync_listed(listing.seller, listing.property_id)

        notify(
            listing.seller, NotificationType.SECONDARY_SALE_SELLER,
            params={"property": listing.property_name, "tokens": units,
                    "amount": str(figures["cash"])},
            action_url="/installments",
        )
        notify(
            buyer_user, NotificationType.SECONDARY_SALE_BUYER,
            params={"property": listing.property_name, "tokens": units},
            action_url="/installments",
        )

    return {
        "completed": True,
        "tx_hash": tx_hash,
        "block_number": block,
        "explorer_tx": explorer_tx,
        "on_chain": on_chain,
        "plan_id": str(new_plan.pk),
        "units": units,
    }


def listings_for(user):
    """(my_listings, market_listings) — market = others' listed inventory."""
    mine = SecondaryMarketListing.objects.filter(seller=user)
    market = SecondaryMarketListing.objects.filter(
        status=SecondaryMarketListing.Status.LISTED
    ).exclude(seller=user)
    return mine, market
