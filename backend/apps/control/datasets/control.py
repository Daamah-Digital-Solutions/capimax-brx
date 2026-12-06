"""Control data: audit trail, approvals, reconciliation exceptions & runs, gateway events, the
platform ledger, platform bank accounts & statement lines, archived documents, jobs
(M09, M10, M14, M15, M16)."""
from __future__ import annotations

from apps.control.models import (
    ApprovalRequest, ArchivedDocument, AuditLog, BankStatementLine, ControlJob, PaymentEvent,
    PlatformBankAccount, PlatformLedgerEntry, ReconciliationRun, ReconException,
)
from apps.control.reconciliation import exception_text
from apps.control.refs import ref_for

from .base import Col, Dataset, Filter, register
from .helpers import choices_of, ref_col


@register
class Audit(Dataset):
    key, en, ar, module, entity = "audit", "Audit trail", "سجل التدقيق", "M15", "audit"
    date_field = "at"
    default_sort = "-at"
    search_fields = ("actor_label", "target_ref", "target_label", "target_type", "target_id")
    columns = [
        Col("at", "When", "التوقيت", type="datetime", field="at"),
        Col("actor", "Who", "المستخدم", field="actor_label", category="personal"),
        Col("role", "Role", "الدور", field="actor_role"),
        Col("action", "Action", "الإجراء", type="status", field="action", choices=choices_of(AuditLog, "action")),
        Col("target_type", "Record type", "نوع السجل", field="target_type"),
        Col("target", "Record", "السجل", type="ref", field="target_ref"),
        Col("label", "Description", "الوصف", field="target_label", category="personal"),
        Col("changes", "Changes (before → after)", "التغييرات (قبل ← بعد)", value=lambda o: o.changes, default=False,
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
        Col("detail", "Detail", "التفاصيل", value=lambda o: o.meta, category="personal",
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
    columns = [
        ref_col("approval"),
        Col("date", "Requested", "تاريخ الطلب", type="datetime", field="created_at"),
        Col("kind", "Operation", "العملية", type="status", field="kind", choices=choices_of(ApprovalRequest, "kind")),
        Col("target", "Record", "السجل", type="ref", field="target_ref"),
        Col("label", "Description", "الوصف", field="target_label"),
        Col("amount", "Amount (USD)", "المبلغ (دولار)", type="money",
            value=lambda o: (o.payload or {}).get("amount") or (o.payload or {}).get("pool_amount_usd")),
        Col("maker", "Requested by", "مقدم الطلب", field="maker__email"),
        Col("reason", "Reason", "السبب", field="reason"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(ApprovalRequest, "status")),
        Col("checker", "Decided by", "صاحب القرار", field="checker__email"),
        Col("decided", "Decided", "تاريخ القرار", type="datetime", field="decided_at"),
        Col("note", "Decision note", "ملاحظة القرار", field="decision_note", default=False),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(ApprovalRequest, "status")),
               Filter("kind", "Operation", "العملية", "multi", field="kind", choices=choices_of(ApprovalRequest, "kind"))]

    def base_queryset(self):
        return ApprovalRequest.objects.select_related("maker", "checker")


@register
class Exceptions(Dataset):
    key, en, ar, module, entity = "exceptions", "Exceptions", "قائمة الاستثناءات", "M12", "exception"
    date_field = "detected_at"
    party_field = "party"
    test_field = "is_test"
    default_sort = "-detected_at"
    search_fields = ("subject_ref", "party__email", "property__name", "key")
    columns = [
        ref_col("exception"),
        Col("detected", "Detected", "تاريخ الاكتشاف", type="datetime", field="detected_at"),
        Col("kind", "Type", "النوع", type="status", field="kind", choices=choices_of(ReconException, "kind")),
        Col("subject", "Record", "السجل", type="ref", field="subject_ref"),
        Col("party", "Party", "الطرف", field="party__email", category="personal", link=("investor", "party_id")),
        Col("property", "Property", "العقار", field="property__name", link=("property", "property_id")),
        Col("amount", "Amount (USD)", "المبلغ (دولار)", type="money", field="amount_usd", agg="sum"),
        Col("expected", "Expected", "المتوقع", field="expected", localize=exception_text),
        Col("actual", "Actual", "الفعلي", field="actual", localize=exception_text),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(ReconException, "status")),
        Col("assignee", "Owner", "المسؤول", field="assignee__email"),
        Col("still_present", "Still present", "ما زال قائماً", type="bool", field="still_present"),
        Col("action", "Action taken", "الإجراء المتخذ", field="action_taken", default=False),
        Col("resolved", "Resolved", "تاريخ الحل", type="datetime", field="resolved_at", default=False),
        Col("age_days", "Age (days)", "العمر (أيام)", type="int",
            value=lambda o: ((o.resolved_at or _now()) - o.detected_at).days),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(ReconException, "status")),
               Filter("kind", "Type", "النوع", "multi", field="kind", choices=choices_of(ReconException, "kind")),
               Filter("open_only", "Open only", "المفتوحة فقط", "bool",
                      apply=lambda qs, v: qs.filter(status__in=["open", "in_progress"]) if v in (True, "true", "1") else qs)]

    def base_queryset(self):
        return ReconException.objects.select_related("party", "property", "assignee")


