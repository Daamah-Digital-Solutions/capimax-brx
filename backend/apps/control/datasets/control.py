"""Control data: audit trail, approvals, reconciliation exceptions & runs, gateway events, the
platform ledger, platform bank accounts & statement lines, archived documents, jobs
(M09, M10, M14, M15, M16)."""
from __future__ import annotations

import re

from django.db.models import Q

from apps.control.models import (
    ApprovalRequest, ArchivedDocument, AuditLog, BankStatementLine, ControlJob, PaymentEvent,
    PlatformBankAccount, PlatformLedgerEntry, ReconciliationRun, ReconException,
)
from apps.control.reconciliation import exception_text
from apps.control.record_types import RecordTypeNames
from apps.control.refs import ref, ref_for

from .base import Col, Dataset, Filter, register
from .helpers import RoleNames, choices_of, ref_col

ROLE_NAMES = RoleNames()
RECORD_TYPES = RecordTypeNames()
_DEFAULT_STR = re.compile(r"^[A-Za-z0-9_]+ object \((.*)\)$")


def audit_description(o) -> str:
    """The stored description, except Django's bare "X object (pk)" placeholder (models with no
    readable name), which becomes the record's reference — the record type column names its kind."""
    label = o.target_label or ""
    if _DEFAULT_STR.match(label):
        return o.target_ref or ""
    if o.target_type == "control.staffroleassignment":
        return _assignment_label(label)
    return label


_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_ASSIGNMENT = re.compile(r"^(.+) → (.*)$")


def _assignment_label(label: str) -> str:
    """"<staff> → <role>": the role named in the reader's language. Entries written before the assignment
    named itself read "<user id> → <role id>" and are named here when both still exist (the description is
    personal data, like the e-mail)."""
    m = _ASSIGNMENT.match(label)
    if not m:
        return label
    from django.contrib.auth import get_user_model

    from apps.control.models import StaffRole

    from .base import LANG

    who, role_key = m.group(1), m.group(2)
    if re.fullmatch(rf"{_UUID}|\d+", who):
        who = get_user_model().objects.filter(pk=who).values_list("email", flat=True).first() or who
    q = StaffRole.objects.filter(pk=role_key) if re.fullmatch(_UUID, role_key) else StaffRole.objects.filter(code=role_key)
    role = q.values_list("name_ar" if LANG.get() == "ar" else "name_en", flat=True).first()
    return f"{who} → {role or role_key}"


# Field values inside an audit diff / access detail belong to different permission categories: an
# amount is "numbers", an IBAN or bank reference is "bank", a file or verification reference is an
# identity document. The column itself is "personal"; each value inside is ALSO checked against its
# own category, so a role that sees personal data but not figures or bank data never reads them here.
_NUMBER_PARTS = {"amount", "balance", "price", "fee", "fees", "value", "units", "commission", "total", "rate",
                 "reserved", "percentage", "percent", "quantity", "gross", "net", "discount", "principal",
                 "cost", "supply", "sold", "proceeds", "payout", "usd"}
_BANK_HINTS = ("iban", "swift", "bic", "routing", "account_number", "account_holder", "bank", "counterparty",
               "payout_reference", "card_last", "wallet_address")
_ID_HINTS = ("file", "document", "passport", "kyc", "verification_ref", "id_number", "national_id", "proof",
             "license", "licence", "applicant")
_BANK_TARGETS = {"control.bankstatementline", "control.platformbankaccount"}


def field_cap(name: str, target_type: str = "") -> str | None:
    n = (name or "").lower()
    if target_type in _BANK_TARGETS and n in ("reference", "description", "counterparty", "label"):
        return "bank"
    if any(h in n for h in _BANK_HINTS):
        return "bank"
    if any(h in n for h in _ID_HINTS):
        return "id_documents"
    if set(n.split("_")) & _NUMBER_PARTS:
        return "numbers"
    return None


def mask_fields(values, grant, target_type: str = ""):
    """The dict with every value the grant may not see raw replaced by •••."""
    if not isinstance(values, dict) or grant is None:
        return values
    out = {}
    for k, v in values.items():
        cap = field_cap(k, target_type)
        out[k] = "•••" if cap and grant.column_mode(cap) != "raw" else v
    return out


def _link_label(obj) -> str:
    """A linked record as a reader knows it: a person by e-mail, a named record in the reader's language,
    otherwise its readable name or reference (never a bare id)."""
    from apps.control.record_types import default_label

    from .base import LANG

    if getattr(obj, "email", None):
        return obj.email
    if getattr(obj, "name_en", None) and getattr(obj, "name_ar", None) is not None:
        return obj.name_ar if LANG.get() == "ar" and obj.name_ar else obj.name_en
    if not default_label(obj):
        try:
            return str(obj)[:120]
        except Exception:  # a broken __str__ never breaks the trail
            pass
    return ref(obj)


