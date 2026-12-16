"""
Moving property units or wallet money to another person without a sale.

One record — `UnitTransfer` — covers the three ways it happens:

  gift      an investor gives units or an amount to anyone, by email, now or on a date.
  family    an investor moves units or an amount to one of their family members.
  estate    after an approved inheritance claim, the holder's free units and wallet are
            split among their beneficiaries (EstateClaim).

What is given is held from the moment it is scheduled — units are locked in the sender's
position, an amount leaves their wallet — so it can't be spent twice. It reaches the
recipient only once they have a verified email and approved KYC; until then it waits, and
it's handed over automatically as soon as they verify. A gift or family transfer that is
cancelled, expires unclaimed, or fails returns everything to the sender.
"""
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.private_media import PrivateUpload


def _claim_upload_to(instance, filename):
    # Kept for migration 0002; new uploads use PrivateUpload (apps/core/private_media.py).
    import os

    ext = os.path.splitext(filename or "")[1].lower()[:8]
    return f"estate_claims/{uuid.uuid4().hex}{uuid.uuid4().hex}{ext}"


class UnitTransfer(models.Model):
    class Kind(models.TextChoices):
        GIFT = "gift", "Gift"
        FAMILY = "family", "Family transfer"
        ESTATE = "estate", "Inheritance"

    class Asset(models.TextChoices):
        UNITS = "units", "Property units"
        CASH = "cash", "Wallet amount"

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"          # held; goes out on deliver_on
        WAITING = "waiting", "Waiting for recipient"  # due, but the recipient isn't verified yet
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled — returned"
        EXPIRED = "expired", "Expired — returned"
        FAILED = "failed", "Failed — returned"

    OPEN = (Status.SCHEDULED, Status.WAITING)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    asset = models.CharField(max_length=10, choices=Asset.choices)
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="transfers_sent"
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="transfers_received",
    )
    recipient_email = models.EmailField()
    recipient_name = models.CharField(max_length=120, blank=True, default="")
    property_slug = models.CharField(max_length=255, blank=True, default="")
    property_name = models.CharField(max_length=255, blank=True, default="")
    token_symbol = models.CharField(max_length=32, blank=True, default="")
    units = models.PositiveIntegerField(default=0)
    # Cash: the amount given. Units: their value at the sender's average cost (the
    # recipient's cost basis), for display and records only.
    amount = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    fee_amount = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    message = models.CharField(max_length=500, blank=True, default="")
    occasion = models.CharField(max_length=40, blank=True, default="")
    deliver_on = models.DateField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.SCHEDULED)
    family_account = models.ForeignKey(
        "family.FamilyAccount", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="unit_transfers",
    )
    estate_claim = models.ForeignKey(
        "transfers.EstateClaim", on_delete=models.PROTECT, null=True, blank=True,
        related_name="transfers",
    )
    # Units of a running installment plan: the recipient gets them with their share of the plan
    # and continues its installments (apps/installments/split.py).
    plan = models.ForeignKey(
        "installments.InstallmentPlan", on_delete=models.PROTECT, null=True, blank=True,
        related_name="unit_transfers",
    )
    reference = models.CharField(max_length=20, unique=True)
    tx_hash = models.CharField(max_length=120, blank=True, default="")
    reminder_sent_at = models.DateTimeField(null=True, blank=True)
    invited_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    closed_reason = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "deliver_on"]),
            models.Index(fields=["recipient_email", "status"]),
        ]

    def __str__(self):
        return f"{self.reference} {self.kind} → {self.recipient_email} ({self.status})"


