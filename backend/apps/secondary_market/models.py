"""
Investor PEER secondary market — Phase 6 Wave 3 (SPEC §3.9; SECONDARY_MARKET_SURFACE.md).

One-shot "buy-now" listings, investor↔investor: a KYC-approved seller lists ownership
tokens at a price; another KYC-approved investor buys the whole listing. Settles via
the internal balance (UserBalance) + a REAL on-chain token transfer seller→buyer,
reusing the LP-market foundation (escrow via OwnershipToken.locked_amount, the
apps.chain transfer, UserBalance debit/credit). This is NOT the bid/ask order book —
that remains a deferred, separately-scoped wave.

Fields mirror the real `secondary_market_listings` schema (§3.9) + the frontend
shapes. `seller_type`/`buyer_type` ∈ investor|lp (an LP may resell here too, via the
LPMarket resale bridge).
"""
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class SecondaryMarketListing(models.Model):
    class Status(models.TextChoices):
        LISTED = "listed", _("Listed")
        PENDING = "pending", _("Pending")
        COMPLETED = "completed", _("Completed")
        CANCELLED = "cancelled", _("Cancelled")
        EXPIRED = "expired", _("Expired")

    class PartyType(models.TextChoices):
        INVESTOR = "investor", _("Investor")
        LP = "lp", _("Liquidity Provider")

    class FeePayer(models.TextChoices):
        # Off-plan decision 5: the BUYER pays the resale fee on top and the seller receives
        # the full price. Listings made before that rule keep the seller-paid fee they were
        # listed with (history stays true).
        BUYER = "buyer", _("Buyer")
        SELLER = "seller", _("Seller")
        # The 2026-11 fee schedule (apps/secondary_market/fees.py): the buyer pays its fee on
        # top (platform_fee_*), the seller pays its own fee out of the price (seller_fee_*),
        # and on an LP's LP-market units the LP gets a share of the buyer's fee.
        BOTH = "both", _("Buyer and seller")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="secondary_market_listings",
    )
    seller_type = models.CharField(
        max_length=12, choices=PartyType.choices, default=PartyType.INVESTOR
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="secondary_market_purchases",
    )
    buyer_type = models.CharField(
        max_length=12, choices=PartyType.choices, blank=True, default=""
    )

    property_id = models.CharField(max_length=64, db_index=True)  # Property.slug
    property_name = models.CharField(max_length=200)
    token_symbol = models.CharField(max_length=16)
    token_amount = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=16, decimal_places=2, default=100)
    total_value = models.DecimalField(max_digits=18, decimal_places=2)
    platform_fee_percent = models.DecimalField(max_digits=6, decimal_places=3, default=0.5)
    platform_fee_amount = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    net_amount = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    fee_payer = models.CharField(
        max_length=8, choices=FeePayer.choices, default=FeePayer.BUYER
    )
    # fee_payer "both": the seller's fee (out of the price; net_amount = total − it), how many
    # of the units were the seller's LP units, and the LP's share of the buyer's fee on them.
    seller_fee_percent = models.DecimalField(max_digits=6, decimal_places=3, default=0)
    seller_fee_amount = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    lp_units = models.PositiveIntegerField(default=0)
    lp_fee_share_amount = models.DecimalField(max_digits=18, decimal_places=2, default=0)

    # Off-plan §6 — POSITION listing: a whole active installment plan is sold as one
    # position and the buyer takes over the remaining installments. token_amount = all the
    # plan's units, unit_price = the seller's price per unit, total_value = the cash the
    # seller receives (units × price − remaining principal). Figures are kept current while
    # the listing is open (an installment paid meanwhile raises the seller's cash).
    plan = models.ForeignKey(
        "installments.InstallmentPlan", on_delete=models.PROTECT, null=True, blank=True,
        related_name="position_listings",
    )
    position_value = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    paid_principal = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    assumed_principal = models.DecimalField(
        max_digits=18, decimal_places=2, null=True, blank=True
    )
    # Partial plan listing (apps/installments/split.py): token_amount units of the plan are
    # offered, a buyer takes any number of them (≥ 1) and gets their share of the plan; what is
    # left stays listed. Holds no escrow (the plan's units can't be sold one by one anyway); the
    # figures above are for all the units still offered. A completed partial sale is recorded
    # as its own completed row (plan_part=True, token_amount = the units bought).
    plan_part = models.BooleanField(default=False)
    # Control Center D14 — frozen at the time, not read back later:
    # the units first offered on this listing (a partial plan sale's own record: the units the
    # listing offered just before that sale) and the units of the property the seller still held
    # right after the sale settled.
    offered_units = models.PositiveIntegerField(null=True, blank=True)
    seller_units_after = models.PositiveIntegerField(null=True, blank=True)

    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.LISTED, db_index=True
    )
    settlement_tx_hash = models.CharField(max_length=66, blank=True, default="")

    listed_at = models.DateTimeField(default=timezone.now)
    purchased_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    notes = models.CharField(max_length=500, blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "secondary_market_listings"
        verbose_name = _("secondary market listing")
        verbose_name_plural = _("secondary market listings")
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["plan"], condition=models.Q(status="listed"),
                name="uniq_listed_position_per_plan",
            )
        ]

    def save(self, *args, **kwargs):
        if self._state.adding and self.offered_units is None:
            self.offered_units = self.token_amount   # D14: what was first offered
        super().save(*args, **kwargs)

    @property
    def is_position(self) -> bool:
        return self.plan_id is not None

    @property
    def buyer_fee(self):
        return self.platform_fee_amount if self.fee_payer in (self.FeePayer.BUYER, self.FeePayer.BOTH) else 0

    @property
    def buyer_total(self):
        """What the buyer pays: the price, plus the resale fee when the buyer carries it."""
        return self.total_value + self.buyer_fee

    def __str__(self):
        return f"{self.token_amount} {self.token_symbol} [{self.status}] by {self.seller_id}"