def name_links(changes, target_type: str):
    """M15-C3: in a diff, a link to another record ("role_id": uuid → uuid) reads by that record's name
    ("role": Auditor → Finance); a value the role may not read stays •••. The record's own id is left out."""
    if not isinstance(changes, dict):
        return changes
    from django.apps import apps as django_apps

    try:
        model = django_apps.get_model(target_type)
    except (LookupError, ValueError):
        model = None
    out = {}
    for k, v in changes.items():
        if k == "id":
            continue
        field = None
        if model is not None and k.endswith("_id"):
            try:
                field = model._meta.get_field(k[:-3])
            except Exception:
                field = None
        if field is None or not getattr(field, "is_relation", False) or not isinstance(v, dict):
            out[k] = v
            continue
        rel = field.related_model
        named = {}
        for side, pk in v.items():
            obj = rel._base_manager.filter(pk=pk).first() if pk not in (None, "") else None
            named[side] = _link_label(obj) if obj is not None else pk
        out[field.name] = named
    return out


# Reconciliation runs by what they compare — "bank" is the bank run, not a bank transfer
RECON_RUN_KINDS = {**choices_of(ReconciliationRun, "kind"),
                   "gateway": ("Payment gateways", "بوابات الدفع"), "bank": ("Bank", "البنك"),
                   "operations": ("Operations", "العمليات")}
# Who acted, when no staff member did
ACTOR_NAMES = {"system": ("System", "النظام"), "anonymous": ("Not signed in", "غير مسجّل الدخول")}


def actor_name(v, lang):
    n = ACTOR_NAMES.get(v)
    return (n[1] if lang == "ar" else n[0]) if n else v


@register
class Audit(Dataset):
    key, en, ar, module, entity = "audit", "Audit trail", "سجل التدقيق", "M15", "audit"
    # M15-C1: the trail carries staff, their addresses and values before and after — the oversight roles that
    # see figures read it (not customer service, not an external due-diligence party); the access log too
    requires = ("numbers", "view")
    date_field = "at"
    default_sort = "-at"
    search_fields = ("actor_label", "target_ref", "target_label", "target_type", "target_id")
    columns = [
        Col("at", "When", "التوقيت", type="datetime", field="at"),
        Col("actor", "Who", "المستخدم", field="actor_label", category="personal", localize=actor_name),
        Col("role", "Role", "الدور", type="status", field="actor_role", choices=ROLE_NAMES),
        Col("action", "Action", "الإجراء", type="status", field="action", choices=choices_of(AuditLog, "action")),
        Col("target_type", "Record type", "نوع السجل", field="target_type", choices=RECORD_TYPES),
        Col("target", "Record", "السجل", type="ref", field="target_ref"),
        Col("label", "Description", "الوصف", field="target_label", value=audit_description, category="personal"),
        # M15-C3: the values before and after are part of every audit row on screen, not an extra column
        Col("changes", "Changes (before → after)", "التغييرات (قبل ← بعد)", type="changes", value=lambda o: o.changes,
            grant_value=lambda o, g: name_links(mask_fields(o.changes, g, o.target_type), o.target_type),
            category="personal", masker=lambda v: {k: "•••" for k in (v or {})},
            description_en="Field values may contain personal data — shown masked without full personal-data access.",
            description_ar="قد تحتوي القيم على بيانات شخصية — تظهر مقنّعة لمن لا يملك صلاحية البيانات الشخصية كاملة."),
        Col("source", "Source", "المصدر", type="status", field="source"),
        Col("ip", "IP address", "عنوان IP", field="ip_address", category="personal", default=False),
    ]
    filters = [
        Filter("action", "Action", "الإجراء", "multi", field="action", choices=choices_of(AuditLog, "action")),
        Filter("source", "Source", "المصدر", "multi", field="source", choices={
            "control": ("Control Center", "مركز التحكم"), "admin": ("Admin panel", "لوحة الإدارة"),
            "api": ("Platform", "المنصة"), "system": ("System", "النظام")}),
        Filter("target_type", "Record type", "نوع السجل", "text", field="target_type"),
        Filter("actor", "User", "المستخدم", "text", field="actor_label"),
    ]

    def base_queryset(self):
        return AuditLog.objects.all()


@register
class AccessLog(Audit):
    """Who viewed / downloaded sensitive documents and who exported what (M15 access log)."""
    key, en, ar = "access_log", "Sensitive access & exports", "سجل الوصول الحساس والتصدير"
    columns = [c for c in Audit.columns if c.key != "changes"] + [
        # M15-C4: what was opened or exported, read as "field: value" like the audit changes
        Col("detail", "Detail", "التفاصيل", type="changes", value=lambda o: o.meta, category="personal",
            grant_value=lambda o, g: mask_fields(o.meta, g, o.target_type),
            masker=lambda v: {k: "•••" for k in (v or {})}),
    ]

    def base_queryset(self):
        return AuditLog.objects.filter(action__in=[
            AuditLog.Action.VIEW_DOCUMENT, AuditLog.Action.DOWNLOAD_DOCUMENT,
            AuditLog.Action.VIEW_SENSITIVE, AuditLog.Action.EXPORT, AuditLog.Action.LOGIN])


