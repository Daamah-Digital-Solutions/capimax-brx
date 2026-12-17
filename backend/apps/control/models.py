"""
Control Center — data foundation models (docs/control-center/ARCHITECTURE.md).

Everything the Control Center adds that has no natural home in an existing app lives here:
roles & permissions (DF-15), audit (DF-14), maker-checker approvals (DF-15), background jobs
(DF-19), projects (DF-02), the platform ledger (DF-04), platform bank accounts (DF-05),
payment-gateway events (DF-06), FX rates (DF-07), rent periods (DF-09), the document archive
(DF-13), snapshots (DF-16), reconciliation results & exceptions (DF-17), the data dictionary
(DF-20), saved report templates / schedules / approved-report archive (M13/M14) and funding
packs (M16).
"""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.private_media import PrivateUpload

USER = settings.AUTH_USER_MODEL


# --------------------------------------------------------------------------- #
# DF-15 — roles, permission matrix, assignments
# --------------------------------------------------------------------------- #
class Access(models.TextChoices):
    FULL = "full", _("Full")
    VIEW = "view", _("View")
    MASKED = "masked", _("Masked")
    NONE = "none", _("No access")


# The 7 capability columns of the proposal's roles table (§08), in order.
CAPABILITIES = (
    "numbers",       # numbers & reports
    "personal",      # personal data
    "id_documents",  # identity documents
    "bank",          # full bank data
    "edit",          # editing
    "approve",       # approval
    "export",        # export
)


