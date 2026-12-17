"""
The four registers the client asked to add to the Control Center (request of 2026-12-15):

1. Provider fees & subscriptions — `Provider`, `ProviderService` (+ `ServiceRate`), `ProviderFee`
2. Technical assets & renewals    — `TechAsset`, `AssetEvent`
3. Expenses & financial documents — `Expense`, `ExpenseAllocation`, `ExpensePayment`, `ExpenseDecision`,
                                    `ExpenseCorrection`, `RecurringExpense`, `ApprovalRule`
4. Ownership, rights & documents  — `RightRecord`

shared by all four: `Option` (the editable lists: platforms, legal entities, departments and
categories), `RegisterDocument` (+ `DocumentLink`: one file linked to several records) and
`RegisterAlert` (renewal, expiry, due-date and incomplete-file alerts).

Money: every amount keeps its original currency; the USD figure used by reports is stored beside it
with the rate and the rate date it was converted at (DF-07), so a report never re-converts silently.
"""
from __future__ import annotations

import builtins
import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.private_media import PrivateUpload

USER = settings.AUTH_USER_MODEL
MONEY = dict(max_digits=18, decimal_places=2)


class Option(models.Model):
    """An entry of one of the editable lists. Entries in use are deactivated, never deleted."""

    class Kind(models.TextChoices):
        PLATFORM = "platform", "Platform"
        LEGAL_ENTITY = "legal_entity", "Legal entity"
        DEPARTMENT = "department", "Department"
        EXPENSE_CATEGORY = "expense_category", "Expense category"
        PROVIDER_CATEGORY = "provider_category", "Provider category"
        ASSET_CATEGORY = "asset_category", "Asset category"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=24, choices=Kind.choices, db_index=True)
    code = models.SlugField(max_length=40)
    name_en = models.CharField(max_length=120)
    name_ar = models.CharField(max_length=120, blank=True, default="")
    is_active = models.BooleanField(default=True)
    sort = models.PositiveSmallIntegerField(default=100)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("kind", "sort", "name_en")
        unique_together = (("kind", "code"),)

    def __str__(self):
        return self.name_en


def _opt(kind, related_name="+", **kw):
    return models.ForeignKey(Option, on_delete=models.PROTECT, null=True, blank=True, related_name=related_name,
                             limit_choices_to={"kind": kind}, **kw)


# --------------------------------------------------------------------------- #
# 1 — provider fees & subscriptions
# --------------------------------------------------------------------------- #
class Provider(models.Model):
    """A company the platform pays for a service: Sumsub, Stripe, PayPal, NOWPayments, a bank, a host…"""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=160, unique=True)
    name_ar = models.CharField(max_length=160, blank=True, default="")
    category = _opt(Option.Kind.PROVIDER_CATEGORY, related_name="providers")
    website = models.URLField(blank=True, default="")
    account_ref = models.CharField(max_length=160, blank=True, default="")   # our account / customer id there
    contact_name = models.CharField(max_length=160, blank=True, default="")
    contact_email = models.EmailField(blank=True, default="")
    contact_phone = models.CharField(max_length=60, blank=True, default="")
    # where its integration reads fees from automatically, when it can ("stripe", "nowpayments")
    integration = models.CharField(max_length=20, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class Basis(models.TextChoices):
    PER_TRANSACTION = "per_transaction", "Per transaction"
    PER_VERIFICATION = "per_verification", "Per verification"
    USAGE = "usage", "By usage"
    MONTHLY = "monthly", "Monthly subscription"
    ANNUAL = "annual", "Annual subscription"
    ONE_TIME = "one_time", "One-time payment"


class ProviderService(models.Model):
    """One service bought from a provider (Sumsub identity checks, Stripe card processing…), with the
    account it runs on, who bears it and how it is charged."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.ForeignKey(Provider, on_delete=models.PROTECT, related_name="services")
    name = models.CharField(max_length=160)
    name_ar = models.CharField(max_length=160, blank=True, default="")
    account_ref = models.CharField(max_length=160, blank=True, default="")
    platform = _opt(Option.Kind.PLATFORM)
    legal_entity = _opt(Option.Kind.LEGAL_ENTITY)
    basis = models.CharField(max_length=20, choices=Basis.choices, default=Basis.PER_TRANSACTION)
    notes = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("provider__name", "name")
        unique_together = (("provider", "name"),)

    def __str__(self):
        return f"{self.provider.name} — {self.name}"

    def rate_on(self, day):
        """The agreed price in force on `day` (the latest one effective on or before it)."""
        return self.rates.filter(effective_from__lte=day).order_by("-effective_from").first()


class ServiceRate(models.Model):
    """An agreed price of a service and the date it takes effect (a new row for each change)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    service = models.ForeignKey(ProviderService, on_delete=models.CASCADE, related_name="rates")
    price = models.DecimalField(max_digits=18, decimal_places=4)
    percent = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True)  # e.g. 2.9 % + 0.30
    currency = models.CharField(max_length=8, default="USD")
    effective_from = models.DateField()
    note = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-effective_from",)
        unique_together = (("service", "effective_from"),)