@register
class Approvals(Dataset):
    key, en, ar, module, entity = "approvals", "Approval requests", "طلبات الاعتماد", "M15", "approval"
    date_field = "created_at"
    default_sort = "-created_at"
    search_fields = ("target_ref", "target_label", "maker__email", "checker__email", "reason")
    search_requires = {"target_label": ("numbers",)}     # the description can carry an amount
    columns = [
        ref_col("approval"),
        Col("date", "Requested", "تاريخ الطلب", type="datetime", field="created_at"),
        Col("kind", "Operation", "العملية", type="status", field="kind", choices=choices_of(ApprovalRequest, "kind")),
        Col("target", "Record", "السجل", type="ref", field="target_ref"),
        # P-05 / M15-C1: the record's own description names a person (an e-mail) or an amount — shown to roles
        # that see people, and only with its amount to those that also see figures (as on the queue screen)
        Col("label", "Description", "الوصف", field="target_label", category="personal",
            grant_value=lambda o, g: o.target_label if g.column_mode("numbers") == "raw" else ""),
        Col("amount", "Amount (USD)", "المبلغ (دولار)", type="money",
            value=lambda o: (o.payload or {}).get("amount") or (o.payload or {}).get("pool_amount_usd")),
        Col("maker", "Requested by", "مقدم الطلب", field="maker__email", category="personal"),
        # free text written by staff can name people or amounts: shown to roles that see people
        Col("reason", "Reason", "السبب", field="reason", category="personal", masker=lambda v: "•••" if v else ""),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(ApprovalRequest, "status")),
        Col("checker", "Decided by", "صاحب القرار", field="checker__email", category="personal"),
        Col("decided", "Decided", "تاريخ القرار", type="datetime", field="decided_at"),
        Col("note", "Decision note", "ملاحظة القرار", field="decision_note", default=False, category="personal",
            masker=lambda v: "•••" if v else ""),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(ApprovalRequest, "status")),
               Filter("kind", "Operation", "العملية", "multi", field="kind", choices=choices_of(ApprovalRequest, "kind"))]

    def base_queryset(self):
        return ApprovalRequest.objects.select_related("maker", "checker")


def _staff_choices():
    from django.contrib.auth import get_user_model

    return {str(u.pk): (u.email, u.email) for u in get_user_model().objects.filter(is_staff=True).order_by("email")}


@register
class Exceptions(Dataset):
    key, en, ar, module, entity = "exceptions", "Exceptions", "قائمة الاستثناءات", "M12", "exception"
    # a payment's exceptions: those raised on it, and on its gateway notifications (details.payment)
    pin_hooks = {"of_payment": lambda qs, v: qs.filter(Q(subject_type="payments.payment", subject_id=str(v))
                                                       | Q(details__payment=str(v)))}
    date_field = "detected_at"
    party_field = "party"
    test_field = "is_test"
    default_sort = "-detected_at"
    search_fields = ("subject_ref", "party__email", "property__name", "key")
    columns = [
        ref_col("exception"),
        Col("detected", "Detected", "تاريخ الاكتشاف", type="datetime", field="detected_at"),
        Col("kind", "Type", "النوع", type="status", field="kind", choices=choices_of(ReconException, "kind")),
        Col("subject", "Record", "السجل", type="ref", field="subject_ref", link=("source", "_src")),
        Col("party", "Party", "الطرف", field="party__email", category="personal", link=("investor", "party_id")),
        Col("property", "Property", "العقار", field="property__name", link=("property", "property_id")),
        Col("amount", "Amount (USD)", "المبلغ (دولار)", type="money", field="amount_usd", agg="sum"),
        # The expected / actual text carries amounts and bank references → governed by the figures
        # permission (hidden from roles without numbers, a placeholder for masked).
        Col("expected", "Expected", "المتوقع", field="expected", localize=exception_text, category="numbers",
            masker=lambda v: "•••" if v else v),
        Col("actual", "Actual", "الفعلي", field="actual", localize=exception_text, category="numbers",
            masker=lambda v: "•••" if v else v),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(ReconException, "status")),
        Col("assignee", "Owner", "المسؤول", field="assignee__email"),
        Col("still_present", "Still present", "ما زال قائماً", type="bool", field="still_present"),
        Col("action", "Action taken", "الإجراء المتخذ", field="action_taken", default=False),
        Col("resolution", "Resolution", "الحل", field="resolution", default=False),
        Col("resolved", "Resolved", "تاريخ الحل", type="datetime", field="resolved_at", default=False),
        Col("resolved_by", "Resolved by", "حلّه", field="resolved_by__email", default=False),
        Col("age_days", "Age (days)", "العمر (أيام)", type="int",
            value=lambda o: ((o.resolved_at or _now()) - o.detected_at).days),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(ReconException, "status")),
               Filter("kind", "Type", "النوع", "multi", field="kind", choices=choices_of(ReconException, "kind")),
               Filter("open_only", "Open only", "المفتوحة فقط", "bool",
                      apply=lambda qs, v: qs.filter(status__in=["open", "in_progress"]) if v in (True, "true", "1") else qs),
               # D11: still found by the last run, and who owns it
               Filter("still_present", "Still present", "ما زال قائماً", "bool", field="still_present"),
               Filter("owner", "Owner", "المسؤول", "choice", field="assignee_id", choices=lambda: _staff_choices()),
               Filter("unassigned", "Without an owner", "بلا مسؤول", "bool",
                      apply=lambda qs, v: qs.filter(assignee__isnull=v in (True, "true", "1")))]

    def base_queryset(self):
        from django.db.models import Case, CharField, Value, When
        from django.db.models.functions import Concat

        return ReconException.objects.select_related("party", "property", "assignee", "resolved_by").annotate(
            _src=Case(When(subject_type="", then=Value(None)),
                      default=Concat("subject_type", Value(":"), "subject_id"), output_field=CharField()))


