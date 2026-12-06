"""
Broker onboarding domain — Phase 12 Wave A (BROKER_SURFACE.md §1/§4 + the verification
analysis). The broker is a REFERRAL-COMMISSION agent (a MONEY-earning role), but THIS
wave builds ONLY verification + referral attribution — NO commission/money is computed or
credited here (that is Wave B).

HYBRID verification (the locked decision):
  * IDENTITY is verified by the EXISTING investor personal-KYC path (apps/kyc.UserKYC —
    role-agnostic — flowing through the shared Sumsub webhook's investor FALLBACK
    resolver). The broker submits personal KYC at the investor level; we do NOT add a 6th
    KYB webhook resolver and do NOT extend the webhook (broker is personal KYC, not
    business KYB).
  * LICENSE + broker data live here on `BrokerProfile`. The broker uploads a professional
    licence document; an ADMIN reviews + approves it (Sumsub does not verify licences).

ACTIVATION HINGE (services.approve_license): the admin approves the licence ONLY when the
broker's UserKYC is already approved; that approval flips `Profile.role_status` → ACTIVE
(when role == broker). This is the sanctioned admin step — it mirrors the owner-publish /
partner directory-approval pattern, layered on personal KYC instead of business KYB.

REFERRAL ATTRIBUTION: each broker owns a unique `referral_code` → a link `/ref/<code>`. An
investor who registers via that link is PERMANENTLY linked to the broker via
`core.Profile.referred_by_broker` (set ONCE at registration, never reassigned — first
broker wins). That durable link is what Wave B's commission will read.
"""
import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.private_media import PrivateUpload


class BrokerStatus(models.TextChoices):
    # The broker's overall approval state, driven by the LICENCE-approval hinge (the
    # admin can only approve once UserKYC identity is already approved). Mirrors
    # OwnerStatus' shape so the admin/permission patterns are identical.
    PENDING = "pending", _("Pending")
    APPROVED = "approved", _("Approved")
    REJECTED = "rejected", _("Rejected")
    SUSPENDED = "suspended", _("Suspended")


def generate_referral_code() -> str:
    """
    A unique, human-shareable referral code (the mock's `BROKER123` form). Uppercase
    `BRK` + 6 hex chars from a uuid4. Loops until unique (collisions are vanishingly
    unlikely but we guarantee it).
    """
    while True:
        code = "BRK" + uuid.uuid4().hex[:6].upper()
        if not BrokerProfile.objects.filter(referral_code=code).exists():
            return code