class FxFields(models.Model):
    """The USD figure of an amount kept in another currency, with the rate and its date."""

    fx_rate = models.DecimalField(max_digits=24, decimal_places=10, null=True, blank=True)
    fx_date = models.DateField(null=True, blank=True)
    total_usd = models.DecimalField(null=True, blank=True, **MONEY)   # None: no rate on record yet

    class Meta:
        abstract = True


class ProviderFee(FxFields):
    """One fee, invoice line or subscription charge from a provider — or its refund, settlement or
    reversal. `source_ref` (the provider's own id for it) is unique per provider, so importing the same
    statement twice never records the fee twice."""

    class Kind(models.TextChoices):
        CHARGE = "charge", "Charge"
        REFUND = "refund", "Refund"
        SETTLEMENT = "settlement", "Settlement"
        REVERSAL = "reversal", "Reversed fee"

    class Origin(models.TextChoices):
        AUTO = "auto", "Imported automatically"
        FILE = "file", "Imported from a file"
        MANUAL = "manual", "Entered manually"

    class PaymentStatus(models.TextChoices):
        UNPAID = "unpaid", "Unpaid"
        PARTLY_PAID = "partly_paid", "Partly paid"
        PAID = "paid", "Paid"
        DEDUCTED = "deducted", "Deducted at source"
        REFUNDED = "refunded", "Refunded"
        CANCELLED = "cancelled", "Cancelled"

    class BorneBy(models.TextChoices):
        PLATFORM = "platform", "The platform"
        INVESTOR = "investor", "The investor"
        SHARED = "shared", "Shared"
        PARTNER = "partner", "A partner"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.ForeignKey(Provider, on_delete=models.PROTECT, related_name="fees")
    service = models.ForeignKey(ProviderService, on_delete=models.PROTECT, null=True, blank=True, related_name="fees")
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.CHARGE, db_index=True)
    basis = models.CharField(max_length=20, choices=Basis.choices, blank=True, default="")
    platform = _opt(Option.Kind.PLATFORM)
    legal_entity = _opt(Option.Kind.LEGAL_ENTITY)
    account_ref = models.CharField(max_length=160, blank=True, default="")
    description = models.CharField(max_length=255, blank=True, default="")
    occurred_on = models.DateField(db_index=True)                    # when the fee arose
    quantity = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    unit_price = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    amount = models.DecimalField(**MONEY)                             # before tax (− for a refund / reversal)
    tax = models.DecimalField(default=Decimal("0"), **MONEY)
    total = models.DecimalField(**MONEY)                              # amount + tax
    currency = models.CharField(max_length=8, default="USD")
    # a fee taken out of a payment: what was paid, the fee deducted and what arrived
    gross_amount = models.DecimalField(null=True, blank=True, **MONEY)
    net_amount = models.DecimalField(null=True, blank=True, **MONEY)
    borne_by = models.CharField(max_length=10, choices=BorneBy.choices, default=BorneBy.PLATFORM)
    invoice_no = models.CharField(max_length=80, blank=True, default="")
    invoice_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True, db_index=True)
    paid_date = models.DateField(null=True, blank=True, db_index=True)
    payment_status = models.CharField(max_length=12, choices=PaymentStatus.choices, default=PaymentStatus.UNPAID,
                                      db_index=True)
    payment_reference = models.CharField(max_length=120, blank=True, default="")
    # the operation it belongs to: a gateway payment, or any record by its reference (INV-…, DEP-…)
    payment = models.ForeignKey("payments.Payment", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    source_type = models.CharField(max_length=80, blank=True, default="")
    source_id = models.CharField(max_length=64, blank=True, default="")
    source_record_ref = models.CharField(max_length=40, blank=True, default="")
    investor = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    property = models.ForeignKey("properties.Property", on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="+")
    # the fee it refunds / reverses / settles
    reverses = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="reversals")
    # the unified link to the expenses register: a fee booked as an expense is counted there, once
    expense = models.ForeignKey("Expense", on_delete=models.SET_NULL, null=True, blank=True, related_name="provider_fees")
    origin = models.CharField(max_length=8, choices=Origin.choices, default=Origin.MANUAL)
    source_ref = models.CharField(max_length=160, blank=True, default="", db_index=True)
    import_batch = models.CharField(max_length=40, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    is_test = models.BooleanField(default=False, db_index=True)
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-occurred_on", "-created_at")
        constraints = [
            models.UniqueConstraint(fields=("provider", "source_ref"), condition=~Q(source_ref=""),
                                    name="registers_fee_source_once"),
        ]

    def __str__(self):
        return f"{self.provider.name} {self.total} {self.currency} {self.occurred_on}"


# --------------------------------------------------------------------------- #
# 2 — technical assets & renewals
# --------------------------------------------------------------------------- #
class TechAsset(FxFields):
    """A domain, server, hosting, database, storage, backup, mailbox, software, development or
    maintenance contract, AI service, security certificate or licence the platform depends on.

    Secrets are never stored here: only where they are kept (`secrets_location`, a vault reference)
    and who may open them (`secrets_access`)."""

    class Criticality(models.TextChoices):
        CRITICAL = "critical", "Critical"
        HIGH = "high", "High"
        MEDIUM = "medium", "Medium"
        LOW = "low", "Low"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        DUE = "due", "Due for renewal"
        SUSPENDED = "suspended", "Suspended"
        CANCELLED = "cancelled", "Cancelled"

    class Cycle(models.TextChoices):
        MONTHLY = "monthly", "Monthly"
        QUARTERLY = "quarterly", "Quarterly"
        ANNUAL = "annual", "Annual"
        MULTI_YEAR = "multi_year", "Several years"
        ONE_TIME = "one_time", "One-time"
        USAGE = "usage", "By usage"

    class RestoreResult(models.TextChoices):
        PASSED = "passed", "Restored successfully"
        PARTIAL = "partial", "Partly restored"
        FAILED = "failed", "Restore failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    name_ar = models.CharField(max_length=200, blank=True, default="")
    description = models.TextField(blank=True, default="")
    category = _opt(Option.Kind.ASSET_CATEGORY, related_name="assets")
    provider = models.ForeignKey(Provider, on_delete=models.PROTECT, null=True, blank=True, related_name="assets")
    platforms = models.ManyToManyField(Option, blank=True, related_name="assets_served",
                                       limit_choices_to={"kind": Option.Kind.PLATFORM})
    criticality = models.CharField(max_length=10, choices=Criticality.choices, default=Criticality.MEDIUM)
    owner_entity = _opt(Option.Kind.LEGAL_ENTITY)          # the company that holds the account / subscription
    internal_owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    admins = models.TextField(blank=True, default="")      # who holds administrative rights on it
    provider_contact = models.CharField(max_length=255, blank=True, default="")
    management_url = models.URLField(blank=True, default="")
    subscription_no = models.CharField(max_length=120, blank=True, default="")
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True, db_index=True)       # the service ends / expires
    renewal_date = models.DateField(null=True, blank=True, db_index=True)   # the next renewal / payment falls due
    billing_cycle = models.CharField(max_length=12, choices=Cycle.choices, default=Cycle.ANNUAL)
    cost = models.DecimalField(null=True, blank=True, **MONEY)              # per billing cycle
    currency = models.CharField(max_length=8, default="USD")
    auto_renew = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    alert_days = models.JSONField(default=list, blank=True)                 # e.g. [30, 15, 7]
    follow_up = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cancel_before_renewal = models.BooleanField(default=False)
    cancel_note = models.CharField(max_length=255, blank=True, default="")
    secrets_location = models.CharField(max_length=255, blank=True, default="")
    secrets_access = models.TextField(blank=True, default="")
    backup_responsible = models.CharField(max_length=160, blank=True, default="")
    backup_location = models.CharField(max_length=255, blank=True, default="")
    backup_frequency = models.CharField(max_length=80, blank=True, default="")
    last_restore_test = models.DateField(null=True, blank=True)
    last_restore_result = models.CharField(max_length=8, choices=RestoreResult.choices, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name

    @property
    def next_date(self):
        """The date to watch: the renewal date, else the end date."""
        return self.renewal_date or self.end_date


class AssetEvent(models.Model):
    """What happened to an asset and who did it: a renewal completed, a change, an action taken, a
    suspension or cancellation, a restore test of its backup."""

    class Kind(models.TextChoices):
        RENEWED = "renewed", "Renewal completed"
        CHANGED = "changed", "Changed"
        ACTION = "action", "Action taken"
        SUSPENDED = "suspended", "Suspended"
        CANCELLED = "cancelled", "Cancelled"
        REACTIVATED = "reactivated", "Reactivated"
        RESTORE_TEST = "restore_test", "Backup restore test"
        NOTE = "note", "Note"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    asset = models.ForeignKey(TechAsset, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField(max_length=14, choices=Kind.choices)
    happened_on = models.DateField()
    note = models.TextField(blank=True, default="")
    new_renewal_date = models.DateField(null=True, blank=True)
    new_end_date = models.DateField(null=True, blank=True)
    amount = models.DecimalField(null=True, blank=True, **MONEY)
    currency = models.CharField(max_length=8, blank=True, default="")
    restore_result = models.CharField(max_length=8, choices=TechAsset.RestoreResult.choices, blank=True, default="")
    expense = models.ForeignKey("Expense", on_delete=models.SET_NULL, null=True, blank=True, related_name="asset_events")
    responsible = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-happened_on", "-created_at")


# --------------------------------------------------------------------------- #
# 3 — expenses & financial documents
# --------------------------------------------------------------------------- #
class PaymentMethod(models.TextChoices):
    BANK_TRANSFER = "bank_transfer", "Bank transfer"
    CARD = "card", "Card"
    CASH = "cash", "Cash"
    CRYPTO = "crypto", "Crypto"
    DEDUCTED = "deducted", "Deducted by the provider"
    OTHER = "other", "Other"


class Expense(FxFields):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        IN_REVIEW = "in_review", "Under review"
        APPROVED = "approved", "Approved"
        PARTLY_PAID = "partly_paid", "Partly paid"
        PAID = "paid", "Fully paid"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    class Source(models.TextChoices):
        MANUAL = "manual", "Entered manually"
        PROVIDER_FEE = "provider_fee", "Provider fee"
        ASSET = "asset", "Technical asset renewal"
        RECURRING = "recurring", "Recurring expense"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    number = models.CharField(max_length=20, unique=True)            # EXP-2026-0001
    expense_date = models.DateField(db_index=True)
    description = models.CharField(max_length=255)
    category = _opt(Option.Kind.EXPENSE_CATEGORY, related_name="expenses")
    provider = models.ForeignKey(Provider, on_delete=models.PROTECT, null=True, blank=True, related_name="expenses")
    payee = models.CharField(max_length=200, blank=True, default="")  # the beneficiary when not a provider
    requested_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    platform = _opt(Option.Kind.PLATFORM)
    legal_entity = _opt(Option.Kind.LEGAL_ENTITY)
    department = _opt(Option.Kind.DEPARTMENT)
    property = models.ForeignKey("properties.Property", on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="+")
    project = models.ForeignKey("control.Project", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    amount = models.DecimalField(**MONEY)                            # before tax
    tax = models.DecimalField(default=Decimal("0"), **MONEY)
    total = models.DecimalField(**MONEY)                             # amount + tax
    currency = models.CharField(max_length=8, default="USD")
    paid_amount = models.DecimalField(default=Decimal("0"), **MONEY)  # sum of its payments, same currency
    due_date = models.DateField(null=True, blank=True, db_index=True)
    paid_date = models.DateField(null=True, blank=True, db_index=True)  # when it became fully paid
    payment_method = models.CharField(max_length=16, choices=PaymentMethod.choices, blank=True, default="")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT, db_index=True)
    decision_reason = models.TextField(blank=True, default="")      # why it was rejected or cancelled
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    allocation_basis = models.CharField(max_length=255, blank=True, default="")
    # everyone who entered or changed it (user ids as text): none of them approves it (maker ≠ checker)
    editors = models.JSONField(default=list, blank=True)
    source = models.CharField(max_length=14, choices=Source.choices, default=Source.MANUAL)
    recurring = models.ForeignKey("RecurringExpense", on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="expenses")
    notes = models.TextField(blank=True, default="")
    is_test = models.BooleanField(default=False, db_index=True)
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-expense_date", "-number")

    def __str__(self):
        return f"{self.number} {self.description}"

    @builtins.property      # (a field of this model is called "property")
    def remaining(self) -> Decimal:
        return (self.total or Decimal("0")) - (self.paid_amount or Decimal("0"))


class ExpenseAllocation(models.Model):
    """A share of a shared expense borne by one platform and / or legal entity."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name="allocations")
    platform = _opt(Option.Kind.PLATFORM)
    legal_entity = _opt(Option.Kind.LEGAL_ENTITY)
    percent = models.DecimalField(max_digits=7, decimal_places=4)
    amount = models.DecimalField(**MONEY)

    class Meta:
        ordering = ("-percent",)


class ExpensePayment(models.Model):
    """One payment against an expense (several make a partial, then full, payment)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    expense = models.ForeignKey(Expense, on_delete=models.PROTECT, related_name="payments")
    paid_on = models.DateField()
    amount = models.DecimalField(**MONEY)
    method = models.CharField(max_length=16, choices=PaymentMethod.choices, default=PaymentMethod.BANK_TRANSFER)
    account = models.ForeignKey("control.PlatformBankAccount", on_delete=models.PROTECT, null=True, blank=True,
                                related_name="+")
    account_text = models.CharField(max_length=160, blank=True, default="")
    reference = models.CharField(max_length=120, blank=True, default="")
    note = models.CharField(max_length=255, blank=True, default="")
    recorded_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("paid_on", "created_at")


class ExpenseDecision(models.Model):
    """The review trail: each submission, approval, rejection, cancellation and return to draft."""

    class Action(models.TextChoices):
        SUBMITTED = "submitted", "Sent for review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        RETURNED = "returned", "Returned to draft"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name="decisions")
    action = models.CharField(max_length=10, choices=Action.choices)
    by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    by_label = models.CharField(max_length=254, blank=True, default="")
    role = models.CharField(max_length=40, blank=True, default="")
    note = models.TextField(blank=True, default="")
    amount_usd = models.DecimalField(null=True, blank=True, **MONEY)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("at",)


class ExpenseCorrection(models.Model):
    """A change made to an expense after it was approved, with its reason (kept with the record)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name="corrections")
    changes = models.JSONField(default=dict)                         # {field: {"before": x, "after": y}}
    reason = models.TextField()
    by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-at",)


class RecurringExpense(models.Model):
    """A schedule that creates the same expense as a draft each period (rent, salaries, subscriptions)."""

    class Frequency(models.TextChoices):
        MONTHLY = "monthly", "Monthly"
        QUARTERLY = "quarterly", "Quarterly"
        ANNUAL = "annual", "Annual"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    description = models.CharField(max_length=255)
    category = _opt(Option.Kind.EXPENSE_CATEGORY)
    provider = models.ForeignKey(Provider, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    payee = models.CharField(max_length=200, blank=True, default="")
    platform = _opt(Option.Kind.PLATFORM)
    legal_entity = _opt(Option.Kind.LEGAL_ENTITY)
    department = _opt(Option.Kind.DEPARTMENT)
    amount = models.DecimalField(**MONEY)
    tax = models.DecimalField(default=Decimal("0"), **MONEY)
    currency = models.CharField(max_length=8, default="USD")
    frequency = models.CharField(max_length=10, choices=Frequency.choices, default=Frequency.MONTHLY)
    next_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    due_after_days = models.PositiveSmallIntegerField(default=0)
    allocations = models.JSONField(default=list, blank=True)         # [{"platform": id, "legal_entity": id, "percent": n}]
    allocation_basis = models.CharField(max_length=255, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("next_date",)

    def __str__(self):
        return self.description


class ApprovalRule(models.Model):
    """Who may approve an expense of a given size (USD, inclusive bounds), and whether the person who
    entered it may approve it too. With no rule for an amount, any role allowed to approve expenses
    may — never its own maker."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    min_usd = models.DecimalField(default=Decimal("0"), **MONEY)
    max_usd = models.DecimalField(null=True, blank=True, **MONEY)   # None: no upper limit
    roles = models.ManyToManyField("control.StaffRole", related_name="+")
    separate_maker = models.BooleanField(default=True)
    note = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("min_usd",)


# --------------------------------------------------------------------------- #
# 4 — ownership, rights & documents
# --------------------------------------------------------------------------- #
class RightRecord(models.Model):
    """What right the company holds over a platform, code, contract, domain, account or other digital
    asset, who holds it, under which document, and whether its file is complete."""

    class Subject(models.TextChoices):
        PLATFORM = "platform", "Platform"
        WEBSITE = "website", "Website"
        APP = "app", "Application"
        SOURCE_CODE = "source_code", "Source code"
        REPOSITORY = "repository", "Code repository"
        SMART_CONTRACT = "smart_contract", "Smart contract"
        CONTRACT_FACTORY = "contract_factory", "Smart-contract factory"
        DATABASE = "database", "Database"
        DESIGN = "design", "Designs"
        CONTENT = "content", "Content"
        TRADEMARK = "trademark", "Trademark"
        TRADE_NAME = "trade_name", "Trade name"
        DOMAIN = "domain", "Domain name"
        SERVER = "server", "Server / hosting account"
        EMAIL = "email", "E-mail service"
        CLOUD = "cloud", "Cloud service"
        SOFTWARE = "software", "Software"
        AI = "ai", "AI service"
        CERTIFICATE = "certificate", "Certificate"
        LICENSE = "license", "Licence"
        SUBSCRIPTION = "subscription", "Subscription"

    class RightType(models.TextChoices):
        OWNERSHIP = "ownership", "Ownership"
        LICENSE = "license", "Licence to use"
        SUBSCRIPTION = "subscription", "Subscription"
        ACCOUNT_MANAGEMENT = "account_management", "Right to manage the account"
        ASSIGNMENT = "assignment", "Assignment of rights"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING_REVIEW = "pending_review", "Pending review"
        APPROVED = "approved", "Approved"
        EXPIRED = "expired", "Expired"
        REJECTED = "rejected", "Returned by the reviewer"

    class Answer(models.TextChoices):
        YES = "yes", "Yes"
        NO = "no", "No"
        LIMITED = "limited", "Limited"
        UNCLEAR = "unclear", "Not stated"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200)
    title_ar = models.CharField(max_length=200, blank=True, default="")
    subject = models.CharField(max_length=20, choices=Subject.choices, db_index=True)
    asset = models.ForeignKey(TechAsset, on_delete=models.SET_NULL, null=True, blank=True, related_name="rights")
    platforms = models.ManyToManyField(Option, blank=True, related_name="rights_over",
                                       limit_choices_to={"kind": Option.Kind.PLATFORM})
    right_type = models.CharField(max_length=20, choices=RightType.choices, db_index=True)
    legal_holder = models.CharField(max_length=200, blank=True, default="")       # who legally holds the right
    contracting_party = models.CharField(max_length=200, blank=True, default="")  # who signed for the company
    authorized_manager = models.CharField(max_length=200, blank=True, default="")
    provider = models.ForeignKey(Provider, on_delete=models.PROTECT, null=True, blank=True, related_name="rights")
    counterparty = models.CharField(max_length=200, blank=True, default="")       # the other party, when not a provider
    document_no = models.CharField(max_length=120, blank=True, default="")
    document_date = models.DateField(null=True, blank=True)
    version_label = models.CharField(max_length=40, blank=True, default="")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT, db_index=True)
    scope = models.TextField(blank=True, default="")
    duration = models.CharField(max_length=120, blank=True, default="")
    starts_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True, db_index=True)
    renewal_on = models.DateField(null=True, blank=True)
    repository_url = models.CharField(max_length=255, blank=True, default="")
    release_covered = models.CharField(max_length=120, blank=True, default="")  # the version / commit the handover covers
    backup_location = models.CharField(max_length=255, blank=True, default="")
    custodian = models.CharField(max_length=160, blank=True, default="")
    handover_ref = models.CharField(max_length=120, blank=True, default="")
    can_modify = models.CharField(max_length=8, choices=Answer.choices, default=Answer.UNCLEAR)
    can_operate = models.CharField(max_length=8, choices=Answer.choices, default=Answer.UNCLEAR)
    can_transfer = models.CharField(max_length=8, choices=Answer.choices, default=Answer.UNCLEAR)
    restrictions = models.TextField(blank=True, default="")
    obligations = models.TextField(blank=True, default="")
    third_party = models.TextField(blank=True, default="")      # third-party / licensed components it includes
    required_documents = models.JSONField(default=list, blank=True)   # document types the file must hold
    completion_owner = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reviewer = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True, default="")
    # everyone who entered or changed it (user ids as text): none of them reviews it
    editors = models.JSONField(default=list, blank=True)
    notes = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("title",)

    def __str__(self):
        return self.title