@register
class ReconRuns(Dataset):
    key, en, ar, module, entity = "recon_runs", "Reconciliation runs", "عمليات المطابقة", "M09", "recon_run"
    date_field = "started_at"
    default_sort = "-started_at"
    columns = [
        Col("started", "Started", "البداية", type="datetime", field="started_at"),
        Col("kind", "Check", "الفحص", type="status", field="kind", choices=RECON_RUN_KINDS),
        Col("checked", "Records checked", "السجلات المفحوصة", type="int", field="checked", agg="sum"),
        Col("matched", "Matched", "المتطابقة", type="int", field="matched", agg="sum"),
        Col("exceptions", "Exceptions", "الاستثناءات", type="int", field="exceptions_found", agg="sum"),
        Col("finished", "Finished", "النهاية", type="datetime", field="finished_at"),
        Col("by", "Triggered by", "بدأها", value=lambda o: o.triggered_by.email if o.triggered_by_id else "schedule"),
    ]
    filters = [Filter("kind", "Check", "الفحص", "multi", field="kind", choices=RECON_RUN_KINDS)]

    def base_queryset(self):
        return ReconciliationRun.objects.select_related("triggered_by")


@register
class GatewayEvents(Dataset):
    key, en, ar, module, entity = "gateway_events", "Payment gateway events", "أحداث بوابات الدفع", "M09", "gateway_event"
    date_field = "received_at"
    # B6: the notification of a test account's payment is test data (unmatched events stay live)
    test_field = ("payment__investment__user__is_test", "payment__deposit__user__is_test",
                  "payment__installment_payment__plan__investor__is_test")
    default_sort = "-received_at"
    search_fields = ("external_ref", "order_ref", "event_id", "event_type")
    columns = [
        Col("received", "Received", "تاريخ الاستلام", type="datetime", field="received_at"),
        Col("provider", "Gateway", "البوابة", type="status", field="provider", choices=choices_of(PaymentEvent, "provider")),
        Col("type", "Event", "الحدث", field="event_type"),
        Col("external", "Gateway reference", "مرجع البوابة", type="hash", field="external_ref"),
        Col("payment", "Payment", "الدفعة", type="ref", value=lambda o: _ref(o.payment) if o.payment_id else "",
            link=("payment", "payment_id")),
        Col("amount", "Amount", "المبلغ", type="number", field="amount"),
        Col("currency", "Currency", "العملة", field="currency"),
        Col("status", "Gateway status", "حالة البوابة", field="status"),
        Col("signature", "Signature valid", "التوقيع صحيح", type="bool", field="signature_valid"),
        Col("duplicate", "Duplicate", "مكرر", type="bool", field="is_duplicate"),
        Col("reversal", "Reversal / refund", "استرجاع", type="bool", field="is_reversal"),
        Col("handled", "Processed", "تمت المعالجة", type="bool", field="handled"),
        Col("error", "Processing error", "خطأ المعالجة", field="handling_error", default=False),
    ]
    filters = [Filter("provider", "Gateway", "البوابة", "multi", field="provider", choices=choices_of(PaymentEvent, "provider")),
               Filter("duplicate", "Duplicates", "المكررة", "bool", field="is_duplicate"),
               Filter("reversal", "Reversals", "الاسترجاعات", "bool", field="is_reversal")]

    def base_queryset(self):
        return PaymentEvent.objects.select_related("payment")


def _credit_hook(kind):
    def hook(qs, v):
        from apps.developer.models import DeveloperProfile
        from apps.owner.models import OwnerProfile

        from .parties import party_credit_hook

        return party_credit_hook(DeveloperProfile if kind == "developer" else OwnerProfile)(qs, v)
    return hook


def _party_name(kind, pk):
    from apps.developer.models import DeveloperProfile
    from apps.owner.models import OwnerProfile

    model = DeveloperProfile if kind == "developer" else OwnerProfile
    obj = model.objects.filter(pk=pk).only("id", "company_name").first()
    if obj is None:
        return None
    # the company, else its reference — never the contact person's name: the label also goes into file
    # headers and e-mails whatever the reader may see of personal data (P-05)
    name = obj.company_name or ref(obj)
    return (name, name)


