"""
DF-01 — stable, unified public identifiers.

Every property, party, transaction and document gets ONE human-readable reference, derived
from its immutable primary key, so it never changes and every screen, report, export and
search uses the same one. Format: PREFIX-XXXXXXXXXXXX (first 12 hex chars of a UUID pk,
upper case — 48 bits, so collisions stay negligible into the tens of millions of rows) or PREFIX-<number> for integer pks. Records that already carry a business reference
the investor sees (withdrawal WD-…, certificate CERT-…, support ticket, transfer) keep it as
their ref, so staff and investors quote the same string.
"""
from __future__ import annotations

import re
import uuid

# model label → (prefix, business-reference field or None)
REF_SPEC: dict[str, tuple[str, str | None]] = {
    "core.user": ("USR", None),
    "properties.property": ("PRP", None),
    "control.project": ("PRJ", None),
    "investments.investment": ("INV", None),
    "installments.installmentplan": ("PLN", None),
    "installments.installmentpayment": ("IPM", None),
    "payments.payment": ("PAY", None),
    "wallets.deposit": ("DEP", None),
    "wallets.withdrawal": ("WD", "reference"),
    "wallets.balancetransaction": ("ENT", None),
    "wallets.userwallet": ("WAL", None),
    "wallets.wallettransaction": ("CTX", None),
    "wallets.ownershiptoken": ("HLD", None),
    "wallets.investorbankaccount": ("BNK", None),
    "certificates.certificate": ("CRT", "certificate_id"),
    "secondary_market.secondarymarketlisting": ("SMD", None),
    "lp.lpmarketlisting": ("LPM", None),
    "lp.liquidityprovider": ("LPR", None),
    "lp.lptransaction": ("LPT", None),
    "lp.lpholding": ("LPH", None),
    "broker.brokerprofile": ("BRK", None),
    "broker.brokercommission": ("COM", None),
    "broker.brokerlead": ("LED", None),
    "owner.ownerprofile": ("OWN", None),
    "owner.propertysubmission": ("LST", None),
    "developer.developerprofile": ("DEV", None),
    "partners.partnerprofile": ("PTN", None),
    "distributions.distribution": ("DST", None),
    "distributions.distributionpayout": ("DSP", None),
    "transfers.unittransfer": ("TRF", "reference"),
    "transfers.estateclaim": ("CLM", None),
    "transfers.beneficiary": ("BEN", None),
    "family.familyaccount": ("FAM", None),
    "support.supportticket": ("TKT", "reference"),
    "kyc.userkyc": ("KYC", None),
    "control.archiveddocument": ("DOC", None),
    "control.approvalrequest": ("APR", None),
    "control.reconexception": ("EXC", None),
    "control.controljob": ("JOB", None),
    "control.platformledgerentry": ("PLE", None),
    "control.paymentevent": ("EVT", None),
    "control.platformbankaccount": ("PBA", None),
    "control.auditlog": ("AUD", None),
    "control.fundingpack": ("PCK", None),
    "control.approvedreport": ("ARP", None),
    "control.reconciliationrun": ("RCN", None),
    "control.bankstatementline": ("BSL", None),
    "control.rentperiod": ("RNT", None),
    "control.snapshot": ("SNP", None),
    "control.reportcorrection": ("COR", None),
    "control.fxrate": ("FXR", None),
    "control.reportschedule": ("SCH", None),
    "control.reporttemplate": ("TPL", None),
    "control.datadictionaryentry": ("DIC", None),
    "properties.propertyprice": ("PRC", None),
    "properties.propertydocument": ("PDC", None),
    "properties.valuationreport": ("VAL", None),
    "properties.tokenmetadata": ("CTR", None),
    "wallets.userbalance": ("BAL", None),
    "core.profile": ("PRF", None),
    # the registers (apps/registers)
    "registers.provider": ("PRV", None),
    "registers.providerservice": ("SVC", None),
    "registers.providerfee": ("FEE", None),
    "registers.techasset": ("AST", None),
    "registers.assetevent": ("AEV", None),
    "registers.expense": ("EXP", "number"),
    "registers.expensepayment": ("EXPY", None),
    "registers.recurringexpense": ("REC", None),
    "registers.rightrecord": ("RGT", None),
    "registers.registerdocument": ("RDC", None),
    "registers.registeralert": ("ALR", None),
}
PREFIX_TO_LABEL = {prefix: label for label, (prefix, _f) in REF_SPEC.items()}