# --------------------------------------------------------------------------- #
# Shared — documents and alerts
# --------------------------------------------------------------------------- #
class DocType(models.TextChoices):
    INVOICE = "invoice", "Invoice"
    RECEIPT = "receipt", "Receipt"
    CONTRACT = "contract", "Contract"
    PAYMENT_PROOF = "payment_proof", "Proof of payment / transfer"
    PURCHASE_ORDER = "purchase_order", "Purchase order"
    STATEMENT = "statement", "Provider statement"
    LICENSE = "license", "Licence"
    TECHNICAL = "technical", "Technical document"
    DEVELOPMENT_CONTRACT = "development_contract", "Development contract"
    ASSIGNMENT = "assignment", "Assignment of rights"
    HANDOVER = "handover", "Handover / acceptance record"
    LICENSE_AGREEMENT = "license_agreement", "Licence agreement"
    MAINTENANCE = "maintenance", "Maintenance agreement"
    REGISTRATION = "registration", "Registration certificate"
    ACCOUNT_TRANSFER = "account_transfer", "Proof of account transfer / access"
    CORRESPONDENCE = "correspondence", "Supporting correspondence"
    OTHER = "other", "Other"


class RecordType(models.TextChoices):
    PROVIDER = "provider", "Provider"
    FEE = "fee", "Provider fee"
    ASSET = "asset", "Technical asset"
    EXPENSE = "expense", "Expense"
    RIGHT = "right", "Right / ownership record"