@register
class ReconRuns(Dataset):
    key, en, ar, module, entity = "recon_runs", "Reconciliation runs", "عمليات المطابقة", "M09", "recon_run"
    date_field = "started_at"
    default_sort = "-started_at"
    columns = [
        Col("started", "Started", "البداية", type="datetime", field="started_at"),
        Col("kind", "Check", "الفحص", type="status", field="kind", choices=choices_of(ReconciliationRun, "kind")),
        Col("checked", "Records checked", "السجلات المفحوصة", type="int", field="checked", agg="sum"),
        Col("matched", "Matched", "المتطابقة", type="int", field="matched", agg="sum"),
        Col("exceptions", "Exceptions", "الاستثناءات", type="int", field="exceptions_found", agg="sum"),
        Col("finished", "Finished", "النهاية", type="datetime", field="finished_at"),
        Col("by", "Triggered by", "بدأها", value=lambda o: o.triggered_by.email if o.triggered_by_id else "schedule"),
    ]
    filters = [Filter("kind", "Check", "الفحص", "multi", field="kind", choices=choices_of(ReconciliationRun, "kind"))]

    def base_queryset(self):
        return ReconciliationRun.objects.select_related("triggered_by")


@register
class GatewayEvents(Dataset):
    key, en, ar, module, entity = "gateway_events", "Payment gateway events", "أحداث بوابات الدفع", "M09", "gateway_event"
    date_field = "received_at"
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


@register
class PlatformLedger(Dataset):
    key, en, ar, module, entity = "platform_ledger", "Platform ledger", "دفتر المنصة", "M09", "ledger"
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
        Col("source_type", "Source type", "نوع المصدر", field="source_type", default=False),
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


