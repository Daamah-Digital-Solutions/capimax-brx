"""
The rules of the four registers. The API views only parse requests and call these; the daily run
(`daily()`) raises alerts, creates recurring expenses and keeps statuses current.

Every write goes through the model, so the audit trail (apps/control/audit.py) records who changed
what, with before and after values; the explicit events (documents opened, files exported) are
written with `audit.log_event`.
"""
from __future__ import annotations

import calendar
import csv
import datetime as dt
import hashlib
import io
import logging
import os
import re
import socket
import uuid
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from . import labels
from .models import (ApprovalRule, AssetEvent, DocType, DocumentLink, Expense, ExpenseAllocation,
                     ExpenseCorrection, ExpenseDecision, ExpensePayment, Option, PaymentMethod, Provider, ProviderFee,
                     ProviderService, RecordType, RecurringExpense, RegisterAlert, RegisterDocument, RegisterSettings,
                     RightRecord, ServiceRate, TechAsset)

log = logging.getLogger(__name__)
CENT = Decimal("0.01")
ZERO = Decimal("0")

SECTION_OF = {"provider": "fees", "fee": "fees", "asset": "assets", "expense": "expenses", "right": "rights"}
MODEL_OF = {"provider": Provider, "fee": ProviderFee, "asset": TechAsset, "expense": Expense, "right": RightRecord}


def bad(message, field="detail"):
    raise ValidationError({field: message})


def today():
    return timezone.localdate()


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #
def text(data, key, maxlen=255, required=False, label=None):
    v = data.get(key)
    v = "" if v is None else str(v).strip()
    if required and not v:
        bad(f"Enter the {label or key.replace('_', ' ')}.", key)
    if len(v) > maxlen:
        bad(f"Keep it under {maxlen} characters.", key)
    return v


def money(data, key, required=False, allow_negative=False, places=2):
    v = data.get(key)
    if v in (None, ""):
        if required:
            bad("Enter an amount.", key)
        return None
    try:
        d = Decimal(str(v).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        bad("Enter a number.", key)
    if not d.is_finite():
        bad("Enter a number.", key)
    if d < 0 and not allow_negative:
        bad("The amount cannot be negative.", key)
    if abs(d) >= Decimal("1e15"):
        bad("The amount is too large.", key)
    return d.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def date(data, key, required=False):
    v = data.get(key)
    if v in (None, ""):
        if required:
            bad("Choose a date (YYYY-MM-DD).", key)
        return None
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        bad("Use the date format YYYY-MM-DD.", key)


def choice(data, key, choices, default=None, required=False):
    v = data.get(key)
    if v in (None, ""):
        if required and default is None:
            bad("Choose a value.", key)
        return default
    v = str(v)
    if v not in dict(choices):
        bad("Choose one of the listed values.", key)
    return v


def currency(data, key="currency", default="USD"):
    v = (str(data.get(key) or default)).strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{3,8}", v):
        bad("Use a currency code such as USD, EUR or AED.", key)
    return v


def option(data, key, kind, required=False):
    v = data.get(key)
    if v in (None, ""):
        if required:
            bad("Choose a value.", key)
        return None
    if isinstance(v, Option):
        return v
    try:
        o = Option.objects.filter(kind=kind, pk=uuid.UUID(str(v))).first()
    except ValueError:
        o = Option.objects.filter(kind=kind, code=str(v)).first()
    if o is None:
        bad("Choose one of the listed values.", key)
    return o


def options(data, key, kind):
    vals = data.get(key) or []
    if not isinstance(vals, (list, tuple)):
        bad("Choose from the list.", key)
    return [option({key: v}, key, kind, required=True) for v in vals]


def record(model, pk, field="id"):
    try:
        obj = model.objects.filter(pk=uuid.UUID(str(pk))).first()
    except (ValueError, TypeError):
        obj = None
    if obj is None:
        bad("Unknown record.", field)
    return obj


def user_ref(data, key):
    """A staff member chosen by id or e-mail (follow-up, internal owner, reviewer)."""
    from django.contrib.auth import get_user_model

    v = data.get(key)
    if v in (None, ""):
        return None
    User = get_user_model()
    u = None
    try:
        u = User.objects.filter(pk=uuid.UUID(str(v))).first()
    except (ValueError, TypeError):
        u = User.objects.filter(email__iexact=str(v).strip()).first()
    if u is None or not u.is_staff:
        bad("Choose a staff member.", key)
    return u


def bool_of(data, key, default=False):
    v = data.get(key, default)
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "on")
    return bool(v)


# --------------------------------------------------------------------------- #
# Currency — the original amount is kept; the USD figure is stored with its rate and date
# --------------------------------------------------------------------------- #
def to_usd(amount, ccy, day):
    """(usd, rate, rate_date) — or (None, None, None) when no rate on or before `day` is on record."""
    if amount is None:
        return None, None, None
    ccy = (ccy or "USD").upper()
    day = day or today()
    if ccy == "USD":
        return Decimal(amount).quantize(CENT), Decimal("1"), day
    from apps.control.models import FxRate

    fx = FxRate.objects.filter(currency=ccy, rate_date__lte=day).order_by("-rate_date").first()
    if fx is None:
        return None, None, None
    return (Decimal(amount) * fx.rate_to_usd).quantize(CENT, rounding=ROUND_HALF_UP), fx.rate_to_usd, fx.rate_date


def stamp_usd(obj, amount, ccy, day):
    obj.total_usd, obj.fx_rate, obj.fx_date = to_usd(amount, ccy, day)


def refresh_usd(ccy: str) -> int:
    """After a new exchange rate is added: give a USD figure to the records still missing one."""
    n = 0
    for model, amount, day in ((Expense, "total", "expense_date"), (ProviderFee, "total", "occurred_on"),
                               (TechAsset, "cost", "start_date")):
        for obj in model.objects.filter(currency=ccy.upper(), total_usd__isnull=True):
            a = getattr(obj, amount)
            if a is None:
                continue
            usd, rate, rdate = to_usd(a, ccy, getattr(obj, day) or today())
            if usd is not None:
                model.objects.filter(pk=obj.pk).update(total_usd=usd, fx_rate=rate, fx_date=rdate)
                n += 1
    return n


# --------------------------------------------------------------------------- #
# Options
# --------------------------------------------------------------------------- #
def save_option(data, obj=None):
    kind = obj.kind if obj else choice(data, "kind", Option.Kind.choices, required=True)
    name_en = text(data, "name_en", 120, required=obj is None, label="English name") or (obj.name_en if obj else "")
    name_ar = text(data, "name_ar", 120) if "name_ar" in data else (obj.name_ar if obj else "")
    if obj is None:
        base = re.sub(r"[^a-z0-9]+", "-", name_en.lower()).strip("-")[:36] or "item"
        code, i = base, 2
        while Option.objects.filter(kind=kind, code=code).exists():
            code = f"{base[:33]}-{i}"
            i += 1
        obj = Option(kind=kind, code=code)
    elif Option.objects.filter(kind=kind, name_en__iexact=name_en).exclude(pk=obj.pk).exists():
        bad("This name is already in the list.", "name_en")
    if obj._state.adding and Option.objects.filter(kind=kind, name_en__iexact=name_en).exists():
        bad("This name is already in the list.", "name_en")
    obj.name_en, obj.name_ar = name_en, name_ar
    if "is_active" in data:
        obj.is_active = bool_of(data, "is_active", True)
    if "sort" in data:
        try:
            obj.sort = max(0, min(999, int(data.get("sort") or 100)))
        except (TypeError, ValueError):
            bad("Enter a whole number.", "sort")
    obj.save()
    return obj


# --------------------------------------------------------------------------- #
# Linking a fee to the operation it belongs to
# --------------------------------------------------------------------------- #
def resolve_record_ref(value):
    """(label, obj, ref) of the record a reference (INV-…, PAY-…, WD-…) points to."""
    from apps.control import refs

    v = (value or "").strip()
    if not v:
        return None
    found = refs.resolve(v)
    if not found:
        bad("No record has this reference.", "transaction_ref")
    label, qs = found
    obj = qs.first()
    if obj is None:
        bad("No record has this reference.", "transaction_ref")
    return label, obj, refs.ref(obj)


def _party_and_property(obj):
    """The investor and property a linked operation is about, when it has them."""
    user = getattr(obj, "user", None) or getattr(obj, "investor", None)
    prop = getattr(obj, "property", None)
    inv = getattr(obj, "investment", None)
    if inv is not None:
        user = user or getattr(inv, "user", None)
        prop = prop or getattr(inv, "property", None)
    from django.contrib.auth import get_user_model

    if user is not None and not isinstance(user, get_user_model()):
        user = getattr(user, "user", None)
    if prop is not None and prop.__class__.__name__ != "Property":
        prop = None
    return user, prop


# --------------------------------------------------------------------------- #
# 1 — providers, services, fees
# --------------------------------------------------------------------------- #
def save_provider(data, obj=None, by=None):
    creating = obj is None
    obj = obj or Provider(created_by=by)
    if creating or "name" in data:
        name = text(data, "name", 160, required=True, label="provider name")
        if Provider.objects.filter(name__iexact=name).exclude(pk=obj.pk).exists():
            bad("A provider with this name is already in the register.", "name")
        obj.name = name
    for f, n in (("name_ar", 160), ("account_ref", 160), ("contact_name", 160), ("contact_phone", 60)):
        if f in data:
            setattr(obj, f, text(data, f, n))
    if "website" in data:
        obj.website = text(data, "website", 200)
        if obj.website and not re.match(r"^https?://", obj.website):
            obj.website = "https://" + obj.website
    if "contact_email" in data:
        obj.contact_email = text(data, "contact_email", 254)
        if obj.contact_email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", obj.contact_email):
            bad("Enter a valid e-mail address.", "contact_email")
    if "notes" in data:
        obj.notes = text(data, "notes", 4000)
    if "category" in data:
        obj.category = option(data, "category", Option.Kind.PROVIDER_CATEGORY)
    if "integration" in data:
        obj.integration = choice(data, "integration", (("stripe", "Stripe"), ("nowpayments", "NOWPayments")), "")
    if "is_active" in data:
        obj.is_active = bool_of(data, "is_active", True)
    obj.save()
    return obj