class RegisterDocument(models.Model):
    """A file kept with a register record. A new version supersedes the previous one, which is kept
    (`is_current` False) with its own approval date. Files are never deleted from here: a document
    withdrawn by mistake is marked `withdrawn` and stays in the file."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        EXPIRED = "expired", "Expired"
        WITHDRAWN = "withdrawn", "Withdrawn"

    class Scan(models.TextChoices):
        CLEAN = "clean", "Checked — no threat found"
        CHECKED = "checked", "File type checked (no antivirus on this server)"
        INFECTED = "infected", "Threat found — blocked"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    record_type = models.CharField(max_length=10, choices=RecordType.choices, db_index=True)
    record_id = models.CharField(max_length=64, db_index=True)
    doc_type = models.CharField(max_length=24, choices=DocType.choices, default=DocType.OTHER)
    title = models.CharField(max_length=200)
    number = models.CharField(max_length=120, blank=True, default="")
    doc_date = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True, db_index=True)
    version = models.PositiveSmallIntegerField(default=1)
    supersedes = models.OneToOneField("self", on_delete=models.PROTECT, null=True, blank=True,
                                      related_name="superseded_by")
    is_current = models.BooleanField(default=True, db_index=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    approved_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=255, blank=True, default="")
    file = models.FileField(upload_to=PrivateUpload("control_archive"), max_length=255)
    file_name = models.CharField(max_length=200)
    content_type = models.CharField(max_length=80, blank=True, default="")
    size = models.PositiveIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True, default="", db_index=True)
    scan_status = models.CharField(max_length=10, choices=Scan.choices, default=Scan.CHECKED)
    scan_detail = models.CharField(max_length=255, blank=True, default="")
    uploaded_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-uploaded_at",)
        indexes = [models.Index(fields=["record_type", "record_id"])]

    def __str__(self):
        return self.title


class DocumentLink(models.Model):
    """The same document linked to another record too (a contract kept with the asset, its rights
    record and the expense it was paid under) — one file, several places."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document = models.ForeignKey(RegisterDocument, on_delete=models.CASCADE, related_name="links")
    record_type = models.CharField(max_length=10, choices=RecordType.choices)
    record_id = models.CharField(max_length=64)
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = (("document", "record_type", "record_id"),)