@register
class StatementLines(Dataset):
    key, en, ar, module, entity = "statement_lines", "Bank statement lines", "حركات كشف الحساب البنكي", "M09", "statement_line"
    date_field = "booked_on"
    default_sort = "-booked_on"
    search_fields = ("reference", "counterparty", "description")
    columns = [
        Col("booked", "Booked", "تاريخ القيد", type="date", field="booked_on"),
        Col("account", "Account", "الحساب", field="account__label"),
        Col("amount", "Amount", "المبلغ", type="money", field="amount", agg="sum"),
        Col("currency", "Currency", "العملة", field="currency"),
        Col("reference", "Reference", "المرجع", field="reference", category="bank"),
        Col("counterparty", "Counterparty", "الطرف المقابل", field="counterparty", category="bank"),
        Col("description", "Description", "الوصف", field="description"),
        Col("matched", "Matched to", "مطابق مع", type="ref",
            value=lambda o: ref_for(o.matched_type, o.matched_id) if o.matched_type else ""),
        Col("batch", "Import batch", "دفعة الاستيراد", field="import_batch", default=False),
    ]
    filters = [Filter("unmatched", "Unmatched only", "غير المطابقة فقط", "bool",
                      apply=lambda qs, v: qs.filter(matched_id="") if v in (True, "true", "1") else qs),
               Filter("direction", "Direction", "الاتجاه", "choice",
                      choices={"in": ("Money in", "وارد"), "out": ("Money out", "صادر")},
                      apply=lambda qs, v: qs.filter(amount__gt=0) if v == "in" else qs.filter(amount__lt=0) if v == "out" else qs)]

    def base_queryset(self):
        return BankStatementLine.objects.select_related("account")


@register
class Documents(Dataset):
    key, en, ar, module, entity = "documents", "Document archive", "أرشيف المستندات", "M03", "document"
    date_field = "submitted_at"
    party_field = "party_user"
    test_field = "party_user__is_test"
    default_sort = "-submitted_at"
    search_fields = ("party_user__email", "document_label", "document_type", "verification_ref", "file_name")
    columns = [
        Col("party", "Party", "الطرف", field="party_user__email", category="personal", link=("investor", "party_user_id")),
        Col("party_type", "Party type", "نوع الطرف", type="status", field="party_type",
            choices=choices_of(ArchivedDocument, "party_type")),
        Col("type", "Document", "المستند", field="document_label", category="id_documents"),
        Col("doc_type", "Document type", "نوع المستند", field="document_type", default=False),
        Col("country", "Country", "الدولة", type="country", field="country"),
        Col("submitted", "Submitted", "تاريخ التقديم", type="datetime", field="submitted_at"),
        Col("expires", "Expires", "تاريخ الانتهاء", type="date", field="expires_on"),
        Col("review", "Review", "المراجعة", type="status", field="review_status",
            choices=choices_of(ArchivedDocument, "review_status")),
        Col("version", "Version", "الإصدار", type="int", field="version", default=False),
        Col("approved_version", "Approved version", "الإصدار المعتمد", type="bool", field="is_approved_version", default=False),
        Col("archive", "Archive status", "حالة الأرشفة", type="status", field="archive_status",
            choices=choices_of(ArchivedDocument, "archive_status")),
        Col("archived", "Archived", "تاريخ الأرشفة", type="datetime", field="archived_at", default=False),
        Col("reference", "Verification ref", "مرجع التحقق", field="verification_ref", category="id_documents", default=False),
        Col("sha256", "Fingerprint (SHA-256)", "البصمة (SHA-256)", type="hash", field="sha256", default=False),
    ]
    filters = [
        Filter("party_type", "Party type", "نوع الطرف", "multi", field="party_type",
               choices=choices_of(ArchivedDocument, "party_type")),
        Filter("archive", "Archive status", "حالة الأرشفة", "multi", field="archive_status",
               choices=choices_of(ArchivedDocument, "archive_status")),
        Filter("review", "Review", "المراجعة", "multi", field="review_status",
               choices=choices_of(ArchivedDocument, "review_status")),
        Filter("expiring", "Expired or expiring in 30 days", "منتهي أو ينتهي خلال 30 يوماً", "bool",
               apply=lambda qs, v: qs.filter(expires_on__lte=_today_plus(30)) if v in (True, "true", "1") else qs),
        Filter("expired", "Expired", "منتهي الصلاحية", "bool",
               apply=lambda qs, v: qs.filter(expires_on__lt=_today_plus(0)) if v in (True, "true", "1") else qs),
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


def _today_plus(days):
    import datetime as dt
    from django.utils import timezone
    return timezone.localdate() + dt.timedelta(days=days)


def _ref(obj):
    from apps.control.refs import ref
    return ref(obj)