def save_service(data, provider, obj=None):
    obj = obj or ProviderService(provider=provider)
    if obj._state.adding or "name" in data:
        name = text(data, "name", 160, required=True, label="service name")
        if ProviderService.objects.filter(provider=provider, name__iexact=name).exclude(pk=obj.pk).exists():
            bad("This provider already has a service with this name.", "name")
        obj.name = name
    for f, n in (("name_ar", 160), ("account_ref", 160), ("notes", 2000)):
        if f in data:
            setattr(obj, f, text(data, f, n))
    if "basis" in data or obj._state.adding:
        obj.basis = choice(data, "basis", labels.BASIS.items(), obj.basis or "per_transaction")
    if "platform" in data:
        obj.platform = option(data, "platform", Option.Kind.PLATFORM)
    if "legal_entity" in data:
        obj.legal_entity = option(data, "legal_entity", Option.Kind.LEGAL_ENTITY)
    if "is_active" in data:
        obj.is_active = bool_of(data, "is_active", True)
    obj.save()
    return obj


def add_rate(data, service, by=None):
    price = money(data, "price", required=True, places=4)
    pct = money(data, "percent", places=4)
    if pct is not None and pct > 100:
        bad("A percentage cannot exceed 100.", "percent")
    eff = date(data, "effective_from", required=True)
    if ServiceRate.objects.filter(service=service, effective_from=eff).exists():
        bad("A price already takes effect on this date — change that one instead.", "effective_from")
    return ServiceRate.objects.create(service=service, price=price, percent=pct, currency=currency(data),
                                      effective_from=eff, note=text(data, "note", 255), created_by=by)


SIGNED_KINDS = (ProviderFee.Kind.REFUND, ProviderFee.Kind.REVERSAL)


def save_fee(data, obj=None, by=None, origin=ProviderFee.Origin.MANUAL):
    creating = obj is None
    if creating:
        obj = ProviderFee(created_by=by, origin=origin)
    if creating or "provider" in data:
        obj.provider = record(Provider, data.get("provider"), "provider")
    if "service" in data:
        obj.service = None
        if data.get("service"):
            obj.service = record(ProviderService, data.get("service"), "service")
            if obj.service.provider_id != obj.provider_id:
                bad("This service belongs to another provider.", "service")
    if creating or "kind" in data:
        obj.kind = choice(data, "kind", ProviderFee.Kind.choices, obj.kind or ProviderFee.Kind.CHARGE)
    svc = obj.service
    if creating or "basis" in data:
        obj.basis = choice(data, "basis", labels.BASIS.items(), (svc.basis if svc else ""))
    for f, opt_kind in (("platform", Option.Kind.PLATFORM), ("legal_entity", Option.Kind.LEGAL_ENTITY)):
        if f in data:
            setattr(obj, f, option(data, f, opt_kind))
        elif creating and svc is not None:
            setattr(obj, f, getattr(svc, f))
    for f, n in (("account_ref", 160), ("description", 255), ("invoice_no", 80), ("payment_reference", 120),
                 ("notes", 4000)):
        if f in data:
            setattr(obj, f, text(data, f, n))
    if creating and not obj.account_ref and svc is not None:
        obj.account_ref = svc.account_ref
    if creating or "occurred_on" in data:
        obj.occurred_on = date(data, "occurred_on", required=True)
    for f in ("invoice_date", "due_date", "paid_date"):
        if f in data:
            setattr(obj, f, date(data, f))
    if "quantity" in data:
        obj.quantity = money(data, "quantity")
    if "unit_price" in data:
        obj.unit_price = money(data, "unit_price", places=4)
    if creating or "currency" in data:
        obj.currency = currency(data)
    if creating or "amount" in data or "tax" in data:
        amount = money(data, "amount", allow_negative=True) if "amount" in data else obj.amount
        if amount is None and obj.quantity is not None and obj.unit_price is not None:
            amount = (obj.quantity * obj.unit_price).quantize(CENT)
        if amount is None:
            bad("Enter an amount.", "amount")
        tax = money(data, "tax", allow_negative=True) if "tax" in data else (obj.tax or ZERO)
        tax = tax or ZERO
        # a refund or reversal reduces costs: stored negative whatever sign was typed
        if obj.kind in SIGNED_KINDS:
            amount, tax = -abs(amount), -abs(tax)
        elif amount < 0:
            bad("A charge cannot be negative — record a refund or a reversal instead.", "amount")
        obj.amount, obj.tax = amount, tax
        obj.total = (amount + tax).quantize(CENT)
    for f in ("gross_amount", "net_amount"):
        if f in data:
            setattr(obj, f, money(data, f))
    if obj.gross_amount is not None and obj.net_amount is None and obj.kind == ProviderFee.Kind.CHARGE:
        obj.net_amount = (obj.gross_amount - obj.total).quantize(CENT)
    if obj.gross_amount is not None and obj.net_amount is not None and obj.kind == ProviderFee.Kind.CHARGE:
        if abs(obj.gross_amount - obj.total - obj.net_amount) > CENT:
            bad("Gross amount minus the fee must equal the net amount received.", "net_amount")
    if "borne_by" in data:
        obj.borne_by = choice(data, "borne_by", ProviderFee.BorneBy.choices, ProviderFee.BorneBy.PLATFORM)
    if creating or "payment_status" in data:
        obj.payment_status = choice(data, "payment_status", ProviderFee.PaymentStatus.choices,
                                    obj.payment_status or ProviderFee.PaymentStatus.UNPAID)
    if obj.payment_status == ProviderFee.PaymentStatus.PAID and not obj.paid_date:
        bad("Enter the date it was paid.", "paid_date")
    if "source_ref" in data:
        obj.source_ref = text(data, "source_ref", 160)
    if "transaction_ref" in data:
        obj.payment = None
        obj.source_type = obj.source_id = obj.source_record_ref = ""
        found = resolve_record_ref(data.get("transaction_ref"))
        if found:
            label, target, ref = found
            obj.source_type, obj.source_id, obj.source_record_ref = label, str(target.pk), ref
            if label == "payments.payment":
                obj.payment = target
            user, prop = _party_and_property(target)
            obj.investor = obj.investor or user
            obj.property = obj.property or prop
    if "reverses" in data:
        obj.reverses = None
        if data.get("reverses"):
            orig = record(ProviderFee, data.get("reverses"), "reverses")
            if orig.provider_id != obj.provider_id or orig.pk == obj.pk:
                bad("Choose a fee of the same provider.", "reverses")
            obj.reverses = orig
    if obj.kind == ProviderFee.Kind.REVERSAL and obj.reverses is None:
        bad("Choose the fee this reverses.", "reverses")
    stamp_usd(obj, obj.total, obj.currency, obj.occurred_on)
    try:
        with transaction.atomic():
            obj.save()
    except IntegrityError:
        dup = ProviderFee.objects.filter(provider=obj.provider, source_ref=obj.source_ref).exclude(pk=obj.pk).first()
        from apps.control.refs import ref

        bad(f"This fee is already recorded ({ref(dup) if dup else obj.source_ref}) — the same source reference "
            "is never counted twice.", "source_ref")
    return obj


def fee_as_expense(fee, by):
    """Book a provider fee in the expenses register: one expense linked to it (the unified reference), so
    the cost is counted once — through the expense."""
    if fee.expense_id:
        bad("This fee is already booked as an expense.", "expense")
    if fee.total <= 0:
        bad("Only a charge can be booked as an expense.", "expense")
    with transaction.atomic():
        exp = create_expense({
            "expense_date": fee.invoice_date or fee.occurred_on, "description": fee.description or
            f"{fee.provider.name} — {fee.service.name if fee.service_id else labels.name(labels.BASIS, fee.basis)}",
            "provider": str(fee.provider_id), "platform": fee.platform_id and str(fee.platform_id),
            "legal_entity": fee.legal_entity_id and str(fee.legal_entity_id), "amount": str(fee.amount),
            "tax": str(fee.tax), "currency": fee.currency, "due_date": fee.due_date,
            "category": _category_code("provider_fees") or _category_code("technology"),
            "notes": f"Booked from provider fee {fee.invoice_no or fee.source_ref or ''}".strip(),
        }, by, source=Expense.Source.PROVIDER_FEE)
        fee.expense = exp
        fee.save(update_fields=["expense", "updated_at"])
    return exp


def _category_code(code):
    o = Option.objects.filter(kind=Option.Kind.EXPENSE_CATEGORY, code=code).first()
    return str(o.pk) if o else None


# ------------------------------------------------------------------ fee import from a file
IMPORT_COLUMNS = ("provider", "service", "date", "kind", "description", "amount", "tax", "currency", "gross", "net",
                  "invoice_no", "invoice_date", "due_date", "paid_date", "payment_status", "reference",
                  "transaction_ref", "platform", "legal_entity")


def import_template() -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(IMPORT_COLUMNS)
    w.writerow(["Stripe", "Card processing", "2026-11-30", "charge", "November card fees", "182.40", "0", "USD",
                "", "", "INV-1188", "2026-11-30", "2026-12-15", "", "unpaid", "stripe-inv-1188", "", "", ""])
    return buf.getvalue().encode("utf-8-sig")