class Beneficiary(models.Model):
    """One person in the holder's beneficiary register, the same register as Capimax PropShare's:
    who they are (as on their identity document, with copies of it), what they are designated as,
    their share, what it covers and on what condition, and a certificate of their own
    (CPB-XXXX-XXXX) whose `version` rises with every change to what it prints.

    A transfer happens only after staff approve a claim: the condition records the holder's wish.
    Their share of the holder's free units always goes to them; the same share of the wallet
    balance only when Wallet Balance or Full Portfolio is in `scope`."""

    class Role(models.TextChoices):
        BENEFICIARY = "beneficiary", "Beneficiary"
        HEIR = "heir", "Heir"
        AUTHORIZED = "authorized", "Authorized Person"
        LEGAL = "legal", "Legal Representative"

    class Trigger(models.TextChoices):
        DEATH = "death", "On verified death"
        INACTIVITY = "inactivity_1y", "After 12 months inactivity"
        AUTHORIZED = "authorized", "Authorized transfer event"
        MANUAL = "manual", "Manual / on request"

    # what the holder can tick: their share of the units is always part of it
    SCOPES = {
        "ownership": "Ownership Rights",
        "passive_income": "Passive Income",
        "rental_returns": "Rental Returns",
        "wallet": "Wallet Balance",
        "portfolio": "Full Portfolio",
    }
    WALLET_SCOPES = {"wallet", "portfolio"}
    ID_TYPES = ("Passport", "National ID", "Trade License")
    MAX_DOCUMENTS = 4

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    holder = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="beneficiaries"
    )
    full_name = models.CharField(max_length=200)
    relationship = models.CharField(max_length=80, blank=True, default="")
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.BENEFICIARY)
    email = models.EmailField(blank=True, default="")
    phone = models.CharField(max_length=40, blank=True, default="")
    id_type = models.CharField(max_length=40, default="Passport")
    id_number = models.CharField(max_length=80, blank=True, default="")
    percent = models.DecimalField(max_digits=5, decimal_places=2)
    scope = models.JSONField(default=list)
    trigger = models.CharField(max_length=20, choices=Trigger.choices, default=Trigger.DEATH)
    notes = models.TextField(max_length=2000, blank=True, default="")
    certificate_no = models.CharField(max_length=20, unique=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["holder", "email"], condition=~Q(email=""),
                                    name="uniq_beneficiary_email"),
        ]

    def __str__(self):
        return f"{self.full_name} {self.percent}% of {self.holder_id}"

    @property
    def covers_wallet(self) -> bool:
        return bool(self.WALLET_SCOPES & set(self.scope or []))


class BeneficiaryDocument(models.Model):
    """A copy of the beneficiary's identity document (photo or PDF), kept with their record:
    staff compare it with the claimant's own document. Private (never served from /media/)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    beneficiary = models.ForeignKey(Beneficiary, on_delete=models.CASCADE, related_name="documents")
    # the private estate folder (apps/core/private_media.py) — no new nginx rule needed
    file = models.FileField(upload_to=PrivateUpload("estate_claims"), max_length=255)
    filename = models.CharField(max_length=200)
    content_type = models.CharField(max_length=60)
    size = models.PositiveIntegerField(default=0)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["uploaded_at"]

    def __str__(self):
        return self.filename


class EstateCertificate(models.Model):
    """The holder's earlier, single certificate (CPB-XXXX-XXXX) for the whole list. Each beneficiary
    now has a certificate of their own (Beneficiary.certificate_no); a claim quoting one of these
    older numbers is still accepted from a beneficiary named with the claimant's email."""

    holder = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="estate_certificate"
    )
    number = models.CharField(max_length=20, unique=True)
    issued_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.number


class EstateClaim(models.Model):
    """A beneficiary reports the holder's death; an admin reviews the death certificate."""

    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        APPROVED = "approved", "Approved — estate distributed"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    holder = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="estate_claims"
    )
    claimant = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="estate_claims_made"
    )
    certificate_number = models.CharField(max_length=20)
    # the person in the register the certificate number belongs to
    beneficiary = models.ForeignKey(
        Beneficiary, on_delete=models.SET_NULL, null=True, blank=True, related_name="claims",
    )
    death_certificate = models.FileField(upload_to=PrivateUpload("estate_claims"))
    date_of_death = models.DateField(null=True, blank=True)
    notes = models.CharField(max_length=1000, blank=True, default="")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.SUBMITTED)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="+",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=1000, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # One open claim per holder at a time.
            models.UniqueConstraint(
                fields=["holder"], condition=Q(status="submitted"), name="uniq_open_estate_claim",
            ),
        ]

    def __str__(self):
        return f"Claim on {self.certificate_number} ({self.status})"