class StaffRole(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.SlugField(max_length=40, unique=True)
    name_en = models.CharField(max_length=80)
    name_ar = models.CharField(max_length=80)
    description_en = models.CharField(max_length=255, blank=True, default="")
    description_ar = models.CharField(max_length=255, blank=True, default="")
    # {"numbers": "full", "personal": "view", ...} — every key of CAPABILITIES.
    permissions = models.JSONField(default=dict)
    # The registers' own matrix (apps/registers/access.py): {"expenses": ["view", "edit"], …}.
    # Empty → the defaults of the role's code.
    register_permissions = models.JSONField(default=dict, blank=True)
    # Built-in roles from the proposal can be edited but not deleted.
    is_builtin = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-is_builtin", "created_at")

    def __str__(self):
        return self.name_en

    def level(self, capability: str) -> str:
        return (self.permissions or {}).get(capability, Access.NONE)


class StaffRoleAssignment(models.Model):
    """One active Control Center role per staff user."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(USER, on_delete=models.CASCADE, related_name="control_role")
    role = models.ForeignKey(StaffRole, on_delete=models.PROTECT, related_name="assignments")
    is_active = models.BooleanField(default=True)
    assigned_by = models.ForeignKey(
        USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        # the audit trail's description: who holds which role, never two bare ids (M15-C3)
        user = getattr(self.user, "email", "") or str(self.user_id)
        return f"{user} → {self.role.code if self.role_id else ''}"


# --------------------------------------------------------------------------- #
# DF-14 — comprehensive audit log
# --------------------------------------------------------------------------- #
class AuditLogQuerySet(models.QuerySet):
    """B16: no bulk change or removal of audit entries (see AuditLog.save / delete)."""

    def update(self, **kwargs):
        raise PermissionError("Audit entries cannot be changed.")

    def delete(self):
        raise PermissionError("Audit entries cannot be deleted.")


class AuditLog(models.Model):
    objects = AuditLogQuerySet.as_manager()

    class Action(models.TextChoices):
        CREATE = "create", _("Created")
        UPDATE = "update", _("Updated")
        DELETE = "delete", _("Deleted")
        APPROVE = "approve", _("Approved")
        REJECT = "reject", _("Rejected")
        REQUEST = "request", _("Requested approval")
        EXECUTE = "execute", _("Execution failed")   # an approved request whose execution failed
        VIEW_DOCUMENT = "view_document", _("Viewed document")
        DOWNLOAD_DOCUMENT = "download_document", _("Downloaded document")
        VIEW_SENSITIVE = "view_sensitive", _("Viewed sensitive data")
        EXPORT = "export", _("Exported")
        LOGIN = "login", _("Signed in")

    id = models.BigAutoField(primary_key=True)
    at = models.DateTimeField(auto_now_add=True, db_index=True)
    actor = models.ForeignKey(
        USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    actor_label = models.CharField(max_length=254, blank=True, default="")  # kept if user deleted
    actor_role = models.CharField(max_length=40, blank=True, default="")
    action = models.CharField(max_length=24, choices=Action.choices, db_index=True)
    # The record touched — model label ("wallets.withdrawal") + pk + public ref.
    target_type = models.CharField(max_length=80, blank=True, default="", db_index=True)
    target_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    target_ref = models.CharField(max_length=40, blank=True, default="", db_index=True)
    target_label = models.CharField(max_length=255, blank=True, default="")
    # {"field": {"before": x, "after": y}} for updates; full values for create/delete.
    changes = models.JSONField(default=dict, blank=True)
    meta = models.JSONField(default=dict, blank=True)  # export filters, document kind, approval id…
    source = models.CharField(max_length=20, blank=True, default="")  # control | admin | api | system
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ("-at", "-id")
        indexes = [models.Index(fields=["target_type", "target_id", "-at"])]

    def __str__(self):
        return f"{self.at:%Y-%m-%d %H:%M} {self.actor_label} {self.action} {self.target_type}:{self.target_id}"

    # B16: append-only. A written entry is never changed or removed — here, in the queryset
    # (AuditLogQuerySet) and in the database (trigger in migration 0009). The one exception the
    # database allows is the actor link set to NULL when that user account is deleted
    # (actor_label keeps who it was).
    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionError("Audit entries cannot be changed.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Audit entries cannot be deleted.")


# --------------------------------------------------------------------------- #
# DF-15 — maker-checker approvals
# --------------------------------------------------------------------------- #
class ApprovalRequest(models.Model):
    class Kind(models.TextChoices):
        MANUAL_SETTLEMENT = "manual_settlement", _("Manual settlement")
        BALANCE_ADJUSTMENT = "balance_adjustment", _("Balance adjustment")
        DISTRIBUTION = "distribution", _("Distribution approval")
        COMMISSION_PAYOUT = "commission_payout", _("Commission approval")

    class Status(models.TextChoices):
        PENDING = "pending", _("Pending approval")
        APPROVED = "approved", _("Approved & executed")
        REJECTED = "rejected", _("Rejected")
        FAILED = "failed", _("Approved — execution failed")
        CANCELLED = "cancelled", _("Cancelled by maker")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=32, choices=Kind.choices, db_index=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    target_type = models.CharField(max_length=80, blank=True, default="")
    target_id = models.CharField(max_length=64, blank=True, default="")
    target_ref = models.CharField(max_length=40, blank=True, default="")
    target_label = models.CharField(max_length=255, blank=True, default="")
    payload = models.JSONField(default=dict)   # what will be executed
    before = models.JSONField(default=dict, blank=True)
    after = models.JSONField(default=dict, blank=True)
    reason = models.TextField()
    maker = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    checker = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    decision_note = models.TextField(blank=True, default="")
    result = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)


# --------------------------------------------------------------------------- #
# DF-19 — background jobs
# --------------------------------------------------------------------------- #
class ControlJob(models.Model):
    class Kind(models.TextChoices):
        EXPORT = "export", _("Export")
        SCHEDULED_REPORT = "scheduled_report", _("Scheduled report")
        SNAPSHOT = "snapshot", _("Snapshot")
        RECONCILIATION = "reconciliation", _("Reconciliation")
        ARCHIVE_DOCUMENTS = "archive_documents", _("Document archiving")
        FUNDING_PACK = "funding_pack", _("Funding pack")
        QUALITY = "quality", _("Data-quality check")

    class Status(models.TextChoices):
        QUEUED = "queued", _("Queued")
        RUNNING = "running", _("Running")
        DONE = "done", _("Ready")
        FAILED = "failed", _("Failed")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=24, choices=Kind.choices, db_index=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED, db_index=True)
    title = models.CharField(max_length=255, blank=True, default="")
    params = models.JSONField(default=dict, blank=True)
    requested_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    progress = models.PositiveSmallIntegerField(default=0)  # 0..100
    file = models.FileField(upload_to=PrivateUpload("control_exports"), blank=True, max_length=255)
    file_name = models.CharField(max_length=200, blank=True, default="")
    row_count = models.PositiveIntegerField(null=True, blank=True)
    result = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True, default="")
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    started_at = models.DateTimeField(null=True, blank=True)
    # Refreshed every minute by the worker while the job runs; a RUNNING job whose heartbeat
    # stopped is the one that is really stuck (its process died) and is retried.
    heartbeat_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)


# --------------------------------------------------------------------------- #
# DF-02 — projects
# --------------------------------------------------------------------------- #
class Project(models.Model):
    class Status(models.TextChoices):
        PLANNING = "planning", _("Planning")
        UNDER_CONSTRUCTION = "under_construction", _("Under construction")
        COMPLETED = "completed", _("Completed")
        OPERATING = "operating", _("Operating")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=160)
    name_ar = models.CharField(max_length=160, blank=True, default="")
    developer = models.ForeignKey(
        "developer.DeveloperProfile", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="projects",
    )
    developer_brand = models.ForeignKey(
        "properties.DeveloperProfile", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="projects", help_text="The public developer card shown to investors.",
    )
    country = models.CharField(max_length=80, blank=True, default="")
    city = models.CharField(max_length=80, blank=True, default="")
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.PLANNING)
    total_value_usd = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    expected_completion = models.DateField(null=True, blank=True)
    completion_percent = models.PositiveSmallIntegerField(default=0)
    notes = models.TextField(blank=True, default="")
    is_test = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class PropertyOwnerLink(models.Model):
    """A real owner account (OwnerProfile) of a property, with its share — replaces free text."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    property = models.ForeignKey("properties.Property", on_delete=models.CASCADE, related_name="owner_links")
    owner = models.ForeignKey("owner.OwnerProfile", on_delete=models.CASCADE, related_name="property_links")
    share_percent = models.DecimalField(max_digits=6, decimal_places=2, default=100)
    role = models.CharField(max_length=40, blank=True, default="owner")
    since = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = (("property", "owner"),)


# --------------------------------------------------------------------------- #
# DF-05 — platform bank accounts
# --------------------------------------------------------------------------- #
class PlatformBankAccount(models.Model):
    class Purpose(models.TextChoices):
        CLIENT_MONEY = "client_money", _("Client money")
        OPERATING = "operating", _("Operating / revenue")
        PAYOUTS = "payouts", _("Payouts")
        GATEWAY = "gateway", _("Payment gateway settlement")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.SlugField(max_length=40, unique=True)
    label = models.CharField(max_length=120)
    legal_entity = models.CharField(max_length=160, blank=True, default="")
    bank_name = models.CharField(max_length=120, blank=True, default="")
    account_holder = models.CharField(max_length=160, blank=True, default="")
    account_number_masked = models.CharField(max_length=40, blank=True, default="")
    iban_masked = models.CharField(max_length=40, blank=True, default="")
    account_number_encrypted = models.TextField(blank=True, default="")
    iban_encrypted = models.TextField(blank=True, default="")
    swift = models.CharField(max_length=20, blank=True, default="")
    country = models.CharField(max_length=80, blank=True, default="")
    currency = models.CharField(max_length=3, default="USD")
    purpose = models.CharField(max_length=20, choices=Purpose.choices, default=Purpose.CLIENT_MONEY)
    is_active = models.BooleanField(default=True)
    is_default_deposit = models.BooleanField(default=False)
    is_default_payout = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("label",)

    def __str__(self):
        return self.label


class BankStatementLine(models.Model):
    """An imported line of a platform bank account statement (bank reconciliation, M09-S6)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(PlatformBankAccount, on_delete=models.CASCADE, related_name="statement_lines")
    booked_on = models.DateField(db_index=True)
    amount = models.DecimalField(max_digits=18, decimal_places=2)  # + incoming, − outgoing
    currency = models.CharField(max_length=3, default="USD")
    reference = models.CharField(max_length=140, blank=True, default="", db_index=True)
    counterparty = models.CharField(max_length=160, blank=True, default="")
    description = models.CharField(max_length=255, blank=True, default="")
    matched_type = models.CharField(max_length=80, blank=True, default="")
    matched_id = models.CharField(max_length=64, blank=True, default="")
    import_batch = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-booked_on",)


# --------------------------------------------------------------------------- #
# DF-06 — payment gateway events
# --------------------------------------------------------------------------- #
class PaymentEvent(models.Model):
    class Provider(models.TextChoices):
        STRIPE = "stripe", "Stripe"
        NOWPAYMENTS = "nowpayments", "NOWPayments"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.CharField(max_length=16, choices=Provider.choices, db_index=True)
    event_id = models.CharField(max_length=120, blank=True, default="", db_index=True)
    event_type = models.CharField(max_length=80, blank=True, default="")
    external_ref = models.CharField(max_length=120, blank=True, default="", db_index=True)  # intent / payment id
    order_ref = models.CharField(max_length=120, blank=True, default="")
    amount = models.DecimalField(max_digits=18, decimal_places=8, null=True, blank=True)
    currency = models.CharField(max_length=12, blank=True, default="")
    status = models.CharField(max_length=40, blank=True, default="")
    signature_valid = models.BooleanField(default=False)
    payment = models.ForeignKey("payments.Payment", on_delete=models.SET_NULL, null=True, blank=True, related_name="events")
    is_duplicate = models.BooleanField(default=False)
    is_reversal = models.BooleanField(default=False)
    handled = models.BooleanField(default=False)
    handling_error = models.CharField(max_length=255, blank=True, default="")
    payload = models.JSONField(default=dict, blank=True)
    received_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-received_at",)


# --------------------------------------------------------------------------- #
# DF-07 — currencies & exchange rates
# --------------------------------------------------------------------------- #
class FxRate(models.Model):
    """Units of the reporting currency (USD) for 1 unit of `currency` on `rate_date`."""

    id = models.BigAutoField(primary_key=True)
    currency = models.CharField(max_length=12, db_index=True)
    rate_date = models.DateField(db_index=True)
    rate_to_usd = models.DecimalField(max_digits=24, decimal_places=10)
    source = models.CharField(max_length=60, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = (("currency", "rate_date"),)
        ordering = ("-rate_date", "currency")


# --------------------------------------------------------------------------- #
# DF-04 — platform ledger (revenue & fees · client money · party payables)
# --------------------------------------------------------------------------- #
class PlatformLedgerEntry(models.Model):
    class Book(models.TextChoices):
        REVENUE = "revenue", _("Platform revenue & fees")
        CLIENT_MONEY = "client_money", _("Client money")
        PAYABLE = "payable", _("Party payables")

    class Category(models.TextChoices):
        PURCHASE_FEE = "purchase_fee", _("Purchase fee")
        INSTALLMENT_FEE = "installment_fee", _("Installment fee")
        SECONDARY_FEE = "secondary_fee", _("Secondary market fee")
        LP_FEE = "lp_fee", _("Liquidity market fee")
        WITHDRAWAL_FEE = "withdrawal_fee", _("Withdrawal fee")
        TRANSFER_FEE = "transfer_fee", _("Transfer / gift fee")
        OTHER_FEE = "other_fee", _("Other fee")
        DEPOSIT = "deposit", _("Client deposit")
        WITHDRAWAL = "withdrawal", _("Client withdrawal")
        PURCHASE = "purchase", _("Purchase consideration")
        # a fee the platform took out of money clients held (their wallet / balance) — it leaves
        # client money as it enters revenue, so the two books never hold the same dollar
        FEE_TO_REVENUE = "fee_to_revenue", _("Fee taken from client money")
        # cash a gateway sent back to the payer after the payment had succeeded (refund)
        GATEWAY_REFUND = "gateway_refund", _("Refunded by the gateway")
        OWNER_PAYABLE = "owner_payable", _("Owner / developer payable")
        BROKER_PAYABLE = "broker_payable", _("Broker commission payable")
        DISTRIBUTION = "distribution", _("Distribution to investors")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    book = models.CharField(max_length=16, choices=Book.choices, db_index=True)
    category = models.CharField(max_length=24, choices=Category.choices, db_index=True)
    amount_usd = models.DecimalField(max_digits=18, decimal_places=2)  # + inflow to the book, − outflow
    currency = models.CharField(max_length=12, default="USD")
    amount_original = models.DecimalField(max_digits=24, decimal_places=8, null=True, blank=True)
    fx_rate = models.DecimalField(max_digits=24, decimal_places=10, null=True, blank=True)
    fx_date = models.DateField(null=True, blank=True)
    occurred_at = models.DateTimeField(db_index=True)
    party = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    property = models.ForeignKey("properties.Property", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    source_type = models.CharField(max_length=80, db_index=True)
    source_id = models.CharField(max_length=64, db_index=True)
    source_ref = models.CharField(max_length=40, blank=True, default="")
    legal_entity = models.CharField(max_length=160, blank=True, default="")
    country = models.CharField(max_length=80, blank=True, default="")
    memo = models.CharField(max_length=255, blank=True, default="")
    is_test = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-occurred_at",)
        # Idempotency: one entry per (book, category, source).
        unique_together = (("book", "category", "source_type", "source_id"),)


# --------------------------------------------------------------------------- #
# DF-09 — rent collected / distributed per period
# --------------------------------------------------------------------------- #
class RentPeriod(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    property = models.ForeignKey("properties.Property", on_delete=models.CASCADE, related_name="rent_periods")
    period_start = models.DateField()
    period_end = models.DateField()
    label = models.CharField(max_length=40, blank=True, default="")
    rent_collected_usd = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    expenses_usd = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    expected_yield_percent = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    entitlement_start = models.DateField(null=True, blank=True)
    entitlement_end = models.DateField(null=True, blank=True)
    distribution = models.ForeignKey(
        "distributions.Distribution", on_delete=models.SET_NULL, null=True, blank=True, related_name="rent_periods"
    )
    notes = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-period_start",)
        unique_together = (("property", "period_start", "period_end"),)


# --------------------------------------------------------------------------- #
# DF-13 — document archive
# --------------------------------------------------------------------------- #
class ArchivedDocument(models.Model):
    class PartyType(models.TextChoices):
        INVESTOR = "investor", _("Investor")
        DEVELOPER = "developer", _("Developer")
        OWNER = "owner", _("Owner")
        BROKER = "broker", _("Broker")
        LP = "lp", _("Liquidity provider")
        PARTNER = "partner", _("Partner")

    class ArchiveStatus(models.TextChoices):
        ARCHIVED = "archived", _("Kept at Capimax")
        PROVIDER_ONLY = "provider_only", _("Available only at Sumsub")
        FAILED = "failed", _("Retrieval failed")

    class ReviewStatus(models.TextChoices):
        PENDING = "pending", _("Pending review")
        APPROVED = "approved", _("Approved")
        REJECTED = "rejected", _("Rejected")
        EXPIRED = "expired", _("Expired")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    party_type = models.CharField(max_length=12, choices=PartyType.choices, db_index=True)
    party_user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="archived_documents")
    document_type = models.CharField(max_length=60)
    document_label = models.CharField(max_length=160, blank=True, default="")
    country = models.CharField(max_length=80, blank=True, default="")
    submitted_at = models.DateTimeField(null=True, blank=True)
    issued_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True, db_index=True)
    review_status = models.CharField(max_length=10, choices=ReviewStatus.choices, default=ReviewStatus.PENDING)
    verification_ref = models.CharField(max_length=120, blank=True, default="")  # Sumsub applicant/image id
    version = models.PositiveSmallIntegerField(default=1)
    is_approved_version = models.BooleanField(default=False)
    archive_status = models.CharField(max_length=14, choices=ArchiveStatus.choices, db_index=True)
    archive_error = models.CharField(max_length=255, blank=True, default="")
    file = models.FileField(upload_to=PrivateUpload("control_archive"), blank=True, max_length=255)
    file_name = models.CharField(max_length=200, blank=True, default="")
    content_type = models.CharField(max_length=80, blank=True, default="")
    sha256 = models.CharField(max_length=64, blank=True, default="")
    # Where it came from: "sumsub" | a local model label (e.g. "broker.brokerprofile.license_document").
    origin = models.CharField(max_length=80, blank=True, default="")
    origin_id = models.CharField(max_length=120, blank=True, default="")
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        unique_together = (("origin", "origin_id"),)


class ArchivePolicy(models.Model):
    """Singleton: the retention policy + automation switches (M03-S5 archiving settings)."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    retention_years = models.PositiveSmallIntegerField(default=7)
    legal_basis = models.TextField(blank=True, default="")
    archive_sumsub = models.BooleanField(default=True)
    archive_local_uploads = models.BooleanField(default=True)
    auto_archive_new = models.BooleanField(default=True)
    expiry_warning_days = models.PositiveSmallIntegerField(default=30)
    updated_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


# --------------------------------------------------------------------------- #
# DF-16 — historical snapshots
# --------------------------------------------------------------------------- #
class Snapshot(models.Model):
    class Kind(models.TextChoices):
        DAILY = "daily", _("Daily")
        MONTH_END = "month_end", _("Month end")
        MANUAL = "manual", _("Manual")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    as_of = models.DateTimeField(db_index=True)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.DAILY)
    totals = models.JSONField(default=dict, blank=True)
    # B5: rebuilt afterwards from the dated records (for months before snapshots were taken) —
    # never presented as a snapshot taken at the time; subjects it could not rebuild are listed
    # in totals["unavailable"].
    reconstructed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-as_of",)