def import_fees(raw: bytes, by, dry_run=False):
    """CSV of fees (see IMPORT_COLUMNS). Each line's `reference` is its source reference: a line already
    recorded is skipped, never counted twice. Returns what was created / skipped / refused, line by line."""
    try:
        textdata = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        bad("Save the file as CSV (UTF-8).", "file")
    reader = csv.DictReader(io.StringIO(textdata))
    if not reader.fieldnames or not {"provider", "date", "amount"} <= {(h or "").strip().lower() for h in reader.fieldnames}:
        bad("The file needs at least the columns provider, date and amount — download the template.", "file")
    batch = uuid.uuid4().hex[:12]
    created, skipped, errors = [], [], []
    providers = {p.name.lower(): p for p in Provider.objects.all()}
    for i, row in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        if not any(row.values()):
            continue
        if i > 5001:
            errors.append({"line": i, "error": "Only the first 5,000 lines are read — split the file."})
            break
        p = providers.get(row.get("provider", "").lower())
        if p is None:
            errors.append({"line": i, "error": f"Unknown provider “{row.get('provider', '')}” — add it to the register first."})
            continue
        ref = row.get("reference", "")
        if ref and ProviderFee.objects.filter(provider=p, source_ref=ref).exists():
            skipped.append({"line": i, "reference": ref})
            continue
        svc = None
        if row.get("service"):
            svc = ProviderService.objects.filter(provider=p, name__iexact=row["service"]).first()
            if svc is None:
                errors.append({"line": i, "error": f"Unknown service “{row['service']}” for {p.name}."})
                continue
        data = {"provider": str(p.pk), "service": str(svc.pk) if svc else "", "occurred_on": row.get("date"),
                "kind": row.get("kind") or "charge", "description": row.get("description", ""),
                "amount": row.get("amount"), "tax": row.get("tax") or "0", "currency": row.get("currency") or "USD",
                "gross_amount": row.get("gross"), "net_amount": row.get("net"), "invoice_no": row.get("invoice_no", ""),
                "invoice_date": row.get("invoice_date"), "due_date": row.get("due_date"),
                "paid_date": row.get("paid_date"), "payment_status": row.get("payment_status") or "unpaid",
                "source_ref": ref}
        if row.get("transaction_ref"):
            data["transaction_ref"] = row["transaction_ref"]
        for f, kind in (("platform", Option.Kind.PLATFORM), ("legal_entity", Option.Kind.LEGAL_ENTITY)):
            if row.get(f):
                o = Option.objects.filter(kind=kind).filter(Q(name_en__iexact=row[f]) | Q(code=row[f])).first()
                if o is None:
                    errors.append({"line": i, "error": f"Unknown {f.replace('_', ' ')} “{row[f]}”."})
                    break
                data[f] = str(o.pk)
        else:
            try:
                with transaction.atomic():
                    fee = save_fee(data, by=by, origin=ProviderFee.Origin.FILE)
                    fee.import_batch = batch
                    fee.save(update_fields=["import_batch"])
                    if dry_run:
                        raise _DryRun
                created.append({"line": i, "id": str(fee.pk)})
            except _DryRun:
                created.append({"line": i, "id": None})
            except ValidationError as e:
                errors.append({"line": i, "error": _first_error(e)})
    return {"batch": batch if not dry_run else None, "created": len(created), "skipped": skipped,
            "errors": errors, "dry_run": dry_run}


class _DryRun(Exception):
    pass


def _first_error(e: ValidationError) -> str:
    d = e.detail
    if isinstance(d, dict):
        k, v = next(iter(d.items()))
        v = v[0] if isinstance(v, list) else v
        return f"{k}: {v}"
    return str(d[0] if isinstance(d, list) else d)


# ------------------------------------------------------------------ automatic import (integrations)
def import_from_gateways(by=None, since: dt.date | None = None, limit: int = 500):
    """Fees of card payments read from Stripe (the balance transaction of each succeeded charge). Each is
    recorded once (source reference = the balance transaction id). NOWPayments reports no fee in its
    payment notifications, so its fees come from its statement (file import)."""
    from apps.payments.models import Payment

    stripe_p = Provider.objects.filter(integration="stripe").first()
    out = {"stripe": {"created": 0, "skipped": 0, "errors": []}}
    key = getattr(settings, "STRIPE_SECRET_KEY", "") or ""
    if stripe_p is None:
        out["stripe"]["errors"].append("No provider is set to read fees from Stripe.")
        return out
    if not key:
        out["stripe"]["errors"].append("Stripe is not configured on this server.")
        return out
    try:
        import stripe
    except ImportError:  # pragma: no cover
        out["stripe"]["errors"].append("The Stripe library is not installed.")
        return out
    stripe.api_key = key
    qs = Payment.objects.filter(provider="stripe", status="succeeded").exclude(stripe_payment_intent_id="")
    if since:
        qs = qs.filter(created_at__date__gte=since)
    done = set(ProviderFee.objects.filter(provider=stripe_p, source_type="payments.payment")
               .values_list("source_id", flat=True))
    svc = stripe_p.services.filter(is_active=True).order_by("created_at").first()
    for pay in qs.order_by("-created_at")[:limit]:
        if str(pay.pk) in done:
            out["stripe"]["skipped"] += 1
            continue
        try:
            pi = stripe.PaymentIntent.retrieve(pay.stripe_payment_intent_id, expand=["latest_charge.balance_transaction"])
            charge = pi.get("latest_charge") if hasattr(pi, "get") else pi.latest_charge
            bt = charge.get("balance_transaction") if charge else None
            if not bt or isinstance(bt, str):
                out["stripe"]["errors"].append(f"{pay.pk}: no balance transaction yet")
                continue
            ccy = str(bt["currency"]).upper()
            fee = Decimal(bt["fee"]) / 100
            gross = Decimal(bt["amount"]) / 100
            net = Decimal(bt["net"]) / 100
            when = dt.datetime.fromtimestamp(int(bt["created"]), tz=dt.timezone.utc).date()
            save_fee({"provider": str(stripe_p.pk), "service": str(svc.pk) if svc else "", "occurred_on": when,
                      "kind": "charge", "description": "Card processing fee", "amount": str(fee), "tax": "0",
                      "currency": ccy, "gross_amount": str(gross), "net_amount": str(net),
                      "payment_status": "deducted", "source_ref": str(bt["id"]),
                      "transaction_ref": str(pay.pk), "borne_by": "platform"},
                     by=by, origin=ProviderFee.Origin.AUTO)
            out["stripe"]["created"] += 1
        except ValidationError as e:
            msg = _first_error(e)
            if "already recorded" in msg:
                out["stripe"]["skipped"] += 1
            else:
                out["stripe"]["errors"].append(f"{pay.pk}: {msg}")
        except Exception as e:  # noqa: BLE001 - one payment failing never stops the rest
            log.warning("stripe fee import failed for %s: %s", pay.pk, e)
            out["stripe"]["errors"].append(f"{pay.pk}: {e.__class__.__name__}")
    return out


def estimate_usage(service, start, end):
    """For a per-verification service (Sumsub): verifications completed in the period × the agreed price
    then in force — what the invoice should come to, to check it against."""
    from apps.kyc.models import UserKYC

    # a check Sumsub reviewed in the period (approved or rejected) — what it bills per verification
    n = UserKYC.objects.exclude(sumsub_applicant_id="").filter(
        Q(approved_at__date__gte=start, approved_at__date__lte=end) |
        Q(rejected_at__date__gte=start, rejected_at__date__lte=end)).count()
    rate = service.rate_on(end)
    if rate is None:
        return {"count": n, "price": None, "estimate": None, "currency": None}
    return {"count": n, "price": str(rate.price), "currency": rate.currency,
            "estimate": str((rate.price * n).quantize(CENT))}


# --------------------------------------------------------------------------- #
# 2 — technical assets
# --------------------------------------------------------------------------- #
def _alert_days(data, key="alert_days"):
    v = data.get(key)
    if v in (None, "", []):
        return []
    if isinstance(v, str):
        v = [x for x in re.split(r"[,\s]+", v) if x]
    try:
        days = sorted({int(x) for x in v}, reverse=True)
    except (TypeError, ValueError):
        bad("Enter whole numbers of days, e.g. 30, 15, 7.", key)
    if any(d < 1 or d > 365 for d in days):
        bad("Each reminder is between 1 and 365 days before the date.", key)
    return days[:6]


def save_asset(data, obj=None, by=None):
    creating = obj is None
    obj = obj or TechAsset(created_by=by)
    if creating or "name" in data:
        obj.name = text(data, "name", 200, required=True, label="asset name")
    for f, n in (("name_ar", 200), ("description", 4000), ("admins", 2000), ("provider_contact", 255),
                 ("subscription_no", 120), ("cancel_note", 255), ("secrets_location", 255), ("secrets_access", 2000),
                 ("backup_responsible", 160), ("backup_location", 255), ("backup_frequency", 80), ("notes", 4000)):
        if f in data:
            setattr(obj, f, text(data, f, n))
    if "management_url" in data:
        obj.management_url = text(data, "management_url", 200)
        if obj.management_url and not re.match(r"^https?://", obj.management_url):
            obj.management_url = "https://" + obj.management_url
    _no_secret(obj)
    if "category" in data:
        obj.category = option(data, "category", Option.Kind.ASSET_CATEGORY)
    if "provider" in data:
        obj.provider = record(Provider, data["provider"], "provider") if data.get("provider") else None
    if "owner_entity" in data:
        obj.owner_entity = option(data, "owner_entity", Option.Kind.LEGAL_ENTITY)
    if "criticality" in data:
        obj.criticality = choice(data, "criticality", TechAsset.Criticality.choices, TechAsset.Criticality.MEDIUM)
    for f in ("internal_owner", "follow_up"):
        if f in data:
            setattr(obj, f, user_ref(data, f))
    for f in ("start_date", "end_date", "renewal_date", "last_restore_test"):
        if f in data:
            setattr(obj, f, date(data, f))
    if obj.start_date and obj.end_date and obj.end_date < obj.start_date:
        bad("The end date is before the start date.", "end_date")
    if "billing_cycle" in data:
        obj.billing_cycle = choice(data, "billing_cycle", TechAsset.Cycle.choices, TechAsset.Cycle.ANNUAL)
    if "cost" in data:
        obj.cost = money(data, "cost")
    if creating or "currency" in data:
        obj.currency = currency(data)
    if "auto_renew" in data:
        obj.auto_renew = bool_of(data, "auto_renew")
    if "cancel_before_renewal" in data:
        obj.cancel_before_renewal = bool_of(data, "cancel_before_renewal")
    if "alert_days" in data:
        obj.alert_days = _alert_days(data)
    if "last_restore_result" in data:
        obj.last_restore_result = choice(data, "last_restore_result", TechAsset.RestoreResult.choices, "") or ""
    if "status" in data:
        obj.status = choice(data, "status", TechAsset.Status.choices, obj.status)
    stamp_usd(obj, obj.cost, obj.currency, obj.start_date or today())
    obj.save()
    if "platforms" in data:
        obj.platforms.set(options(data, "platforms", Option.Kind.PLATFORM))
    return obj


_SECRET_RE = re.compile(r"(-----BEGIN [A-Z ]*PRIVATE KEY-----|\bsk_(live|test)_[0-9A-Za-z]{10,}|\bAKIA[0-9A-Z]{16}\b|"
                        r"\bghp_[0-9A-Za-z]{30,}|\bxox[baprs]-[0-9A-Za-z-]{10,}|\b0x[0-9a-fA-F]{64}\b|"
                        r"(password|passwd|pwd|secret|api[_ -]?key|token)\s*[:=]\s*\S{6,})", re.I)