class RegisterAlert(models.Model):
    """An alert raised once per record, due date and reminder (30 / 15 / 7 days before, or overdue)."""

    class Kind(models.TextChoices):
        RENEWAL = "renewal", "Renewal due"
        EXPIRY = "expiry", "Service ends"
        RIGHT_EXPIRY = "right_expiry", "Right expires"
        DOCUMENT_EXPIRY = "document_expiry", "Document expires"
        INCOMPLETE = "incomplete", "Incomplete file"
        EXPENSE_DUE = "expense_due", "Expense payment due"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        DONE = "done", "Done"
        DISMISSED = "dismissed", "Dismissed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=16, choices=Kind.choices, db_index=True)
    record_type = models.CharField(max_length=10, choices=RecordType.choices)
    record_id = models.CharField(max_length=64)
    record_label = models.CharField(max_length=255, blank=True, default="")
    due_on = models.DateField(null=True, blank=True, db_index=True)
    days_before = models.SmallIntegerField(default=0)                # 30 / 15 / 7 … ; −1 = overdue
    assignee = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN, db_index=True)
    emailed_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    resolved_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("due_on", "-created_at")
        unique_together = (("kind", "record_type", "record_id", "due_on", "days_before"),)


class RegisterSettings(models.Model):
    """Singleton: default reminder days, and the operating-result definition with who approved it."""

    class Basis(models.TextChoices):
        ACCRUAL = "accrual", "Accrual (by date incurred / due)"
        CASH = "cash", "Cash (by date paid)"

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    alert_days = models.JSONField(default=list, blank=True)          # default reminders, e.g. [30, 15, 7]
    operating_basis = models.CharField(max_length=8, choices=Basis.choices, default=Basis.ACCRUAL)
    definition_en = models.TextField(blank=True, default="")
    definition_ar = models.TextField(blank=True, default="")
    definition_approved_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    definition_approved_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)
    last_daily_run = models.DateField(null=True, blank=True)    # the day the alerts / recurring run last ran

    DEFAULT_ALERT_DAYS = [30, 15, 7]

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1, defaults={"alert_days": list(cls.DEFAULT_ALERT_DAYS)})
        return obj