# the body: 4–12 hex characters of a UUID (checked below), or any number for an integer key (AUD-413, VAL-7)
_REF_RE = re.compile(r"^([A-Z]{2,4})-([0-9A-Z]+)$")


def label_of(obj_or_model) -> str:
    return obj_or_model._meta.label_lower


def ref_for(label: str, pk, business_ref: str | None = None) -> str:
    spec = REF_SPEC.get(label)
    if business_ref:
        return business_ref
    if spec and spec[1] and pk not in (None, ""):
        # D10: a record with a business reference (WD-…, CERT-…, a ticket or transfer reference)
        # has exactly that one reference wherever it is pointed to from — never a second one.
        business_ref = _business_ref(label, spec[1], pk)
        if business_ref:
            return business_ref
    prefix = spec[0] if spec else label.split(".")[-1][:3].upper()
    if isinstance(pk, uuid.UUID) or (isinstance(pk, str) and len(pk) >= 32):
        return f"{prefix}-{str(pk).replace('-', '')[:12].upper()}"
    return f"{prefix}-{pk}"


def _business_ref(label, field, pk):
    from django.apps import apps as django_apps
    from django.core.exceptions import ValidationError

    try:
        model = django_apps.get_model(label)
        return model.objects.filter(pk=pk).values_list(field, flat=True).first() or None
    except (LookupError, ValueError, TypeError, ValidationError):
        return None


def ref(obj) -> str:
    """The stable public reference of any model instance."""
    if obj is None:
        return ""
    label = label_of(obj)
    spec = REF_SPEC.get(label)
    business = None
    if spec and spec[1]:
        business = getattr(obj, spec[1], None) or None
    return ref_for(label, obj.pk, business)


def resolve(text: str):
    """
    Find the record a reference points to. Returns (model_label, queryset) or None.
    Accepts business refs first (WD-…, CERT-…, ticket and transfer refs — exact, any case),
    then generated refs (INV-1A2B3C4D5E6F → the record whose UUID starts with those hex chars;
    the short 8-char form, or the first 4+ characters, are accepted too).
    """
    from django.apps import apps

    text = (text or "").strip()
    if not text:
        return None
    for label, (_prefix, field) in REF_SPEC.items():
        if not field:
            continue
        model = apps.get_model(label)
        qs = model.objects.filter(**{f"{field}__iexact": text})
        if qs.exists():
            return label, qs
    # A record's own full ID — what a gateway sends back (the NOWPayments order id, Stripe metadata)
    # or what a log line shows: the record with that primary key, whatever its type.
    try:
        full = uuid.UUID(text)
    except ValueError:
        full = None
    if full is not None:
        for label in REF_SPEC:
            model = apps.get_model(label)
            if model._meta.pk.get_internal_type() != "UUIDField":
                continue
            qs = model.objects.filter(pk=full)
            if qs.exists():
                return label, qs
        return None
    m = _REF_RE.match(text.upper())
    if not m:
        return None
    prefix, body = m.groups()
    label = PREFIX_TO_LABEL.get(prefix)
    if not label:
        return None
    model = apps.get_model(label)
    pk_field = model._meta.pk
    if pk_field.get_internal_type() == "UUIDField":
        # The full 12-character reference, the short 8-character form, or the first few characters
        # of either (at least 4) — staff often type part of a reference read out on the phone.
        if not 4 <= len(body) <= 12 or not re.fullmatch(r"[0-9A-F]+", body):
            return None
        pattern = body.lower() if len(body) <= 8 else f"{body[:8]}-{body[8:]}".lower()
        where = f'CAST("{model._meta.db_table}"."{pk_field.column}" AS text) LIKE %s'
        return label, model.objects.extra(where=[where], params=[pattern + "%"])
    if body.isdigit():
        return label, model.objects.filter(pk=int(body))
    return None