def _no_secret(asset):
    """Secrets are never written here — only where they are kept. A field that looks like a password or a
    key is refused before it is saved (and so before it reaches the audit trail)."""
    for f in ("description", "admins", "provider_contact", "secrets_location", "secrets_access", "notes",
              "backup_location", "subscription_no", "cancel_note"):
        if _SECRET_RE.search(getattr(asset, f) or ""):
            bad("This looks like a password or a secret key. Keep secrets in the password vault and write here "
                "only where they are kept and who may open them.", f)


def renewal_state(asset, on=None):
    on = on or today()
    if asset.status in (TechAsset.Status.CANCELLED, TechAsset.Status.SUSPENDED):
        return "closed"
    d = asset.next_date
    if d is None:
        return "none"
    if d < on:
        return "overdue"
    window = max(asset.alert_days or RegisterSettings.get().alert_days or [30])
    return "due_soon" if (d - on).days <= window else "ok"


def monthly_cost_usd(asset) -> Decimal | None:
    """The asset's cost spread per month in USD (subscriptions only; one-time and usage-based are not
    commitments)."""
    if asset.total_usd is None or asset.status in (TechAsset.Status.CANCELLED,):
        return None
    months = {"monthly": 1, "quarterly": 3, "annual": 12}.get(asset.billing_cycle)
    if asset.billing_cycle == "multi_year":
        if asset.start_date and asset.end_date:
            months = max(1, (asset.end_date.year - asset.start_date.year) * 12 + asset.end_date.month - asset.start_date.month)
        else:
            months = 24
    if not months:
        return None
    return (asset.total_usd / months).quantize(CENT)


def commitments():
    """Monthly and annual technical commitments in USD, and what could not be counted."""
    monthly, missing, one_time = ZERO, [], ZERO
    for a in TechAsset.objects.exclude(status=TechAsset.Status.CANCELLED):
        if a.billing_cycle in ("one_time", "usage"):
            continue
        m = monthly_cost_usd(a)
        if m is None:
            if a.cost is not None or a.billing_cycle:
                missing.append(str(a.pk))
            continue
        monthly += m
    return {"monthly_usd": str(monthly.quantize(CENT)), "annual_usd": str((monthly * 12).quantize(CENT)),
            "not_counted": missing}


def add_event(asset, data, by):
    kind = choice(data, "kind", AssetEvent.Kind.choices, required=True)
    happened = date(data, "happened_on") or today()
    ev = AssetEvent(asset=asset, kind=kind, happened_on=happened, note=text(data, "note", 4000), created_by=by,
                    responsible=user_ref(data, "responsible") or by)
    with transaction.atomic():
        if kind == AssetEvent.Kind.RENEWED:
            ev.new_renewal_date = date(data, "new_renewal_date")
            ev.new_end_date = date(data, "new_end_date")
            if not (ev.new_renewal_date or ev.new_end_date):
                bad("Enter the new renewal date or the new end date.", "new_renewal_date")
            for d in (ev.new_renewal_date, ev.new_end_date):
                if d and d <= happened:
                    bad("The new date must be after the renewal.", "new_renewal_date")
            ev.amount = money(data, "amount")
            ev.currency = currency(data, "currency", asset.currency)
            if ev.new_renewal_date:
                asset.renewal_date = ev.new_renewal_date
            if ev.new_end_date:
                asset.end_date = ev.new_end_date
            if asset.status == TechAsset.Status.DUE:
                asset.status = TechAsset.Status.ACTIVE
            if ev.amount and bool_of(data, "book_expense"):
                ev.expense = create_expense({
                    "expense_date": happened, "description": f"Renewal — {asset.name}",
                    "provider": asset.provider_id and str(asset.provider_id),
                    "legal_entity": asset.owner_entity_id and str(asset.owner_entity_id),
                    "platform": (asset.platforms.first().pk if asset.platforms.count() == 1 else None),
                    "amount": str(ev.amount), "currency": ev.currency, "category": _category_code("technology"),
                    "due_date": date(data, "due_date"),
                }, by, source=Expense.Source.ASSET)
        elif kind == AssetEvent.Kind.RESTORE_TEST:
            ev.restore_result = choice(data, "restore_result", TechAsset.RestoreResult.choices, required=True)
            asset.last_restore_test, asset.last_restore_result = happened, ev.restore_result
        elif kind == AssetEvent.Kind.SUSPENDED:
            asset.status = TechAsset.Status.SUSPENDED
        elif kind == AssetEvent.Kind.CANCELLED:
            asset.status = TechAsset.Status.CANCELLED
            if not ev.note:
                bad("Say why it was cancelled.", "note")
        elif kind == AssetEvent.Kind.REACTIVATED:
            asset.status = TechAsset.Status.ACTIVE
        if kind in (AssetEvent.Kind.CHANGED, AssetEvent.Kind.ACTION, AssetEvent.Kind.NOTE) and not ev.note:
            bad("Describe what was done.", "note")
        ev.save()
        asset.save()
        resolve_stale_alerts()
    return ev


# --------------------------------------------------------------------------- #
# 3 — expenses
# --------------------------------------------------------------------------- #
def next_expense_number(day: dt.date) -> str:
    prefix = f"EXP-{day.year}-"
    last = (Expense.objects.filter(number__startswith=prefix).order_by("-number").values_list("number", flat=True)
            .first())
    n = int(last.rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}{n:04d}"


def _expense_fields(exp, data, creating):
    if creating or "description" in data:
        exp.description = text(data, "description", 255, required=True, label="description")
    if creating or "expense_date" in data:
        exp.expense_date = date(data, "expense_date") or today()
    if "category" in data:
        exp.category = option(data, "category", Option.Kind.EXPENSE_CATEGORY)
    if "provider" in data:
        exp.provider = record(Provider, data["provider"], "provider") if data.get("provider") else None
    if "payee" in data:
        exp.payee = text(data, "payee", 200)
    if "requested_by" in data:
        exp.requested_by = user_ref(data, "requested_by")
    for f, kind in (("platform", Option.Kind.PLATFORM), ("legal_entity", Option.Kind.LEGAL_ENTITY),
                    ("department", Option.Kind.DEPARTMENT)):
        if f in data:
            setattr(exp, f, option(data, f, kind))
    if "property" in data:
        from apps.properties.models import Property

        exp.property = None
        if data.get("property"):
            exp.property = (Property.objects.filter(slug=str(data["property"])).first()
                            or record(Property, data["property"], "property"))
    if "project" in data:
        from apps.control.models import Project

        exp.project = record(Project, data["project"], "project") if data.get("project") else None
    if creating or "currency" in data:
        exp.currency = currency(data)
    if creating or "amount" in data or "tax" in data:
        amount = money(data, "amount", required=creating) if "amount" in data else exp.amount
        if amount is None:
            bad("Enter an amount.", "amount")
        if amount <= 0:
            bad("Enter an amount above zero.", "amount")
        tax = money(data, "tax") if "tax" in data else exp.tax
        exp.amount, exp.tax = amount, (tax or ZERO)
        exp.total = (exp.amount + exp.tax).quantize(CENT)
    if "due_date" in data:
        exp.due_date = date(data, "due_date")
    if "payment_method" in data:
        exp.payment_method = choice(data, "payment_method", PaymentMethod.choices, "") or ""
    for f, n in (("notes", 4000), ("allocation_basis", 255)):
        if f in data:
            setattr(exp, f, text(data, f, n))
    if exp.total is not None and exp.paid_amount and exp.total < exp.paid_amount:
        bad("The total cannot be less than what has already been paid.", "amount")
    stamp_usd(exp, exp.total, exp.currency, exp.expense_date)


def parse_allocations(total, ccy, rows, basis):
    """A shared expense split across platforms / legal entities: [(platform, entity, percent, amount)].
    The parts must add up to the expense — by percentage (to 100 %) or by amount (to the total)."""
    if not isinstance(rows, list) or len(rows) > 20:
        bad("List up to 20 parts.", "allocations")
    if not basis:
        bad("Say on what basis the expense is shared (e.g. by revenue, by users, equally).", "allocation_basis")
    parsed = []
    for i, r in enumerate(rows):
        if not isinstance(r, dict):
            bad("Each part needs a platform or entity and a share.", "allocations")
        plat = option(r, "platform", Option.Kind.PLATFORM)
        ent = option(r, "legal_entity", Option.Kind.LEGAL_ENTITY)
        if plat is None and ent is None:
            bad(f"Part {i + 1}: choose a platform or a legal entity.", "allocations")
        pct = money(r, "percent", places=4)
        amt = money(r, "amount")
        if pct is None and amt is None:
            bad(f"Part {i + 1}: enter a percentage or an amount.", "allocations")
        parsed.append([plat, ent, pct, amt])
    if all(p[2] is not None for p in parsed):
        total_pct = sum(p[2] for p in parsed)
        if abs(total_pct - 100) > Decimal("0.01"):
            bad(f"The parts add up to {total_pct.normalize():f} % — they must add up to 100 %.", "allocations")
        running = ZERO
        for idx, p in enumerate(parsed):
            p[3] = (total * p[2] / 100).quantize(CENT) if idx < len(parsed) - 1 else (total - running)
            running += p[3]
    elif all(p[3] is not None for p in parsed):
        total_amt = sum(p[3] for p in parsed)
        if total_amt != total:
            bad(f"The parts add up to {total_amt} {ccy} — they must add up to the expense total "
                f"({total} {ccy}).", "allocations")
        for p in parsed:
            p[2] = (p[3] / total * 100).quantize(Decimal("0.0001"))
    else:
        bad("Give every part as a percentage, or every part as an amount.", "allocations")
    return parsed


def _set_allocations(exp, rows, basis):
    """With no split, the expense is borne 100 % by its own platform and entity."""
    parsed = parse_allocations(exp.total, exp.currency, rows, basis) if rows else None
    ExpenseAllocation.objects.filter(expense=exp).delete()
    if not parsed:
        ExpenseAllocation.objects.create(expense=exp, platform=exp.platform, legal_entity=exp.legal_entity,
                                         percent=Decimal("100"), amount=exp.total)
        return
    for plat, ent, pct, amt in parsed:
        ExpenseAllocation.objects.create(expense=exp, platform=plat, legal_entity=ent, percent=pct, amount=amt)