class QualityRun(models.Model):
    """M14-C2: the data-quality checks as they stood at one moment — kept every day and whenever
    staff re-run them, so the effect of a correction shows as a count going down over time."""

    class Kind(models.TextChoices):
        DAILY = "daily", _("Daily")
        MANUAL = "manual", _("Run by staff")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    at = models.DateTimeField(db_index=True)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.DAILY)
    run_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    include_test = models.BooleanField(default=False)
    # {"checks", "passing", "failing", "unavailable", "records_to_fix", "score"}
    summary = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("-at",)


class QualityResult(models.Model):
    id = models.BigAutoField(primary_key=True)
    run = models.ForeignKey(QualityRun, on_delete=models.CASCADE, related_name="results")
    code = models.CharField(max_length=40, db_index=True)
    group = models.CharField(max_length=12)
    dataset = models.CharField(max_length=40)
    severity = models.CharField(max_length=8)
    records = models.IntegerField(null=True, blank=True)   # None: the source held no records — not measurable
    failing = models.IntegerField(null=True, blank=True)

    class Meta:
        ordering = ("run", "code")
        constraints = [models.UniqueConstraint(fields=("run", "code"), name="control_quality_result_once")]


class SnapshotRow(models.Model):
    class Subject(models.TextChoices):
        BALANCE = "balance", _("Wallet balance")
        HOLDING = "holding", _("Holding")
        ARREARS = "arrears", _("Arrears")
        LP_BALANCE = "lp_balance", _("Liquidity provider balance")
        OUTSTANDING = "outstanding", _("Installments not yet due")

    id = models.BigAutoField(primary_key=True)
    snapshot = models.ForeignKey(Snapshot, on_delete=models.CASCADE, related_name="rows")
    subject = models.CharField(max_length=12, choices=Subject.choices, db_index=True)
    user = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    property = models.ForeignKey("properties.Property", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    ref = models.CharField(max_length=64, blank=True, default="")  # plan / holding / lp id
    quantity = models.DecimalField(max_digits=24, decimal_places=8, default=0)
    amount_usd = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    data = models.JSONField(default=dict, blank=True)
    is_test = models.BooleanField(default=False)

    class Meta:
        indexes = [models.Index(fields=["snapshot", "subject"])]


# --------------------------------------------------------------------------- #
# DF-17 — reconciliation runs & exceptions
# --------------------------------------------------------------------------- #
class ReconciliationRun(models.Model):
    class Kind(models.TextChoices):
        GATEWAY = "gateway", _("Payment gateways")
        BANK = "bank", _("Bank")
        LEDGER = "ledger", _("Wallet ledger")
        ONCHAIN = "onchain", _("On-chain holdings")
        CERTIFICATES = "certificates", _("Certificates")
        OPERATIONS = "operations", _("Operations")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=14, choices=Kind.choices, db_index=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    checked = models.PositiveIntegerField(default=0)
    matched = models.PositiveIntegerField(default=0)
    exceptions_found = models.PositiveIntegerField(default=0)
    summary = models.JSONField(default=dict, blank=True)
    triggered_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ("-started_at",)


class ReconException(models.Model):
    class Kind(models.TextChoices):
        UNLINKED_PAYMENT = "unlinked_payment", _("Confirmed payment not linked to a purchase")
        OVERDUE_INSTALLMENT = "overdue_installment", _("Overdue installment")
        UNMATCHED_WITHDRAWAL = "unmatched_withdrawal", _("Withdrawal not reconciled")
        OWNERSHIP_DIFF = "ownership_diff", _("Ownership difference")
        SETTLEMENT_FAILED = "settlement_failed", _("Transaction failed to settle")
        DUPLICATE_EVENT = "duplicate_event", _("Duplicate gateway event")
        REVERSED_PAYMENT = "reversed_payment", _("Reversed / refunded payment")
        AMOUNT_MISMATCH = "amount_mismatch", _("Amount mismatch")
        LEDGER_DIFF = "ledger_diff", _("Wallet balance differs from its entries")
        PENDING_CERTIFICATE = "pending_certificate", _("Completed investment without certificate")
        BANK_UNMATCHED = "bank_unmatched", _("Bank line not matched")
        BANK_MISSING = "bank_missing", _("Bank transfer not on the bank statement")
        BANK_NO_ACCOUNT = "bank_no_account", _("Bank transfer without a platform bank account")
        UNHANDLED_EVENT = "unhandled_event", _("Gateway notification not processed")
        DOUBLE_CHARGE = "double_charge", _("Charged more than once for the same purchase / top-up")
        TRANSFER_STUCK = "transfer_stuck", _("Transfer not delivered")

    class Status(models.TextChoices):
        OPEN = "open", _("Open")
        IN_PROGRESS = "in_progress", _("In progress")
        RESOLVED = "resolved", _("Resolved")
        DISMISSED = "dismissed", _("Dismissed")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=24, choices=Kind.choices, db_index=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN, db_index=True)
    # Stable key so a re-run updates the same exception instead of duplicating it.
    key = models.CharField(max_length=160, unique=True)
    first_run = models.ForeignKey(ReconciliationRun, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    last_run = models.ForeignKey(ReconciliationRun, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    subject_type = models.CharField(max_length=80, blank=True, default="")
    subject_id = models.CharField(max_length=64, blank=True, default="")
    subject_ref = models.CharField(max_length=40, blank=True, default="")
    party = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    property = models.ForeignKey("properties.Property", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    amount_usd = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    expected = models.CharField(max_length=120, blank=True, default="")
    actual = models.CharField(max_length=120, blank=True, default="")
    details = models.JSONField(default=dict, blank=True)
    assignee = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="assigned_exceptions")
    action_taken = models.TextField(blank=True, default="")
    resolution = models.TextField(blank=True, default="")
    still_present = models.BooleanField(default=True)  # false when the last run no longer finds it
    is_test = models.BooleanField(default=False, db_index=True)
    detected_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ("-detected_at",)


# --------------------------------------------------------------------------- #
# DF-20 — data & KPI dictionary (seeded from the registries; editable notes/owner)
# --------------------------------------------------------------------------- #
class DataDictionaryEntry(models.Model):
    class Kind(models.TextChoices):
        FIELD = "field", _("Field")
        KPI = "kpi", _("KPI")
        DATASET = "dataset", _("Dataset")

    id = models.BigAutoField(primary_key=True)
    kind = models.CharField(max_length=8, choices=Kind.choices, db_index=True)
    key = models.CharField(max_length=120, unique=True)  # "kpi.k07" | "field.investments.amount" | "dataset.purchases"
    name_en = models.CharField(max_length=160)
    name_ar = models.CharField(max_length=160)
    definition_en = models.TextField(blank=True, default="")
    definition_ar = models.TextField(blank=True, default="")
    source = models.CharField(max_length=255, blank=True, default="")
    source_ar = models.CharField(max_length=255, blank=True, default="")
    method = models.TextField(blank=True, default="")
    method_ar = models.TextField(blank=True, default="")
    refresh = models.CharField(max_length=60, blank=True, default="")
    refresh_ar = models.CharField(max_length=60, blank=True, default="")
    module = models.CharField(max_length=4, blank=True, default="", db_index=True)
    dataset = models.CharField(max_length=40, blank=True, default="", db_index=True)
    data_category = models.CharField(max_length=16, blank=True, default="")  # general | numbers | personal | …
    # A definition edited in the panel is kept when the registry is re-seeded; a system change to an
    # approved entry's text takes effect and withdraws the approval (history.seed_dictionary).
    definition_edited = models.BooleanField(default=False)
    owner_team = models.CharField(max_length=80, blank=True, default="")
    # M15-C5: who last changed its meaning or team — approved by someone else (blank for the text the code wrote)
    edited_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approved = models.BooleanField(default=False)
    approved_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("kind", "key")


# --------------------------------------------------------------------------- #
# M13 / M14 — templates, schedules, approved reports archive
# --------------------------------------------------------------------------- #
class ReportTemplate(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=160)
    description = models.CharField(max_length=255, blank=True, default="")
    # {"dataset": "...", "columns": [...], "filters": {...}, "group_by": [...], "aggregates": {...},
    #  "sort": "...", "period": {...}}
    config = models.JSONField(default=dict)
    library_code = models.CharField(max_length=10, blank=True, default="")  # "R-18" when based on a library report
    owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    is_shared = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)


class ReportSchedule(models.Model):
    class Frequency(models.TextChoices):
        DAILY = "daily", _("Daily")
        WEEKLY = "weekly", _("Weekly")
        MONTHLY = "monthly", _("Monthly (1st)")
        MONTH_END = "month_end", _("Month end")
        QUARTERLY = "quarterly", _("Quarterly")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    template = models.ForeignKey(ReportTemplate, on_delete=models.CASCADE, related_name="schedules")
    frequency = models.CharField(max_length=10, choices=Frequency.choices)
    file_format = models.CharField(max_length=5, default="xlsx")  # xlsx | csv | pdf
    language = models.CharField(max_length=2, default="en")  # en | ar — the language of every file it sends
    recipients = models.JSONField(default=list, blank=True)  # e-mails (staff)
    notify_users = models.ManyToManyField(USER, blank=True, related_name="+")
    is_active = models.BooleanField(default=True)
    next_run_at = models.DateTimeField(db_index=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_job = models.ForeignKey(ControlJob, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("next_run_at",)


class ApprovedReport(models.Model):
    """A frozen, approved copy of a report (M14-S4): file + exact numbers + later corrections."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200)
    library_code = models.CharField(max_length=10, blank=True, default="")
    config = models.JSONField(default=dict)
    as_of = models.DateTimeField()
    period_label = models.CharField(max_length=80, blank=True, default="")
    figures = models.JSONField(default=dict, blank=True)   # the numbers as approved
    data_hash = models.CharField(max_length=64, blank=True, default="")
    file = models.FileField(upload_to=PrivateUpload("control_exports"), blank=True, max_length=255)
    approved_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approved_at = models.DateTimeField(auto_now_add=True)
    note = models.TextField(blank=True, default="")

    class Meta:
        ordering = ("-approved_at",)


class ReportCorrection(models.Model):
    """A later correction affecting an approved report (P-04 / M14-C5)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    report = models.ForeignKey(ApprovedReport, on_delete=models.CASCADE, related_name="corrections")
    figure = models.CharField(max_length=120)
    value_as_approved = models.CharField(max_length=120)
    value_now = models.CharField(max_length=120)
    explanation = models.TextField()
    audit_ref = models.CharField(max_length=40, blank=True, default="")
    recorded_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-recorded_at",)


# --------------------------------------------------------------------------- #
# M16 — funding & acquisition pack
# --------------------------------------------------------------------------- #
class FundingPack(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", _("Draft")
        APPROVED = "approved", _("Approved")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200)
    period_start = models.DateField()
    period_end = models.DateField()
    sections = models.JSONField(default=list, blank=True)
    figures = models.JSONField(default=dict, blank=True)
    data_completion_notes = models.TextField(blank=True, default="")
    document_index = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    internal_file = models.FileField(upload_to=PrivateUpload("control_exports"), blank=True, max_length=255)
    external_file = models.FileField(upload_to=PrivateUpload("control_exports"), blank=True, max_length=255)
    tables_file = models.FileField(upload_to=PrivateUpload("control_exports"), blank=True, max_length=255)
    # M16-D: the aggregated supporting tables for the external party (no identity tables)
    external_tables_file = models.FileField(upload_to=PrivateUpload("control_exports"), blank=True, max_length=255)
    prepared_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    prepared_at = models.DateTimeField(auto_now_add=True)
    approved_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-prepared_at",)


# --------------------------------------------------------------------------- #
# M11 — smart-contract register: what the chain itself last said about each contract (C14)
# --------------------------------------------------------------------------- #
class ChainBalanceRead(models.Model):
    """M10-C5: what the last on-chain check read for one wallet on one property's contract, next to the
    internal record at that moment — so the units on the chain are shown apart from, and against, the
    record. Written only from a successful read; a wallet holding nothing on either side keeps no row."""

    wallet = models.ForeignKey("wallets.UserWallet", on_delete=models.CASCADE, related_name="chain_reads")
    property_slug = models.CharField(max_length=64, db_index=True)
    contract = models.CharField(max_length=64)
    units_record = models.BigIntegerField(default=0)     # the active holding's units (0: none in the record)
    units_free = models.BigIntegerField(default=0)       # of which not locked (listed units may sit in escrow)
    units_onchain = models.BigIntegerField(default=0)
    matches = models.BooleanField(default=True)
    read_at = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["wallet", "property_slug"], name="chain_read_once")]
        ordering = ("-read_at",)

    def __str__(self):
        return f"{self.wallet_id} · {self.property_slug}: {self.units_onchain} on-chain / {self.units_record} record"


class ContractCheck(models.Model):
    """One per deployed property contract. The chain fields are written ONLY from a successful
    read of the contract (reconciliation, nightly); a failed read keeps the last real values and
    records the error, so nothing shown here is ever assumed. The audit-report reference is
    entered by staff (Django admin) from the auditor's report."""

    token = models.OneToOneField("properties.TokenMetadata", on_delete=models.CASCADE, related_name="control_check")
    paused = models.BooleanField(null=True, blank=True)          # None: the token has no pause switch
    has_pause_switch = models.BooleanField(null=True, blank=True)
    onchain_supply = models.BigIntegerField(null=True, blank=True)
    max_supply = models.BigIntegerField(null=True, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)
    check_error = models.CharField(max_length=160, blank=True, default="")
    audit_report_ref = models.CharField(max_length=160, blank=True, default="",
                                        help_text="Auditor, report number / date — exactly as on the report.")
    audit_report_url = models.URLField(max_length=500, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Contract check {self.token_id}"