@register
class PlatformLedger(Dataset):
    key, en, ar, module, entity = "platform_ledger", "Platform ledger", "دفتر المنصة", "M09", "ledger"
    # M05-T: what a developer's / owner's "Credited to it" adds up
    pin_hooks = {"credited_to_developer": _credit_hook("developer"), "credited_to_owner": _credit_hook("owner")}
    pin_labels = {"credited_to_developer": ("Sale proceeds credited to", "حصيلة البيع المضافة إلى",
                                            lambda v: _party_name("developer", v)),
                  "credited_to_owner": ("Sale proceeds credited to", "حصيلة البيع المضافة إلى",
                                        lambda v: _party_name("owner", v))}
    date_field = "occurred_at"
    party_field = "party"
    test_field = "is_test"
    default_sort = "-occurred_at"
    search_fields = ("source_ref", "memo", "party__email", "property__name")
    columns = [
        Col("date", "Date", "التاريخ", type="datetime", field="occurred_at"),
        Col("book", "Book", "الدفتر", type="status", field="book", choices=choices_of(PlatformLedgerEntry, "book")),
        Col("category", "Category", "التصنيف", type="status", field="category",
            choices=choices_of(PlatformLedgerEntry, "category")),
        Col("amount", "Amount (USD)", "المبلغ (دولار)", type="money", field="amount_usd", agg="sum",
            total_within="book"),
        Col("currency", "Original currency", "العملة الأصلية", field="currency"),
        Col("original", "Original amount", "المبلغ الأصلي", type="number", field="amount_original", default=False),
        Col("fx_rate", "FX rate", "سعر الصرف", type="number", field="fx_rate", default=False),
        Col("fx_date", "FX date", "تاريخ سعر الصرف", type="date", field="fx_date", default=False),
        Col("source", "Source record", "السجل المصدر", type="ref", field="source_ref"),
        Col("source_type", "Source type", "نوع المصدر", field="source_type", choices=RECORD_TYPES, default=False),
        Col("party", "Party", "الطرف", field="party__email", category="personal", link=("investor", "party_id")),
        Col("property", "Property", "العقار", field="property__name", link=("property", "property_id")),
        Col("entity", "Legal entity", "الكيان القانوني", field="legal_entity", default=False),
        Col("country", "Country", "الدولة", type="country", field="country", default=False),
        Col("memo", "Memo", "البيان", field="memo"),
    ]
    filters = [Filter("book", "Book", "الدفتر", "multi", field="book", choices=choices_of(PlatformLedgerEntry, "book")),
               Filter("category", "Category", "التصنيف", "multi", field="category",
                      choices=choices_of(PlatformLedgerEntry, "category")),
               Filter("currency", "Original currency", "العملة الأصلية", "text", field="currency")]

    def base_queryset(self):
        return PlatformLedgerEntry.objects.select_related("party", "property")


@register
class PlatformAccounts(Dataset):
    key, en, ar, module, entity = "platform_accounts", "Platform bank accounts", "الحسابات البنكية للمنصة", "M09", "platform_account"
    default_sort = "label"
    columns = [
        Col("code", "Code", "الرمز", field="code"),
        Col("label", "Account", "الحساب", field="label"),
        Col("entity", "Legal entity", "الكيان القانوني", field="legal_entity"),
        Col("bank", "Bank", "البنك", field="bank_name"),
        Col("holder", "Account holder", "صاحب الحساب", field="account_holder", category="bank"),
        Col("number", "Account no.", "رقم الحساب", field="account_number_masked", category="bank"),
        Col("iban", "IBAN", "IBAN", field="iban_masked", category="bank"),
        Col("swift", "SWIFT", "SWIFT", field="swift", category="bank", default=False),
        Col("country", "Country", "الدولة", type="country", field="country"),
        Col("currency", "Currency", "العملة", field="currency"),
        Col("purpose", "Purpose", "الغرض", type="status", field="purpose", choices=choices_of(PlatformBankAccount, "purpose")),
        Col("active", "Active", "نشط", type="bool", field="is_active"),
        Col("default_deposit", "Default for deposits", "افتراضي للإيداع", type="bool", field="is_default_deposit"),
        Col("default_payout", "Default for payouts", "افتراضي للصرف", type="bool", field="is_default_payout"),
    ]
    filters = []

    def base_queryset(self):
        return PlatformBankAccount.objects.all()


def _signed(field, sign):
    """The part of a signed amount going one way (money in > 0, money out shown positive)."""
    from django.db.models import Case, DecimalField, F, Value, When
    cond = {f"{field}__gt": 0} if sign > 0 else {f"{field}__lt": 0}
    return Case(When(**cond, then=F(field) * sign), default=Value(0), output_field=DecimalField(max_digits=20, decimal_places=2))