def create_expense(data, by, source=Expense.Source.MANUAL, recurring=None):
    with transaction.atomic():
        exp = Expense(created_by=by, source=source, recurring=recurring, requested_by=by)
        _expense_fields(exp, data, creating=True)
        if exp.category is None and source == Expense.Source.MANUAL:
            bad("Choose a category.", "category")
        for _ in range(5):
            exp.number = next_expense_number(exp.expense_date)
            try:
                with transaction.atomic():
                    exp.save()
                break
            except IntegrityError:
                continue
        else:  # pragma: no cover
            bad("Could not number the expense — try again.")
        _set_allocations(exp, data.get("allocations"), exp.allocation_basis)
    return exp


EDITABLE = (Expense.Status.DRAFT, Expense.Status.IN_REVIEW)
PAYABLE = (Expense.Status.APPROVED, Expense.Status.PARTLY_PAID)
CORRECTABLE = (Expense.Status.APPROVED, Expense.Status.PARTLY_PAID, Expense.Status.PAID)
TRACKED = ("description", "expense_date", "category_id", "provider_id", "payee", "platform_id", "legal_entity_id",
           "department_id", "property_id", "project_id", "amount", "tax", "total", "currency", "due_date",
           "payment_method", "notes", "allocation_basis")


MATERIAL = ("amount", "tax", "total", "currency", "payee", "provider_id", "platform_id", "legal_entity_id",
            "allocations")


def _mark_editor(exp, by):
    if by is not None and str(by.pk) not in (exp.editors or []):
        exp.editors = [*(exp.editors or []), str(by.pk)]


def update_expense(exp, data, by, reason=""):
    """A draft or an expense under review is edited freely. Once approved, a change is a correction:
    its reason is required and kept with the expense; a change of the total sends it back for approval."""
    if exp.status in (Expense.Status.REJECTED, Expense.Status.CANCELLED):
        bad("A rejected or cancelled expense cannot be changed — create a new one.")
    correcting = exp.status in CORRECTABLE
    reason = (reason or "").strip()
    if correcting and not reason:
        bad("Give the reason for the correction.", "reason")
    with transaction.atomic():
        exp = Expense.objects.select_for_update().get(pk=exp.pk)
        before = {f: getattr(exp, f) for f in TRACKED}
        old_total = exp.total
        _expense_fields(exp, data, creating=False)
        changed = {f: {"before": _j(before[f]), "after": _j(getattr(exp, f))} for f in TRACKED
                   if before[f] != getattr(exp, f)}
        split_before = _current_split(exp)
        if changed or "allocations" in data:
            _mark_editor(exp, by)
        if correcting and changed and exp.total != old_total:
            _apply_payment_status(exp)
        exp.save()
        if "allocations" in data or any(k in changed for k in ("total", "platform_id", "legal_entity_id")):
            rows = data.get("allocations") if "allocations" in data else _current_split(exp)
            _set_allocations(exp, rows, exp.allocation_basis)
            if _current_split(exp) != split_before:
                changed["allocations"] = {"before": split_before, "after": _current_split(exp)}
        # what was approved is what is paid: a change of the amount, currency, payee, provider or split
        # sends an approved expense back for approval
        if (correcting and exp.status in PAYABLE and any(k in changed for k in MATERIAL)):
            exp.status = Expense.Status.IN_REVIEW
            exp.approved_by, exp.approved_at = None, None
            exp.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])
            ExpenseDecision.objects.create(expense=exp, action=ExpenseDecision.Action.RETURNED, by=by,
                                           by_label=_who(by), note=f"Corrected after approval: {reason}",
                                           amount_usd=exp.total_usd)
        if correcting and changed:
            ExpenseCorrection.objects.create(expense=exp, changes=changed, reason=reason, by=by)
    return exp


def _current_split(exp):
    rows = list(exp.allocations.all())
    if len(rows) <= 1:
        return []
    return [{"platform": r.platform_id and str(r.platform_id), "legal_entity": r.legal_entity_id and
             str(r.legal_entity_id), "percent": str(r.percent)} for r in rows]


def _j(v):
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    if isinstance(v, (Decimal, uuid.UUID)):
        return str(v)
    return v


def _who(user):
    return getattr(user, "email", "") or ""


def submit_expense(exp, by):
    if exp.status != Expense.Status.DRAFT:
        bad("Only a draft is sent for review.")
    if exp.category_id is None:
        bad("Choose a category before sending it for review.", "category")
    exp.status, exp.submitted_at = Expense.Status.IN_REVIEW, timezone.now()
    exp.save(update_fields=["status", "submitted_at", "updated_at"])
    ExpenseDecision.objects.create(expense=exp, action=ExpenseDecision.Action.SUBMITTED, by=by, by_label=_who(by),
                                   amount_usd=exp.total_usd)
    return exp


def rule_for(amount_usd):
    for r in ApprovalRule.objects.prefetch_related("roles").order_by("min_usd"):
        if amount_usd >= r.min_usd and (r.max_usd is None or amount_usd <= r.max_usd):
            return r
    return None


def can_approve(exp, user, grant):
    """(allowed, reason) — the approval path by role and amount, and maker ≠ checker."""
    if not grant.reg("expenses", "approve"):
        return False, "Your role cannot approve expenses."
    if exp.total_usd is None:
        return False, (f"No exchange rate for {exp.currency} on or before {exp.expense_date} — add one in "
                       "Exchange rates so the approval limit can be applied.")
    rule = rule_for(exp.total_usd)
    makers = {exp.created_by_id, exp.requested_by_id} - {None}
    makers |= {str(x) for x in (exp.editors or [])}
    makers = {str(x) for x in makers}
    if (rule is None or rule.separate_maker) and str(user.pk) in makers:
        return False, "The person who entered or requested this expense cannot approve it."
    if rule is not None:
        codes = {r.code for r in rule.roles.all()}
        if codes and grant.role_code not in codes and not user.is_superuser:
            return False, ("An expense of this amount is approved by: " +
                           ", ".join(sorted(r.name_en for r in rule.roles.all())) + ".")
    return True, ""


def approve_expense(exp, by, grant, note=""):
    with transaction.atomic():
        exp = Expense.objects.select_for_update().get(pk=exp.pk)
        if exp.status != Expense.Status.IN_REVIEW:
            bad("Only an expense under review can be approved.")
        ok, why = can_approve(exp, by, grant)
        if not ok:
            raise PermissionDenied(why)
        exp.status, exp.approved_by, exp.approved_at = Expense.Status.APPROVED, by, timezone.now()
        _apply_payment_status(exp)
        exp.save()
        ExpenseDecision.objects.create(expense=exp, action=ExpenseDecision.Action.APPROVED, by=by, by_label=_who(by),
                                       role=grant.role_code, note=note, amount_usd=exp.total_usd)
    return exp


def reject_expense(exp, by, grant, reason):
    if not (reason or "").strip():
        bad("Give the reason for the rejection.", "reason")
    if not grant.reg("expenses", "approve"):
        raise PermissionDenied("Your role cannot reject expenses.")
    with transaction.atomic():
        exp = Expense.objects.select_for_update().get(pk=exp.pk)
        if exp.status != Expense.Status.IN_REVIEW:
            bad("Only an expense under review can be rejected.")
        exp.status, exp.decision_reason = Expense.Status.REJECTED, reason.strip()
        exp.save(update_fields=["status", "decision_reason", "updated_at"])
        _release_fees(exp)
        ExpenseDecision.objects.create(expense=exp, action=ExpenseDecision.Action.REJECTED, by=by, by_label=_who(by),
                                       role=grant.role_code, note=reason.strip(), amount_usd=exp.total_usd)
    return exp


def return_expense(exp, by, grant, note):
    if not grant.reg("expenses", "approve"):
        raise PermissionDenied("Your role cannot return expenses.")
    if exp.status != Expense.Status.IN_REVIEW:
        bad("Only an expense under review can be returned to draft.")
    exp.status = Expense.Status.DRAFT
    exp.save(update_fields=["status", "updated_at"])
    ExpenseDecision.objects.create(expense=exp, action=ExpenseDecision.Action.RETURNED, by=by, by_label=_who(by),
                                   role=grant.role_code, note=(note or "").strip())
    return exp


def cancel_expense(exp, by, grant, reason):
    if not (reason or "").strip():
        bad("Give the reason for the cancellation.", "reason")
    if exp.status in (Expense.Status.CANCELLED, Expense.Status.REJECTED, Expense.Status.PAID):
        bad("This expense can no longer be cancelled.")
    if exp.payments.exists():
        bad("Payments were recorded against it — reverse them first.")
    if exp.status == Expense.Status.APPROVED and not grant.reg("expenses", "approve"):
        raise PermissionDenied("Only a role that approves expenses can cancel an approved one.")
    exp.status, exp.decision_reason = Expense.Status.CANCELLED, reason.strip()
    exp.save(update_fields=["status", "decision_reason", "updated_at"])
    _release_fees(exp)
    ExpenseDecision.objects.create(expense=exp, action=ExpenseDecision.Action.CANCELLED, by=by, by_label=_who(by),
                                   role=grant.role_code, note=reason.strip())
    return exp


def _release_fees(exp):
    """A rejected or cancelled expense no longer carries the provider fees booked into it: they count again as
    provider costs (and can be booked again), so no cost silently drops out of the figures."""
    ProviderFee.objects.filter(expense=exp).update(expense=None, updated_at=timezone.now())


def _apply_payment_status(exp):
    paid = exp.payments.aggregate(s=Sum("amount"))["s"] or ZERO if exp.pk else ZERO
    exp.paid_amount = paid
    if exp.status in (Expense.Status.APPROVED, Expense.Status.PARTLY_PAID, Expense.Status.PAID):
        if paid <= 0:
            exp.status, exp.paid_date = Expense.Status.APPROVED, None
        elif paid < exp.total:
            exp.status, exp.paid_date = Expense.Status.PARTLY_PAID, None
        else:
            exp.status = Expense.Status.PAID
            last = exp.payments.order_by("-paid_on").first()
            exp.paid_date = last.paid_on if last else today()