class BrokerProfile(models.Model):
    """
    A broker's licence-verification profile + referral identity (Phase 12 Wave A).

    OneToOne with the user (related_name="broker_profile") so the gate resolves
    `request.user.broker_profile` (core.permissions.HasActivatedBroker) and one-broker-
    per-user holds at the DB level. IDENTITY is NOT stored here — it lives on the shared
    `UserKYC` record (related_name="kyc"); this profile carries only the licence, the
    referral code, and (defined-but-unused-this-wave) commission accumulators.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="broker_profile",
    )

    # Contact / application (the broker applies with their contact details).
    contact_name = models.CharField(max_length=255)
    email = models.EmailField()
    phone = models.CharField(max_length=40, blank=True, null=True)

    status = models.CharField(
        max_length=12, choices=BrokerStatus.choices, default=BrokerStatus.PENDING,
        db_index=True,
    )
    applied_at = models.DateTimeField(default=timezone.now)
    approved_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)

    # --- Professional licence (admin-reviewed; the sanctioned hinge) ---------- #
    license_number = models.CharField(max_length=120, blank=True, null=True)
    license_authority = models.CharField(max_length=255, blank=True, null=True)
    license_expiry = models.DateField(null=True, blank=True)
    license_document = models.FileField(
        upload_to=PrivateUpload("broker_licenses"), null=True, blank=True
    )
    license_submitted_at = models.DateTimeField(null=True, blank=True)
    license_reviewed_at = models.DateTimeField(null=True, blank=True)
    review_notes = models.CharField(max_length=500, blank=True, null=True)

    # --- Referral identity ---------------------------------------------------- #
    # Unique, auto-generated on first save. The basis of `/ref/<code>` attribution.
    referral_code = models.CharField(
        max_length=16, unique=True, blank=True, db_index=True
    )

    # --- Commission accumulators (Wave B) ------------------------------------- #
    # DEFINED now so the schema is stable, but NEVER written this wave — Wave A is
    # verification + attribution only (locked decision #5). Wave B credits commission
    # (default 5%, PLATFORM-borne, on a referred investor's completed primary sale, at
    # the mint/settlement point, idempotent, via UserBalance/Withdrawal).
    commission_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("1.5"),
        help_text="Fallback commission % — used only for a property with no rate of its own. Default 1.5%.",
    )
    total_commission_earned = models.DecimalField(
        max_digits=18, decimal_places=2, default=0
    )
    pending_commission = models.DecimalField(
        max_digits=18, decimal_places=2, default=0
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "broker_profiles"
        verbose_name = _("broker profile")
        verbose_name_plural = _("broker profiles")
        ordering = ("-created_at",)

    def __str__(self):
        return f"Broker[{self.status}] {self.user_id}"

    def save(self, *args, **kwargs):
        # Auto-assign a unique referral code on first save (idempotent thereafter).
        if not self.referral_code:
            self.referral_code = generate_referral_code()
        super().save(*args, **kwargs)

    @property
    def is_approved(self) -> bool:
        return self.status == BrokerStatus.APPROVED

    @property
    def referral_link(self) -> str:
        """Relative share path; the frontend prepends the origin (`/ref/<code>`)."""
        return f"/ref/{self.referral_code}"

    # --- state transitions (the only places status changes) ------------------ #
    def mark_license_submitted(self):
        """Record licence submission (a resubmission after a rejection goes back to review)."""
        if self.status == BrokerStatus.REJECTED:
            self.status = BrokerStatus.PENDING
        self.license_submitted_at = timezone.now()

    def mark_approved(self):
        """Licence approved by the admin (gated on KYC). Idempotent."""
        self.status = BrokerStatus.APPROVED
        self.approved_at = self.approved_at or timezone.now()
        self.license_reviewed_at = timezone.now()
        self.review_notes = None

    def mark_rejected(self, *, notes: str = ""):
        """Licence rejected by the admin."""
        self.status = BrokerStatus.REJECTED
        self.rejected_at = timezone.now()
        self.license_reviewed_at = timezone.now()
        self.review_notes = (notes or "")[:500]


class BrokerCommission(models.Model):
    """
    A STRUCTURED, append-only commission record — the queryable source of truth for a
    broker's earnings (the ownership_ledger / fee_rate-stamp philosophy). One row per
    money-moving commission credit.

    The actual MONEY still moves via the `BalanceTransaction` (unchanged); this row mirrors
    it with the business facts and — critically — STAMPS `rate_applied`, the per-property
    rate resolved AT CONVERSION (Property.broker_commission_rate, else the broker's own
    rate). A later rate change never rewrites these rows.

    IDEMPOTENCY is tied to the money row: `balance_transaction` is OneToOne, so there is
    exactly one BrokerCommission per commission BalanceTransaction. (NOT unique on
    (broker, investment) — one investment can earn more than one commission credit across
    a down-payment + later installments, each its own BalanceTransaction.)

    `rate_applied` is NULLABLE only for BACKFILLED legacy rows whose rate couldn't be parsed
    from the historical memo (`is_legacy=True`) — displayed as "—"/legacy, NEVER as 0%.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    broker = models.ForeignKey(
        BrokerProfile, on_delete=models.CASCADE, related_name="commissions"
    )
    # The referred investor's investment that earned this commission (denormalized slug +
    # name so the ledger reads without re-joining a possibly-deleted property/investment).
    investment = models.ForeignKey(
        "investments.Investment", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="broker_commissions",
    )
    property_slug = models.CharField(max_length=64, blank=True, default="")
    property_name = models.CharField(max_length=200, blank=True, default="")
    # The investor's paid amount this tranche (the commission base) + the stamped rate + the
    # resulting commission. Decimal throughout; the row is never updated after creation.
    gross = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    rate_applied = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True,
        help_text="The commission % stamped at conversion. Null = legacy row (rate not recorded).",
    )
    commission = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    # The money-moving ledger entry. OneToOne = the idempotency anchor (one commission record
    # per credited BalanceTransaction). SET_NULL keeps the record if the tx is ever purged.
    balance_transaction = models.OneToOneField(
        "wallets.BalanceTransaction", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="broker_commission",
    )
    is_legacy = models.BooleanField(
        default=False,
        help_text="True for backfilled rows reconstructed from a pre-existing BalanceTransaction.",
    )
    # --- DF-08 commission lifecycle: accrued → approved → paid. The money is still credited
    # at accrual (unchanged broker experience); approval is a staff control and "paid" is the
    # broker payout that settled it (FIFO against the broker's completed withdrawals, or set
    # by finance with the payout reference).
    status = models.CharField(
        max_length=10, default="accrued", db_index=True,
        choices=[("accrued", "Accrued"), ("approved", "Approved"), ("paid", "Paid")],
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        "core.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    paid_amount = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    payout_reference = models.CharField(max_length=120, blank=True, default="")
    paid_via_withdrawal = models.ForeignKey(
        "wallets.Withdrawal", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "broker_commissions"
        verbose_name = _("broker commission")
        verbose_name_plural = _("broker commissions")
        ordering = ("-created_at",)

    def __str__(self):
        rate = "—" if self.rate_applied is None else f"{self.rate_applied}%"
        return f"BrokerCommission {self.commission} ({rate}) → {self.broker_id}"


class BrokerLead(models.Model):
    """A referral the broker makes by hand (client review §20).

    client   — a person the broker invites: they get an email with the broker's link;
               invited → joined (they signed up through it) | cancelled.
    property — a property / project the broker brings, with its owner's details. Listing needs
               the owner's authorization: a signed authorization the broker uploads, or the
               owner's own confirmation through an emailed link. The broker may register the
               property first and complete the authorization later.
               awaiting_authorization → under_review → contacted → listed | declined
               (withdrawn by the broker before it is listed).
    """

    class Kind(models.TextChoices):
        CLIENT = "client", _("Client")
        PROPERTY = "property", _("Property")

    class Status(models.TextChoices):
        INVITED = "invited", _("Invited")
        JOINED = "joined", _("Joined")
        CANCELLED = "cancelled", _("Cancelled")
        AWAITING_AUTHORIZATION = "awaiting_authorization", _("Awaiting owner authorization")
        UNDER_REVIEW = "under_review", _("Under review")
        CONTACTED = "contacted", _("Owner contacted")
        LISTED = "listed", _("Listed")
        DECLINED = "declined", _("Not listed")
        WITHDRAWN = "withdrawn", _("Withdrawn")

    class Authorization(models.TextChoices):
        NONE = "none", _("Not yet")
        REQUESTED = "requested", _("Sent to the owner")
        UPLOADED = "uploaded", _("Signed authorization uploaded")
        CONFIRMED = "confirmed", _("Confirmed by the owner")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    broker = models.ForeignKey(BrokerProfile, on_delete=models.CASCADE, related_name="leads")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    status = models.CharField(max_length=24, choices=Status.choices, db_index=True)
    # client: the person · property: the title, with the OWNER's contact in email / phone
    name = models.CharField(max_length=200)
    email = models.EmailField(blank=True, default="")
    phone = models.CharField(max_length=40, blank=True, default="")
    details = models.JSONField(default=dict, blank=True)
    authorization = models.CharField(max_length=12, choices=Authorization.choices, default=Authorization.NONE)
    auth_token = models.CharField(max_length=64, blank=True, default="", db_index=True)
    auth_requested_at = models.DateTimeField(null=True, blank=True)
    auth_confirmed_at = models.DateTimeField(null=True, blank=True)
    auth_confirmed_name = models.CharField(max_length=200, blank=True, default="")
    auth_confirmed_ip = models.GenericIPAddressField(null=True, blank=True)
    property = models.ForeignKey(
        "properties.Property", null=True, blank=True, on_delete=models.SET_NULL, related_name="broker_leads",
    )
    admin_note = models.TextField(blank=True, default="")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = _("broker referral")
        verbose_name_plural = _("broker referrals")

    def __str__(self):
        return f"{self.get_kind_display()}: {self.name}"

    def is_authorized(self) -> bool:
        return self.authorization in (self.Authorization.UPLOADED, self.Authorization.CONFIRMED)


class BrokerLeadDocument(models.Model):
    """A file attached to a property referral (deed, brochure, valuation …) or the owner's
    signed authorization. Private: the broker downloads through the API, staff in the admin."""

    class Kind(models.TextChoices):
        DOCUMENT = "document", _("Document")
        AUTHORIZATION = "authorization", _("Owner authorization")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    lead = models.ForeignKey(BrokerLead, on_delete=models.CASCADE, related_name="documents")
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.DOCUMENT)
    file = models.FileField(upload_to=PrivateUpload("broker_leads"))
    original_name = models.CharField(max_length=255, blank=True, default="")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("uploaded_at",)

    def __str__(self):
        return self.original_name or str(self.id)