@register
class StatementLines(Dataset):
    key, en, ar, module, entity = "statement_lines", "Bank statement lines", "حركات كشف الحساب البنكي", "M09", "statement_line"
    date_field = "booked_on"
    default_sort = "-booked_on"
    search_fields = ("reference", "counterparty", "description")
    columns = [
        Col("booked", "Booked", "تاريخ القيد", type="date", field="booked_on"),
        Col("account", "Account", "الحساب", field="account__label"),
        # D19: totals only inside one currency, money in and out each with its own total.
        Col("amount", "Amount", "المبلغ", type="money", field="amount", agg="sum", total_within="currency",
            currency_field="currency"),
        Col("money_in", "Money in", "وارد", type="money", agg="sum", total_within="currency", default=False,
            currency_field="currency",
            annot=_signed("amount", +1)),
        Col("money_out", "Money out", "صادر", type="money", agg="sum", total_within="currency", default=False,
            currency_field="currency",
            annot=_signed("amount", -1)),
        Col("currency", "Currency", "العملة", field="currency"),
        Col("reference", "Reference", "المرجع", field="reference", category="bank"),
        Col("counterparty", "Counterparty", "الطرف المقابل", field="counterparty", category="bank"),
        Col("description", "Description", "الوصف", field="description", category="bank"),
        Col("matched", "Matched to", "مطابق مع", type="ref",
            value=lambda o: (f"Gateway payout {o.matched_id}" if o.matched_type == "gateway_payout"
                             else ref_for(o.matched_type, o.matched_id) if o.matched_type else ""),
            localize=lambda t, lang: t.replace("Gateway payout", "تحويل من بوابة الدفع", 1) if lang == "ar" else t),
        Col("batch", "Import batch", "دفعة الاستيراد", field="import_batch", default=False),
    ]
    filters = [Filter("unmatched", "Unmatched only", "غير المطابقة فقط", "bool",
                      apply=lambda qs, v: qs.filter(matched_id="") if v in (True, "true", "1") else qs),
               Filter("account", "Account", "الحساب", "choice", field="account_id",
                      choices=lambda: {str(a.pk): (a.label, a.label) for a in PlatformBankAccount.objects.all()}),
               Filter("currency", "Currency", "العملة", "text", field="currency"),
               Filter("direction", "Direction", "الاتجاه", "choice",
                      choices={"in": ("Money in", "وارد"), "out": ("Money out", "صادر")},
                      apply=lambda qs, v: qs.filter(amount__gt=0) if v == "in" else qs.filter(amount__lt=0) if v == "out" else qs)]

    def base_queryset(self):
        return BankStatementLine.objects.select_related("account")


SUPERSEDED_MARK = "@v"  # archive.py keeps an older file of the same upload as "<origin_id>@v<n>"


_ARCHIVE_CHOICES = {**choices_of(ArchivedDocument, "archive_status"),
                    "failed": ("Retrieval failed", "تعذّر الاسترجاع")}


def _doc_current():
    """A12: the party's latest document of that type (and side). Not current: an older file kept when the
    upload was replaced (C6), or a document of the same party/party type/type submitted later."""
    from django.db.models import BooleanField, Case, Exists, OuterRef, Q, Value, When
    from django.db.models.functions import Coalesce

    rank = Coalesce("submitted_at", "archived_at", "created_at")
    newer = ArchivedDocument.objects.annotate(_r=rank).filter(
        party_user=OuterRef("party_user"), party_type=OuterRef("party_type"),
        document_type=OuterRef("document_type"),
        document_label=OuterRef("document_label"),   # a card's front and back are two documents
        _r__gt=Coalesce(OuterRef("submitted_at"), OuterRef("archived_at"), OuterRef("created_at")),
    ).exclude(origin_id__contains=SUPERSEDED_MARK)
    return Case(When(Q(origin_id__contains=SUPERSEDED_MARK) | Q(Exists(newer)), then=Value(False)),
                default=Value(True), output_field=BooleanField())


# What each archived document is, in both languages: the platform's own upload types (KYC, KYB,
# role applications, broker licence) and Sumsub's document types. An unknown type is shown
# humanised ("trade_permit" → "Trade permit"), never dropped.
DOC_TYPES = {
    "id_front": ("ID — front", "الهوية — الوجه الأمامي"),
    "id_back": ("ID — back", "الهوية — الوجه الخلفي"),
    "id_document": ("ID document", "وثيقة الهوية"),
    "selfie": ("Selfie", "صورة شخصية"),
    "proof_of_address": ("Proof of address", "إثبات العنوان"),
    "company_docs": ("Company documents", "مستندات الشركة"),
    "broker_license": ("Broker licence", "رخصة الوسيط"),
    "license": ("Licence", "الرخصة"),
    "business_license": ("Business licence", "الرخصة التجارية"),
    "registration_certificate": ("Registration certificate", "شهادة التسجيل"),
    "passport": ("Passport", "جواز السفر"),
    "legal": ("Legal document", "مستند قانوني"),
    "ownership": ("Ownership document", "مستند ملكية"),
    "document": ("Document", "مستند"),
    "other": ("Other", "أخرى"),
    "PASSPORT": ("Passport", "جواز السفر"),
    "ID_CARD": ("ID card", "بطاقة الهوية"),
    "DRIVERS": ("Driving licence", "رخصة القيادة"),
    "RESIDENCE_PERMIT": ("Residence permit", "تصريح الإقامة"),
    "SELFIE": ("Selfie", "صورة شخصية"),
    "VIDEO_SELFIE": ("Video selfie", "سيلفي بالفيديو"),
    "PROFILE_IMAGE": ("Profile photo", "صورة الملف"),
    "ID_DOC_PHOTO": ("ID photo", "صورة الهوية"),
    "UTILITY_BILL": ("Utility bill", "فاتورة خدمات"),
    "COMPANY_DOC": ("Company document", "مستند الشركة"),
    "AGREEMENT": ("Agreement", "اتفاقية"),
    "CONTRACT": ("Contract", "عقد"),
    "OTHER": ("Other", "أخرى"),
}