def record_payment(exp, data, by):
    from apps.control.models import PlatformBankAccount

    with transaction.atomic():
        exp = Expense.objects.select_for_update().get(pk=exp.pk)
        if exp.status not in PAYABLE:
            bad("Only an approved expense is paid.")
        amount = money(data, "amount", required=True)
        if amount <= 0:
            bad("Enter an amount above zero.", "amount")
        if amount > exp.remaining:
            bad(f"Only {exp.remaining} {exp.currency} remains to be paid.", "amount")
        paid_on = date(data, "paid_on", required=True)
        if paid_on > today():
            bad("A payment cannot be dated in the future.", "paid_on")
        acct = None
        if data.get("account"):
            acct = PlatformBankAccount.objects.filter(pk=record(PlatformBankAccount, data["account"], "account").pk).first()
        pay = ExpensePayment.objects.create(
            expense=exp, paid_on=paid_on, amount=amount,
            method=choice(data, "method", PaymentMethod.choices, PaymentMethod.BANK_TRANSFER),
            account=acct, account_text=text(data, "account_text", 160), reference=text(data, "reference", 120),
            note=text(data, "note", 255), recorded_by=by)
        if not exp.payment_method:
            exp.payment_method = pay.method
        _apply_payment_status(exp)
        exp.save()
    return pay


def reverse_payment(exp, payment_id, by, grant, reason):
    if not grant.reg("expenses", "approve"):
        raise PermissionDenied("Only a role that approves expenses can reverse a payment.")
    if not (reason or "").strip():
        bad("Give the reason for reversing the payment.", "reason")
    with transaction.atomic():
        exp = Expense.objects.select_for_update().get(pk=exp.pk)
        pay = exp.payments.filter(pk=payment_id).first()
        if pay is None:
            raise NotFound("Unknown payment.")
        ExpenseCorrection.objects.create(expense=exp, reason=reason.strip(), by=by, changes={"payment": {
            "before": {"paid_on": pay.paid_on.isoformat(), "amount": str(pay.amount), "reference": pay.reference},
            "after": None}})
        pay.delete()
        _apply_payment_status(exp)
        exp.save()
    return exp


FREQ_MONTHS = {"monthly": 1, "quarterly": 3, "annual": 12}


def add_months(d: dt.date, months: int) -> dt.date:
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def save_recurring(data, obj=None, by=None):
    creating = obj is None
    obj = obj or RecurringExpense(created_by=by)
    if creating or "description" in data:
        obj.description = text(data, "description", 255, required=True, label="description")
    if "category" in data:
        obj.category = option(data, "category", Option.Kind.EXPENSE_CATEGORY)
    if creating and obj.category is None:
        bad("Choose a category.", "category")
    if "provider" in data:
        obj.provider = record(Provider, data["provider"], "provider") if data.get("provider") else None
    if "payee" in data:
        obj.payee = text(data, "payee", 200)
    for f, kind in (("platform", Option.Kind.PLATFORM), ("legal_entity", Option.Kind.LEGAL_ENTITY),
                    ("department", Option.Kind.DEPARTMENT)):
        if f in data:
            setattr(obj, f, option(data, f, kind))
    if creating or "amount" in data:
        obj.amount = money(data, "amount", required=True)
        if obj.amount <= 0:
            bad("Enter an amount above zero.", "amount")
    if "tax" in data:
        obj.tax = money(data, "tax") or ZERO
    if creating or "currency" in data:
        obj.currency = currency(data)
    if creating or "frequency" in data:
        obj.frequency = choice(data, "frequency", RecurringExpense.Frequency.choices, "monthly")
    if creating or "next_date" in data:
        obj.next_date = date(data, "next_date", required=True)
    if "end_date" in data:
        obj.end_date = date(data, "end_date")
    if obj.end_date and obj.end_date < obj.next_date:
        bad("The end date is before the next date.", "end_date")
    if "due_after_days" in data:
        try:
            obj.due_after_days = max(0, min(365, int(data.get("due_after_days") or 0)))
        except (TypeError, ValueError):
            bad("Enter a whole number of days.", "due_after_days")
    if "allocation_basis" in data:
        obj.allocation_basis = text(data, "allocation_basis", 255)
    if "allocations" in data:
        rows = data.get("allocations") or []
        if rows:
            parse_allocations(obj.amount + (obj.tax or ZERO), obj.currency, rows, obj.allocation_basis)
        obj.allocations = rows
    if "is_active" in data:
        obj.is_active = bool_of(data, "is_active", True)
    obj.save()
    return obj


def generate_recurring(on=None, by=None) -> list:
    """Create the drafts of every recurring expense whose date has come (catching up missed periods)."""
    on = on or today()
    made = []
    for r in RecurringExpense.objects.filter(is_active=True, next_date__lte=on):
        try:
            made += _generate_one(r, on, by)
        except Exception:  # noqa: BLE001 - one broken schedule never stops the others (or the alerts)
            log.exception("recurring expense %s could not be generated", r.pk)
    return made


def _generate_one(r, on, by) -> list:
    made = []
    with transaction.atomic():
        r = RecurringExpense.objects.select_for_update().get(pk=r.pk)
        guard = 0
        while r.is_active and r.next_date <= on and guard < 36:
            guard += 1
            if r.end_date and r.next_date > r.end_date:
                r.is_active = False
                break
            exp = create_expense({
                "expense_date": r.next_date, "description": r.description,
                "category": r.category_id and str(r.category_id), "provider": r.provider_id and str(r.provider_id),
                "payee": r.payee, "platform": r.platform_id and str(r.platform_id),
                "legal_entity": r.legal_entity_id and str(r.legal_entity_id),
                "department": r.department_id and str(r.department_id), "amount": str(r.amount),
                "tax": str(r.tax), "currency": r.currency,
                "due_date": r.next_date + dt.timedelta(days=r.due_after_days),
                "allocations": r.allocations, "allocation_basis": r.allocation_basis,
            }, by or r.created_by, source=Expense.Source.RECURRING, recurring=r)
            made.append(exp.number)
            r.next_date = add_months(r.next_date, FREQ_MONTHS[r.frequency])
        if r.end_date and r.next_date > r.end_date:
            r.is_active = False
        r.save()
    return made


# --------------------------------------------------------------------------- #
# 4 — rights
# --------------------------------------------------------------------------- #
RIGHT_TEXT = (("title", 200), ("title_ar", 200), ("legal_holder", 200), ("contracting_party", 200),
              ("authorized_manager", 200), ("counterparty", 200), ("document_no", 120), ("version_label", 40),
              ("scope", 4000), ("duration", 120), ("repository_url", 255), ("release_covered", 120),
              ("backup_location", 255), ("custodian", 160), ("handover_ref", 120), ("restrictions", 4000),
              ("obligations", 4000), ("third_party", 4000), ("notes", 4000))


def save_right(data, obj=None, by=None):
    creating = obj is None
    obj = obj or RightRecord(created_by=by)
    if by is not None and str(by.pk) not in (obj.editors or []):
        obj.editors = [*(obj.editors or []), str(by.pk)]
    if obj.status == RightRecord.Status.APPROVED and not creating:
        # a change to an approved record sends it back for review (its approval no longer covers it)
        obj.status, obj.reviewed_at = RightRecord.Status.PENDING_REVIEW, None
    for f, n in RIGHT_TEXT:
        if f in data or (creating and f == "title"):
            setattr(obj, f, text(data, f, n, required=(f == "title"), label="title"))
    if creating or "subject" in data:
        obj.subject = choice(data, "subject", RightRecord.Subject.choices, required=True)
    if creating or "right_type" in data:
        obj.right_type = choice(data, "right_type", RightRecord.RightType.choices, required=True)
    if "asset" in data:
        obj.asset = record(TechAsset, data["asset"], "asset") if data.get("asset") else None
    if "provider" in data:
        obj.provider = record(Provider, data["provider"], "provider") if data.get("provider") else None
    for f in ("document_date", "starts_on", "expires_on", "renewal_on"):
        if f in data:
            setattr(obj, f, date(data, f))
    if obj.starts_on and obj.expires_on and obj.expires_on < obj.starts_on:
        bad("The expiry date is before the start date.", "expires_on")
    for f in ("can_modify", "can_operate", "can_transfer"):
        if f in data:
            setattr(obj, f, choice(data, f, RightRecord.Answer.choices, RightRecord.Answer.UNCLEAR))
    if "required_documents" in data:
        req = data.get("required_documents") or []
        if not isinstance(req, list) or any(str(x) not in DocType.values for x in req):
            bad("Choose document types from the list.", "required_documents")
        obj.required_documents = list(dict.fromkeys(str(x) for x in req))
    for f in ("completion_owner", "reviewer"):
        if f in data:
            setattr(obj, f, user_ref(data, f))
    obj.save()
    if "platforms" in data:
        obj.platforms.set(options(data, "platforms", Option.Kind.PLATFORM))
    return obj


def documents_of(record_type, record_id, current_only=False):
    ids = DocumentLink.objects.filter(record_type=record_type, record_id=str(record_id)).values("document_id")
    qs = RegisterDocument.objects.filter(Q(record_type=record_type, record_id=str(record_id)) | Q(pk__in=ids))
    if current_only:
        qs = qs.filter(is_current=True).exclude(status=RegisterDocument.Status.WITHDRAWN)
    return qs


def completeness(right, on=None):
    """Each required document type: approved and in force, pending review, expired, or missing."""
    on = on or today()
    docs = list(documents_of("right", right.pk, current_only=True))
    req = right.required_documents or []
    items = []
    for t in req:
        of = [d for d in docs if d.doc_type == t]
        if not of:
            state = "missing"
        elif any(d.status == "approved" and (d.expires_on is None or d.expires_on >= on) for d in of):
            state = "ok"
        elif any(d.status == "expired" or (d.expires_on and d.expires_on < on) for d in of):
            state = "expired"
        elif any(d.status == "pending" for d in of):
            state = "pending"
        else:
            state = "missing"
        items.append({"doc_type": t, "state": state})
    if not req:
        overall = "no_list"
    else:
        overall = "complete" if all(i["state"] == "ok" for i in items) else "incomplete"
    return {"state": overall, "items": items,
            "missing": [i["doc_type"] for i in items if i["state"] == "missing"],
            "pending": [i["doc_type"] for i in items if i["state"] == "pending"],
            "expired": [i["doc_type"] for i in items if i["state"] == "expired"]}


def submit_right(right, by):
    # an expired right is renewed by editing it and sending it for review again
    if right.status not in (RightRecord.Status.DRAFT, RightRecord.Status.REJECTED, RightRecord.Status.EXPIRED):
        bad("Only a draft (or a record returned by the reviewer) is sent for review.")
    right.status = RightRecord.Status.PENDING_REVIEW
    right.save(update_fields=["status", "updated_at"])
    return right