# The type filter: one choice per kind of document, matching the platform's own type codes AND
# Sumsub's (upper-case) ones — "Passport" finds both. "Other" also takes any type not listed here.
DOC_TYPE_GROUPS = {
    "passport": ("Passport", "جواز السفر", ("passport", "PASSPORT")),
    "id": ("ID card / ID document", "بطاقة / وثيقة الهوية", ("id_front", "id_back", "id_document", "ID_CARD", "ID_DOC_PHOTO")),
    "drivers": ("Driving licence", "رخصة القيادة", ("DRIVERS",)),
    "residence": ("Residence permit", "تصريح الإقامة", ("RESIDENCE_PERMIT",)),
    "selfie": ("Selfie", "صورة شخصية", ("selfie", "SELFIE", "VIDEO_SELFIE")),
    "profile_image": ("Profile photo", "صورة الملف", ("PROFILE_IMAGE",)),
    "proof_of_address": ("Proof of address", "إثبات العنوان", ("proof_of_address", "UTILITY_BILL")),
    "company": ("Company documents", "مستندات الشركة", ("company_docs", "COMPANY_DOC")),
    "business_license": ("Business licence", "الرخصة التجارية", ("business_license",)),
    "registration_certificate": ("Registration certificate", "شهادة التسجيل", ("registration_certificate",)),
    "broker_license": ("Broker licence", "رخصة الوسيط", ("broker_license", "license")),
    "agreement": ("Agreement / contract", "اتفاقية / عقد", ("AGREEMENT", "CONTRACT")),
    "legal": ("Legal document", "مستند قانوني", ("legal",)),
    "ownership": ("Ownership document", "مستند ملكية", ("ownership",)),
    "other": ("Other", "أخرى", ("other", "OTHER", "document")),
}


def _doc_type_filter(qs, v):
    from django.db.models import Q

    picked = v if isinstance(v, (list, tuple)) else [v]
    codes = [c for k in picked if k in DOC_TYPE_GROUPS for c in DOC_TYPE_GROUPS[k][2]]
    q = Q(document_type__in=codes)
    if "other" in picked:   # any type the list does not name
        q |= ~Q(document_type__in=[c for _e, _a, cs in DOC_TYPE_GROUPS.values() for c in cs])
    return qs.filter(q)


@register
class Documents(Dataset):
    key, en, ar, module, entity = "documents", "Document archive", "أرشيف المستندات", "M03", "document"
    title_col = "type"   # a document's page is titled by what it is ("Broker licence"), not its DOC- number
    date_field = "submitted_at"
    party_field = "party_user"
    test_field = "party_user__is_test"
    default_sort = "-submitted_at"
    search_fields = ("party_user__email", "document_label", "document_type", "verification_ref", "file_name")
    columns = [
        # the party's own profile: a developer's document opens the developer, an investor's the investor
        Col("party", "Party", "الطرف", field="party_user__email", category="personal",
            link=(lambda o: "investor" if o.party_type == "investor" else f"{o.party_type}_user", "party_user_id")),
        Col("party_type", "Party type", "نوع الطرف", type="status", field="party_type",
            choices=choices_of(ArchivedDocument, "party_type")),
        Col("type", "Document", "المستند", field="document_type", choices=DOC_TYPES, category="id_documents"),
        Col("detail", "Document detail", "تفاصيل المستند", field="document_label", category="id_documents", default=False,
            description_en="The document as the source names it (e.g. Sumsub's type and side).",
            description_ar="المستند كما يسميه مصدره (مثل نوع Sumsub والوجه)."),
        Col("country", "Country", "الدولة", type="country", field="country"),
        Col("submitted", "Submitted", "تاريخ التقديم", type="datetime", field="submitted_at"),
        Col("expires", "Expires", "تاريخ الانتهاء", type="date", field="expires_on"),
        Col("review", "Review", "المراجعة", type="status", field="review_status",
            choices=choices_of(ArchivedDocument, "review_status")),
        Col("version", "Version", "الإصدار", type="int", field="version", default=False),
        Col("approved_version", "Approved version", "الإصدار المعتمد", type="bool", field="is_approved_version", default=False),
        Col("current", "Current version", "الإصدار الحالي", type="bool", default=False, annot=_doc_current(),
            description_en="The party's latest document of this type. An older copy kept when a file was replaced, "
                           "or a document later replaced by a newer one of the same type, is not current.",
            description_ar="أحدث مستند للطرف من هذا النوع. النسخة الأقدم المحفوظة عند استبدال الملف، أو المستند "
                           "الذي استُبدل لاحقاً بأحدث من نفس النوع، ليست حالية."),
        Col("archive", "Archive status", "حالة الأرشفة", type="status", field="archive_status",
            choices=_ARCHIVE_CHOICES),
        Col("archived", "Archived", "تاريخ الأرشفة", type="datetime", field="archived_at", default=False),
        Col("reference", "Verification ref", "مرجع التحقق", field="verification_ref", category="id_documents", default=False),
        Col("sha256", "Fingerprint (SHA-256)", "البصمة (SHA-256)", type="hash", field="sha256", default=False),
    ]
    filters = [
        Filter("party_type", "Party type", "نوع الطرف", "multi", field="party_type",
               choices=choices_of(ArchivedDocument, "party_type")),
        Filter("type", "Document type", "نوع المستند", "multi", apply=_doc_type_filter, cap="id_documents",
               choices={k: (en, ar) for k, (en, ar, _c) in DOC_TYPE_GROUPS.items()}),
        Filter("archive", "Archive status", "حالة الأرشفة", "multi", field="archive_status",
               choices=_ARCHIVE_CHOICES),
        Filter("review", "Review", "المراجعة", "multi", field="review_status",
               choices=choices_of(ArchivedDocument, "review_status")),
        # C13: the warning window is the one set in the archiving settings (expiry_warning_days).
        Filter("expiring", "Expired or expiring within the warning period", "منتهي أو ينتهي خلال فترة التنبيه", "bool",
               apply=lambda qs, v: qs.filter(expires_on__lte=_today_plus(_warning_days()))
               if v in (True, "true", "1") else qs),
        Filter("past_retention", "Kept longer than the retention period", "محفوظ لأكثر من مدة الاحتفاظ", "bool",
               apply=lambda qs, v: qs.filter(archived_at__lt=_retention_cutoff()) if v in (True, "true", "1") else qs),
        Filter("expired", "Expired", "منتهي الصلاحية", "bool",
               apply=lambda qs, v: qs.filter(expires_on__lt=_today_plus(0)) if v in (True, "true", "1") else qs),
        Filter("current", "Current versions only", "الإصدارات الحالية فقط", "bool", field="_a_current"),
        Filter("country", "Country", "الدولة", "text", field="country"),
    ]

    def base_queryset(self):
        return ArchivedDocument.objects.select_related("party_user")


@register
class Jobs(Dataset):
    key, en, ar, module, entity = "jobs", "Downloads & background jobs", "التنزيلات والمهام الخلفية", "M13", "job"
    date_field = "created_at"
    default_sort = "-created_at"
    columns = [
        Col("date", "Requested", "تاريخ الطلب", type="datetime", field="created_at"),
        Col("kind", "Type", "النوع", type="status", field="kind", choices=choices_of(ControlJob, "kind")),
        Col("title", "Title", "العنوان", field="title"),
        Col("by", "Requested by", "طلبها", value=lambda o: o.requested_by.email if o.requested_by_id else "schedule"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(ControlJob, "status")),
        Col("progress", "Progress %", "التقدم %", type="int", field="progress"),
        Col("rows", "Rows", "عدد الصفوف", type="int", field="row_count"),
        Col("file", "File", "الملف", field="file_name"),
        Col("finished", "Finished", "تاريخ الانتهاء", type="datetime", field="finished_at"),
        Col("error", "Error", "الخطأ", field="error", default=False),
    ]
    filters = [Filter("kind", "Type", "النوع", "multi", field="kind", choices=choices_of(ControlJob, "kind")),
               Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(ControlJob, "status"))]

    def base_queryset(self):
        return ControlJob.objects.select_related("requested_by")


def _now():
    from django.utils import timezone
    return timezone.now()


def _warning_days() -> int:
    from apps.control.models import ArchivePolicy
    return int(ArchivePolicy.get().expiry_warning_days or 30)


def _retention_cutoff():
    """Archived before this moment = kept longer than the retention period (for staff review —
    nothing is ever deleted automatically)."""
    import datetime as dt
    from django.utils import timezone
    from apps.control.models import ArchivePolicy
    return timezone.now() - dt.timedelta(days=365 * int(ArchivePolicy.get().retention_years or 7))


def _today_plus(days):
    import datetime as dt
    from django.utils import timezone
    return timezone.localdate() + dt.timedelta(days=days)


def _ref(obj):
    from apps.control.refs import ref
    return ref(obj)