def review_right(right, by, grant, approve: bool, note=""):
    if not grant.reg("rights", "approve"):
        raise PermissionDenied("Your role cannot review rights records.")
    if right.status != RightRecord.Status.PENDING_REVIEW:
        bad("Only a record pending review is approved or returned.")
    if right.created_by_id == by.pk or str(by.pk) in (right.editors or []):
        raise PermissionDenied("The person who entered this record cannot review it.")
    if not approve and not (note or "").strip():
        bad("Say what needs to be corrected.", "note")
    right.status = RightRecord.Status.APPROVED if approve else RightRecord.Status.REJECTED
    right.reviewer, right.reviewed_at, right.review_note = by, timezone.now(), (note or "").strip()
    right.save(update_fields=["status", "reviewer", "reviewed_at", "review_note", "updated_at"])
    return right


# --------------------------------------------------------------------------- #
# Documents — type and size limits, scanning, versions
# --------------------------------------------------------------------------- #
MAX_BYTES = 20 * 1024 * 1024
ALLOWED = {
    ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".csv": "text/csv",
    ".txt": "text/plain",
}
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


def _sniff(ext: str, head: bytes, raw: bytes) -> bool:
    if ext == ".pdf":
        return head.startswith(b"%PDF-")
    if ext == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in (".jpg", ".jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if ext == ".webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if ext in (".docx", ".xlsx"):
        import zipfile

        if not head.startswith(b"PK\x03\x04"):
            return False
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                names = z.namelist()
        except zipfile.BadZipFile:
            return False
        if any(n.lower().endswith("vbaproject.bin") for n in names):
            return False      # macros are refused
        part = "word/" if ext == ".docx" else "xl/"
        return "[Content_Types].xml" in names and any(n.startswith(part) for n in names)
    if ext in (".csv", ".txt"):
        if b"\x00" in raw:
            return False
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            try:
                raw.decode("cp1256")
            except UnicodeDecodeError:
                return False
        return True
    return False


def scan(raw: bytes) -> tuple[str, str]:
    """('clean' | 'checked' | 'infected', detail). With ClamAV configured (CLAMAV_SOCKET or
    CLAMAV_HOST/CLAMAV_PORT), every file is scanned by it; without it the file type is verified and the
    standard antivirus test signature is still refused."""
    if EICAR in raw:
        return "infected", "EICAR test signature"
    sock_path = getattr(settings, "CLAMAV_SOCKET", "") or os.environ.get("CLAMAV_SOCKET", "")
    host = getattr(settings, "CLAMAV_HOST", "") or os.environ.get("CLAMAV_HOST", "")
    if not sock_path and not host:
        return "checked", ""
    try:
        if sock_path:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(30)
            s.connect(sock_path)
        else:
            s = socket.create_connection((host, int(getattr(settings, "CLAMAV_PORT", 3310) or 3310)), timeout=30)
        with s:
            s.sendall(b"zINSTREAM\0")
            for i in range(0, len(raw), 64 * 1024):
                chunk = raw[i:i + 64 * 1024]
                s.sendall(len(chunk).to_bytes(4, "big") + chunk)
            s.sendall(b"\0\0\0\0")
            reply = b""
            while not reply.endswith(b"\0"):
                part = s.recv(4096)
                if not part:
                    break
                reply += part
        answer = reply.rstrip(b"\0").decode("utf-8", "replace")
        if answer.endswith("OK"):
            return "clean", "ClamAV"
        if "FOUND" in answer:
            return "infected", answer.split(":", 1)[-1].strip()[:200]
        raise OSError(answer)
    except OSError as e:
        # the scanner is configured but did not answer: refuse rather than store an unscanned file
        log.error("ClamAV scan failed: %s", e)
        bad("The file could not be scanned for viruses right now — try again in a few minutes.", "file")


def add_document(record_type, record_id, upload, data, by):
    if upload is None:
        bad("Choose a file.", "file")
    name = os.path.basename(getattr(upload, "name", "") or "file")[:200]
    ext = os.path.splitext(name)[1].lower()
    if ext not in ALLOWED:
        bad("Upload a PDF, an image (JPG, PNG, WebP), a Word or Excel file (DOCX, XLSX), or a CSV / text file.", "file")
    size = getattr(upload, "size", 0) or 0
    if size > MAX_BYTES:
        bad("The file is larger than 20 MB.", "file")
    raw = upload.read()
    if not raw:
        bad("The file is empty.", "file")
    if not _sniff(ext, raw[:16], raw):
        bad("The file's content does not match its type (or it contains macros).", "file")
    status, detail = scan(raw)
    sha = hashlib.sha256(raw).hexdigest()
    if status == "infected":
        from apps.control import audit
        from apps.control.models import AuditLog

        audit.log_event(AuditLog.Action.VIEW_SENSITIVE, target_type=f"registers.{record_type}", target_id=str(record_id),
                        target_label=name, meta={"event": "upload_blocked", "reason": detail, "sha256": sha})
        bad("The file was blocked: a threat was found in it.", "file")
    if documents_of(record_type, record_id, current_only=True).filter(sha256=sha).exists():
        bad("This exact file is already attached to this record.", "file")
    replaces = None
    if data.get("replaces"):
        replaces = documents_of(record_type, record_id).filter(pk=record(RegisterDocument, data["replaces"], "replaces").pk).first()
        if replaces is None or not replaces.is_current:
            bad("Choose a current document of this record to replace.", "replaces")
    from django.core.files.base import ContentFile

    with transaction.atomic():
        doc = RegisterDocument(
            record_type=record_type, record_id=str(record_id),
            doc_type=choice(data, "doc_type", DocType.choices, replaces.doc_type if replaces else DocType.OTHER),
            title=text(data, "title", 200) or (replaces.title if replaces else os.path.splitext(name)[0][:200]),
            number=text(data, "number", 120), doc_date=date(data, "doc_date"), expires_on=date(data, "expires_on"),
            file_name=name, content_type=ALLOWED[ext], size=len(raw), sha256=sha, scan_status=status,
            scan_detail=detail, uploaded_by=by)
        if replaces is not None:
            # a new version of a document lives where the original lives (its own record)
            doc.record_type, doc.record_id = replaces.record_type, replaces.record_id
            doc.version, doc.supersedes = replaces.version + 1, replaces
            replaces.is_current = False
            replaces.save(update_fields=["is_current"])
        doc.file.save(name, ContentFile(raw), save=False)
        doc.save()
    return doc


def review_document(doc, by, approve: bool, note=""):
    if doc.status == RegisterDocument.Status.WITHDRAWN:
        bad("A withdrawn document is not reviewed.")
    if doc.uploaded_by_id == by.pk:
        raise PermissionDenied("The person who uploaded this document cannot approve it.")
    if not approve and not (note or "").strip():
        bad("Say why it is rejected.", "note")
    doc.status = RegisterDocument.Status.APPROVED if approve else RegisterDocument.Status.REJECTED
    doc.approved_by, doc.approved_at, doc.review_note = (by, timezone.now(), (note or "").strip()[:255])
    doc.save(update_fields=["status", "approved_by", "approved_at", "review_note"])
    return doc


def withdraw_document(doc, by, reason):
    if not (reason or "").strip():
        bad("Give the reason for withdrawing it.", "reason")
    doc.status, doc.review_note, doc.is_current = RegisterDocument.Status.WITHDRAWN, reason.strip()[:255], False
    doc.save(update_fields=["status", "review_note", "is_current"])
    return doc


def link_document(doc, record_type, record_id, by):
    if record_type not in MODEL_OF:
        bad("Unknown kind of record.", "record_type")
    target = record(MODEL_OF[record_type], record_id, "record_id")
    if doc.record_type == record_type and doc.record_id == str(target.pk):
        bad("The document already belongs to this record.")
    DocumentLink.objects.get_or_create(document=doc, record_type=record_type, record_id=str(target.pk),
                                       defaults={"created_by": by})
    return target


# --------------------------------------------------------------------------- #
# Alerts
# --------------------------------------------------------------------------- #
def _stage(days_left: int, days: list) -> int | None:
    """The reminder reached: the smallest configured day count ≥ days left (30 → 15 → 7), −1 when overdue."""
    if days_left < 0:
        return -1
    hit = [d for d in sorted(days) if days_left <= d]
    return hit[0] if hit else None


def _raise(kind, record_type, record_id, label, due, stage, assignee):
    """One alert per (record, date, reminder) — the record is always the register record (an asset, a right,
    an expense), also for a document's expiry, so the alert opens the record that holds the document."""
    key = dict(kind=kind, record_type=record_type, record_id=str(record_id), due_on=due, days_before=stage)
    if due is None:
        # an undated alert (an incomplete rights file) is raised again whenever none is open
        if RegisterAlert.objects.filter(**key, status=RegisterAlert.Status.OPEN).exists():
            return None
        a, created = RegisterAlert.objects.create(**key, record_label=label[:255], assignee=assignee), True
    else:
        a, created = RegisterAlert.objects.get_or_create(**key, defaults={"record_label": label[:255],
                                                                         "assignee": assignee})
    if created:
        _email(a)
    return a if created else None


def _email(alert):
    user = alert.assignee
    if user is None or not user.email:
        return
    try:
        from django.core.mail import send_mail

        when = alert.due_on.isoformat() if alert.due_on else ""
        if alert.days_before == -1:
            en_when, ar_when = f"was due on {when} and is overdue", f"كان مستحقاً في {when} وهو متأخر"
        elif alert.due_on:
            en_when, ar_when = f"falls due on {when} ({alert.days_before} days' notice)", f"يستحق في {when} (تنبيه قبل {alert.days_before} يوماً)"
        else:
            en_when, ar_when = "needs attention", "يحتاج إلى متابعة"
        kind_en, kind_ar = labels.ALERT_KIND.get(alert.kind, (alert.kind, alert.kind))
        url = f"{getattr(settings, 'FRONTEND_URL', '').rstrip('/')}/control/registers/alerts"
        send_mail(
            subject=f"Capimax BRX — {kind_en}: {alert.record_label}",
            message=(f"{kind_en}: {alert.record_label} {en_when}.\n{url}\n\n"
                     f"{kind_ar}: {alert.record_label} {ar_when}.\n"),
            from_email=None, recipient_list=[user.email], fail_silently=False)
        # marked sent only once it was sent
        RegisterAlert.objects.filter(pk=alert.pk).update(emailed_at=timezone.now())
    except Exception:  # noqa: BLE001 - an e-mail never breaks the check
        log.exception("register alert e-mail failed")


def run_alerts(on=None) -> dict:
    """Raise every alert that is due today. Each (record, date, reminder) is raised once; an alert whose
    reason has gone (the asset was renewed, the document replaced) is closed automatically."""
    on = on or today()
    defaults = RegisterSettings.get().alert_days or RegisterSettings.DEFAULT_ALERT_DAYS
    raised = 0
    for a in TechAsset.objects.exclude(status__in=(TechAsset.Status.CANCELLED,)).select_related("follow_up", "internal_owner"):
        days = a.alert_days or defaults
        who = a.follow_up or a.internal_owner
        for kind, due in (("renewal", a.renewal_date), ("expiry", a.end_date if a.end_date != a.renewal_date else None)):
            if due is None or a.status == TechAsset.Status.SUSPENDED:
                continue
            stage = _stage((due - on).days, days)
            if stage is not None and _raise(kind, "asset", a.pk, a.name, due, stage, who):
                raised += 1
        if a.status == TechAsset.Status.ACTIVE and a.next_date and (a.next_date - on).days <= max(days):
            TechAsset.objects.filter(pk=a.pk).update(status=TechAsset.Status.DUE)
    for r in RightRecord.objects.exclude(status=RightRecord.Status.EXPIRED).select_related("completion_owner", "reviewer"):
        who = r.completion_owner or r.reviewer
        if r.expires_on:
            stage = _stage((r.expires_on - on).days, defaults)
            if stage is not None and _raise("right_expiry", "right", r.pk, r.title, r.expires_on, stage, who):
                raised += 1
            if r.expires_on < on:
                RightRecord.objects.filter(pk=r.pk).update(status=RightRecord.Status.EXPIRED)
        c = completeness(r, on)
        if c["state"] == "incomplete" and _raise("incomplete", "right", r.pk, r.title, None, 0, who):
            raised += 1
    for d in RegisterDocument.objects.filter(is_current=True, expires_on__isnull=False).exclude(
            status__in=(RegisterDocument.Status.WITHDRAWN, RegisterDocument.Status.EXPIRED)):
        stage = _stage((d.expires_on - on).days, defaults)
        if stage is not None:
            owner = _record_owner(d.record_type, d.record_id) or d.uploaded_by
            if _raise("document_expiry", d.record_type, d.record_id, d.title, d.expires_on, stage, owner):
                raised += 1
        if d.expires_on < on:
            RegisterDocument.objects.filter(pk=d.pk).update(status=RegisterDocument.Status.EXPIRED)
    for e in Expense.objects.filter(status__in=PAYABLE, due_date__isnull=False).select_related("requested_by", "created_by"):
        stage = _stage((e.due_date - on).days, [7])
        if stage is not None and _raise("expense_due", "expense", e.pk, f"{e.number} {e.description}", e.due_date, stage,
                                        e.requested_by or e.created_by):
            raised += 1
    closed = resolve_stale_alerts(on)
    return {"raised": raised, "closed": closed}


def _record_owner(record_type, record_id):
    obj = MODEL_OF.get(record_type) and MODEL_OF[record_type].objects.filter(pk=record_id).first()
    if obj is None:
        return None
    for f in ("follow_up", "internal_owner", "completion_owner", "reviewer", "requested_by", "created_by"):
        u = getattr(obj, f, None)
        if u is not None:
            return u
    return None


def resolve_stale_alerts(on=None) -> int:
    """Close open alerts whose reason is gone."""
    on = on or today()
    n = 0
    for a in RegisterAlert.objects.filter(status=RegisterAlert.Status.OPEN):
        gone = False
        if a.record_type == "asset" and a.kind in ("renewal", "expiry"):
            obj = TechAsset.objects.filter(pk=a.record_id).first()
            cur = None if obj is None else (obj.renewal_date if a.kind == "renewal" else obj.end_date)
            gone = obj is None or obj.status == TechAsset.Status.CANCELLED or cur != a.due_on
        elif a.kind == "right_expiry":
            obj = RightRecord.objects.filter(pk=a.record_id).first()
            gone = obj is None or obj.expires_on != a.due_on
        elif a.kind == "incomplete":
            obj = RightRecord.objects.filter(pk=a.record_id).first()
            gone = obj is None or completeness(obj, on)["state"] != "incomplete"
        elif a.kind == "document_expiry":
            # gone once no current document of the record expires that day (replaced, withdrawn or re-dated)
            gone = not documents_of(a.record_type, a.record_id, current_only=True).filter(expires_on=a.due_on).exists()
        elif a.kind == "expense_due":
            obj = Expense.objects.filter(pk=a.record_id).first()
            gone = obj is None or obj.status not in PAYABLE or obj.due_date != a.due_on
        if gone:
            RegisterAlert.objects.filter(pk=a.pk).update(status=RegisterAlert.Status.DONE, resolved_at=timezone.now(),
                                                         note="Closed automatically: no longer applies")
            n += 1
    return n


def resolve_alert(alert, by, status, note=""):
    if status not in (RegisterAlert.Status.DONE, RegisterAlert.Status.DISMISSED):
        bad("Choose done or dismissed.", "status")
    alert.status, alert.resolved_by, alert.resolved_at, alert.note = status, by, timezone.now(), (note or "")[:255]
    alert.save(update_fields=["status", "resolved_by", "resolved_at", "note"])
    return alert


def daily(on=None) -> dict:
    """The registers' daily run: recurring expenses due, alerts raised (and e-mailed once), statuses moved."""
    on = on or today()
    made = generate_recurring(on)
    alerts = run_alerts(on)
    return {"recurring_created": len(made), **alerts}


def daily_if_due() -> dict | None:
    """From run_control_jobs (every minute): run `daily()` once per calendar day. The day is claimed in the
    database first, so two runners never both run it; everything it creates is idempotent anyway."""
    on = today()
    prev = RegisterSettings.get().last_daily_run
    claimed = RegisterSettings.objects.filter(pk=1).filter(Q(last_daily_run__isnull=True) | Q(last_daily_run__lt=on)) \
        .update(last_daily_run=on)
    if not claimed:
        return None
    try:
        return daily(on)
    except Exception:  # noqa: BLE001 - never stop the job runner
        log.exception("registers daily run failed")
        # give the day back, so the next minute's run tries again instead of skipping the day
        RegisterSettings.objects.filter(pk=1, last_daily_run=on).update(last_daily_run=prev)
        return None


# --------------------------------------------------------------------------- #
# Operating result
# --------------------------------------------------------------------------- #
COUNTED = (Expense.Status.APPROVED, Expense.Status.PARTLY_PAID, Expense.Status.PAID)


def operating_result(start: dt.date, end: dt.date, basis: str | None = None) -> dict:
    """Platform revenue − operating expenses − provider costs not booked as expenses, in USD, for the period.

    accrual: revenue by the date it was earned; expenses by their date (approved, partly or fully paid);
             provider fees by the date they arose.
    cash:    revenue by the date it was earned (it is taken when the operation settles); expenses by the date
             each payment was made; provider fees by the date paid (deducted fees by the date they arose).
    A fee booked as an expense is counted only through the expense. Figures without a USD rate are not added
    and are listed as incomplete, with drafts and expenses still under review."""
    from apps.control.models import PlatformLedgerEntry

    rs = RegisterSettings.get()
    basis = basis or rs.operating_basis
    rev = (PlatformLedgerEntry.objects.filter(book="revenue", is_test=False, occurred_at__date__gte=start,
                                             occurred_at__date__lte=end).aggregate(s=Sum("amount_usd"))["s"] or ZERO)
    if basis == "cash":
        pays = ExpensePayment.objects.filter(paid_on__gte=start, paid_on__lte=end, expense__is_test=False)
        exp_total = ZERO
        no_rate_exp = []
        for p in pays.select_related("expense"):
            if p.expense.fx_rate is None:
                no_rate_exp.append(str(p.expense_id))
                continue
            exp_total += (p.amount * p.expense.fx_rate).quantize(CENT)
        fees = ProviderFee.objects.filter(is_test=False, expense__isnull=True).filter(
            Q(paid_date__gte=start, paid_date__lte=end) |
            Q(payment_status="deducted", occurred_on__gte=start, occurred_on__lte=end))
    else:
        exps = Expense.objects.filter(is_test=False, status__in=COUNTED, expense_date__gte=start, expense_date__lte=end)
        exp_total = exps.aggregate(s=Sum("total_usd"))["s"] or ZERO
        no_rate_exp = [str(x) for x in exps.filter(total_usd__isnull=True).values_list("pk", flat=True)]
        fees = ProviderFee.objects.filter(is_test=False, expense__isnull=True, occurred_on__gte=start,
                                          occurred_on__lte=end).exclude(payment_status="cancelled")
    fee_total = fees.aggregate(s=Sum("total_usd"))["s"] or ZERO
    no_rate_fees = [str(x) for x in fees.filter(total_usd__isnull=True).values_list("pk", flat=True)]
    pending = list(Expense.objects.filter(is_test=False, status__in=(Expense.Status.DRAFT, Expense.Status.IN_REVIEW),
                                          expense_date__gte=start, expense_date__lte=end).values_list("pk", flat=True))
    result = (rev - exp_total - fee_total).quantize(CENT)
    return {
        "period": {"from": start.isoformat(), "to": end.isoformat()}, "currency": "USD", "basis": basis,
        "revenue_usd": str(Decimal(rev).quantize(CENT)), "expenses_usd": str(Decimal(exp_total).quantize(CENT)),
        "provider_costs_usd": str(Decimal(fee_total).quantize(CENT)), "result_usd": str(result),
        "definition": {"en": rs.definition_en, "ar": rs.definition_ar,
                       "approved": bool(rs.definition_approved_at),
                       "approved_at": rs.definition_approved_at.isoformat() if rs.definition_approved_at else None,
                       "approved_by": _who(rs.definition_approved_by) if rs.definition_approved_by_id else None},
        "incomplete": {"expenses_without_rate": no_rate_exp, "fees_without_rate": no_rate_fees,
                       "expenses_not_approved": [str(x) for x in pending]},
    }
