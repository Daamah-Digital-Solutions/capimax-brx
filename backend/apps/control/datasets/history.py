"""History & data quality (M14), exchange rates (M09) and funding packs (M16): snapshots and their
rows (reports as of a past date), the data & KPI dictionary, approved reports and their later
corrections."""
from __future__ import annotations

from django.db.models import IntegerField
from django.db.models.fields.json import KT
from django.db.models.functions import Cast
from django.utils import timezone

from apps.control.models import (
    ApprovedReport, DataDictionaryEntry, FundingPack, FxRate, QualityResult, QualityRun, ReportCorrection, Snapshot,
    SnapshotRow,
)

from .base import Col, Dataset, Filter, register
from .helpers import RoleNames, choices_of, ref_col

ROLE_NAMES = RoleNames()


class _LazyChoices(dict):
    """{value: (en, ar)} built on first use — names that come from registries loaded after this module
    (ttl: seconds after which records-based names are read again)."""

    def __init__(self, build, ttl=None):
        super().__init__()
        self._build, self._done, self._ttl, self._at = build, False, ttl, 0.0

    def _fill(self):
        import time

        if not self._done or (self._ttl and time.monotonic() - self._at > self._ttl):
            fresh = self._build()
            dict.clear(self)
            dict.update(self, fresh)
            self._done, self._at = True, time.monotonic()
        return self

    def __contains__(self, k):
        return dict.__contains__(self._fill(), k)

    def __getitem__(self, k):
        return dict.__getitem__(self._fill(), k)

    def __iter__(self):
        return dict.__iter__(self._fill())

    def __len__(self):
        return dict.__len__(self._fill())

    def __bool__(self):
        return True

    def get(self, k, d=None):
        return dict.get(self._fill(), k, d)

    def items(self):
        return dict.items(self._fill())

    def keys(self):
        return dict.keys(self._fill())

    def values(self):
        return dict.values(self._fill())


@register
class Snapshots(Dataset):
    key, en, ar, module, entity = "snapshots", "Historical snapshots", "اللقطات التاريخية", "M14", "snapshot"
    description_en = "Balances, holdings, arrears and provider balances frozen at a point in time (DF-16)."
    description_ar = "الأرصدة والحيازات والمتأخرات وأرصدة مزودي السيولة مجمّدة في لحظة زمنية (DF-16)."
    date_field = "as_of"
    default_sort = "-as_of"
    columns = [
        ref_col("snapshot"),
        Col("as_of", "Taken at", "وقت الالتقاط", type="datetime", field="as_of"),
        Col("kind", "Type", "النوع", type="status", field="kind", choices=choices_of(Snapshot, "kind")),
        Col("balances", "Wallet balances (USD)", "أرصدة المحافظ (دولار)", type="money",
            value=lambda o: o.totals.get("balances")),
        Col("holdings_units", "Units held", "الوحدات المملوكة", type="int", value=lambda o: o.totals.get("holdings_units")),
        Col("arrears", "Arrears (USD)", "المتأخرات (دولار)", type="money", value=lambda o: o.totals.get("arrears")),
        Col("outstanding", "Installments not yet due (USD)", "أقساط لم تستحق بعد (دولار)", type="money",
            value=lambda o: o.totals.get("outstanding")),
        Col("lp_balances", "Provider balances (USD)", "أرصدة مزودي السيولة (دولار)", type="money",
            value=lambda o: o.totals.get("lp_balances")),
        # the records its totals are made of: test accounts left out, as in the totals
        Col("rows", "Records", "السجلات", type="int", value=lambda o: o.totals.get("live_rows", o.totals.get("rows"))),
        Col("reconstructed", "Rebuilt from records", "أُعيد بناؤها من السجلات", type="bool", field="reconstructed"),
    ]
    filters = [Filter("kind", "Type", "النوع", "multi", field="kind", choices=choices_of(Snapshot, "kind")),
               Filter("reconstructed", "Rebuilt from records", "أُعيد بناؤها من السجلات", "bool",
                      apply=lambda qs, v: qs.filter(reconstructed=v in (True, "true", "1")))]

    def base_queryset(self):
        return Snapshot.objects.all()


def _snap_name(snap):
    """A snapshot named by the day whose close it holds (a run just after midnight closes the day
    before) — a rebuilt one says so, a manual reading gives the time it was taken."""
    from apps.control.history import close_day, holds_close

    day = close_day(snap).isoformat()  # UTC, as every Control Center date
    if snap.kind != Snapshot.Kind.MANUAL and not holds_close(snap):
        hm = timezone.localtime(snap.as_of).strftime("%H:%M")
        return (f"{day} (reading at {hm}, not a close)", f"{day} (قراءة الساعة {hm}، ليست إقفالاً)")
    if snap.kind == Snapshot.Kind.MANUAL:
        hm = timezone.localtime(snap.as_of).strftime("%H:%M")
        return (f"{day} (manual, {hm})", f"{day} (يدوية، {hm})")
    if snap.reconstructed:
        return (f"close of {day} (rebuilt)", f"إقفال {day} (أُعيد بناؤها)")
    return (f"close of {day}", f"إقفال {day}")


def _snapshot_day(pk):
    snap = Snapshot.objects.filter(pk=pk).first()
    return _snap_name(snap) if snap is not None else None


def _snapshot_choices():
    return {str(s.pk): _snap_name(s) for s in Snapshot.objects.order_by("-as_of")[:120]}


def _snap_label(o):
    from .base import LANG

    return _snap_name(o.snapshot)[1 if LANG.get() == "ar" else 0]


@register
class SnapshotRows(Dataset):
    key, en, ar, module, entity = "snapshot_rows", "Figures as of a reference date", "الأرقام في تاريخ مرجعي", "M14", "investor"
    description_en = "One snapshot's records: each wallet balance, holding, installment in arrears or not yet due and provider balance as it stood."
    description_ar = "سجلات لقطة واحدة: كل رصيد محفظة وحيازة وقسط متأخر أو لم يستحق بعد ورصيد مزود سيولة كما كان."
    open_field = "user_id"   # a row opens its account; it is identified by itself (one person has several)
    party_field = "user"
    property_field = "property"
    pin_labels = {"snapshot_id": ("Snapshot of", "لقطة", lambda v: _snapshot_day(v))}
    test_field = "is_test"
    default_sort = "-amount_usd"
    search_fields = ("user__email", "property__name", "ref")
    columns = [
        Col("snapshot", "Snapshot", "اللقطة", field="snapshot_id", value=_snap_label, default=False),
        Col("subject", "Record type", "نوع السجل", type="status", field="subject", choices=choices_of(SnapshotRow, "subject")),
        Col("party", "Account", "الحساب", field="user__email", category="personal", link=("investor", "user_id")),
        Col("property", "Property", "العقار", field="property__name", link=("property", "property_id")),
        # a total adds up one snapshot's records of one kind — never balances across days or a wallet
        # balance with a holding's value
        Col("units", "Units", "الوحدات", type="number", field="quantity", agg="sum", total_within=("snapshot", "subject")),
        Col("amount", "Amount (USD)", "المبلغ (دولار)", type="money", field="amount_usd", agg="sum",
            total_within=("snapshot", "subject")),
        Col("reserved", "Reserved (USD)", "المحجوز (دولار)", type="money", value=lambda o: o.data.get("reserved")),
        Col("due_date", "Installment due", "استحقاق القسط", type="date", value=lambda o: o.data.get("due_date")),
        Col("days_overdue", "Days overdue", "أيام التأخير", type="int",
            annot=Cast(KT("data__days_overdue"), IntegerField()), agg="avg"),
        Col("record", "Record", "السجل", field="ref", default=False),
    ]
    filters = [Filter("snapshot", "Snapshot", "اللقطة", "choice", field="snapshot_id",
                      choices=_LazyChoices(_snapshot_choices, ttl=60)),
               Filter("subject", "Record type", "نوع السجل", "multi", field="subject",
                      choices=choices_of(SnapshotRow, "subject"))]

    def base_queryset(self):
        return SnapshotRow.objects.select_related("user", "property", "snapshot")


def _check_names():
    from apps.control.quality import CHECKS

    return {c.code: (c.en, c.ar) for c in CHECKS}


def _source_names():
    from apps.control.datasets import all_datasets

    return {d.key: (d.en, d.ar) for d in all_datasets().values()}


def _quality_groups():
    from apps.control.quality import GROUPS

    return dict(GROUPS)


SEVERITY = {"high": ("High", "عالية"), "medium": ("Medium", "متوسطة"), "low": ("Low", "منخفضة")}
RUN_KIND = {"daily": ("Daily", "يومي"), "manual": ("Run by staff", "شغّله الفريق")}


@register
class QualityResults(Dataset):
    key, en, ar, module, entity = "quality_results", "Data-quality history", "سجل جودة البيانات", "M14", None
    description_en = ("One row per data-quality check at each recorded run (daily, and whenever staff re-run the "
                      "checks): how many records failed it then — the history that shows what corrections changed.")
    description_ar = ("صف لكل فحص من فحوص جودة البيانات في كل تشغيل مسجّل (يومياً، وكلما أعاد الفريق الفحص): كم سجلاً "
                      "لم يجتزه حينها — السجل الذي يبيّن ما غيّرته التصحيحات.")
    date_field = "run__at"
    default_sort = "-run__at"
    # a run that also counted test records is left out unless test data is asked for — so one check's
    # counts over time compare like with like (the daily run never counts test records)
    test_field = "run__include_test"
    columns = [
        Col("run_at", "Recorded", "وقت التسجيل", type="datetime", field="run__at",
            description_en="When the checks were run and kept.", description_ar="وقت تشغيل الفحوص وحفظ نتائجها."),
        Col("kind", "Run", "التشغيل", type="status", field="run__kind", choices=RUN_KIND,
            description_en="Daily (recorded automatically each day) or run by a staff member.",
            description_ar="يومي (يُسجَّل تلقائياً كل يوم) أو شغّله أحد أعضاء الفريق."),
        Col("run_by", "Run by", "شغّله", field="run__run_by__email", category="personal", default=False,
            description_en="The staff member who re-ran the checks; blank for the daily run.",
            description_ar="عضو الفريق الذي أعاد تشغيل الفحوص؛ فارغ في التشغيل اليومي."),
        Col("check", "Check", "الفحص", type="status", field="code", choices=_LazyChoices(_check_names),
            description_en="The data-quality check.", description_ar="فحص جودة البيانات."),
        Col("group", "Group", "المجموعة", type="status", field="group", choices=_LazyChoices(_quality_groups),
            description_en="Missing fields, possible duplicates or unlinked records.",
            description_ar="حقول ناقصة أو سجلات مكررة محتملة أو سجلات غير مربوطة."),
        Col("source", "List checked", "القائمة المفحوصة", type="status", field="dataset",
            choices=_LazyChoices(_source_names),
            description_en="The list of records the check reads.", description_ar="قائمة السجلات التي يقرؤها الفحص."),
        Col("severity", "Severity", "الأهمية", type="status", field="severity", choices=SEVERITY,
            description_en="How much a failing record matters: high, medium or low.",
            description_ar="مدى أهمية السجل غير المطابق: عالية أو متوسطة أو منخفضة."),
        Col("records", "Records checked", "السجلات المفحوصة", type="int", field="records",
            description_en="How many records the list held at that run; blank when it held none (not measurable, not a pass).",
            description_ar="عدد السجلات في القائمة عند ذلك التشغيل؛ فارغ حين لم تكن فيها سجلات (غير قابل للقياس، وليس نجاحاً)."),
        Col("failing", "Failing", "غير المطابقة", type="int", field="failing",
            description_en="How many of them failed the check at that run; blank when there was nothing to check.",
            description_ar="عدد ما لم يجتز الفحص منها عند ذلك التشغيل؛ فارغ حين لم يكن هناك ما يُفحص."),
        Col("include_test", "Test data included", "تشمل بيانات الاختبار", type="bool", field="run__include_test",
            default=False, description_en="Whether the run also counted test records (the daily run never does).",
            description_ar="هل احتسب التشغيل سجلات الاختبار أيضاً (التشغيل اليومي لا يحتسبها أبداً)."),
    ]
    filters = [
        Filter("check", "Check", "الفحص", "multi", field="code", choices=_LazyChoices(_check_names)),
        Filter("group", "Group", "المجموعة", "multi", field="group", choices=_LazyChoices(_quality_groups)),
        Filter("severity", "Severity", "الأهمية", "multi", field="severity", choices=SEVERITY),
        Filter("kind", "Run", "التشغيل", "multi", field="run__kind", choices=RUN_KIND),
    ]

    def base_queryset(self):
        return QualityResult.objects.select_related("run", "run__run_by")


@register
class Dictionary(Dataset):
    key, en, ar, module, entity = "dictionary", "Data & KPI dictionary", "قاموس البيانات والمؤشرات", "M14", "dictionary"
    description_en = "The approved meaning, source and calculation of every data source, field and KPI (DF-20)."
    description_ar = "المعنى المعتمد ومصدر وطريقة حساب كل مصدر بيانات وحقل ومؤشر (DF-20)."
    default_sort = "key"
    search_fields = ("key", "name_en", "name_ar", "definition_en", "definition_ar", "owner_team")
    columns = [
        Col("kind", "Type", "النوع", type="status", field="kind", choices=choices_of(DataDictionaryEntry, "kind")),
        Col("key", "Key", "المفتاح", field="key"),
        Col("module", "Module", "الوحدة", field="module"),
        Col("name_en", "Name (English)", "الاسم (إنجليزي)", field="name_en"),
        Col("name_ar", "Name (Arabic)", "الاسم (عربي)", field="name_ar"),
        Col("definition_en", "Definition", "التعريف (إنجليزي)", field="definition_en"),
        Col("definition_ar", "Definition (Arabic)", "التعريف", field="definition_ar"),
        Col("source", "Source", "المصدر (إنجليزي)", field="source", default=False),
        Col("source_ar", "Source (Arabic)", "المصدر", field="source_ar", default=False),
        Col("method", "Calculation", "طريقة الحساب (إنجليزي)", field="method", default=False),
        Col("method_ar", "Calculation (Arabic)", "طريقة الحساب", field="method_ar", default=False),
        Col("refresh", "Update", "التحديث (إنجليزي)", field="refresh", default=False),
        Col("category", "Data category", "فئة البيانات", type="status", field="data_category",
            choices={"general": ("General", "عام"), "numbers": ("Numbers", "أرقام"), "personal": ("Personal data", "بيانات شخصية"),
                     "id_documents": ("Identity documents", "مستندات تعريفية"), "bank": ("Bank data", "بيانات بنكية")}),
        Col("refresh_ar", "Update (Arabic)", "التحديث", field="refresh_ar", default=False),
        Col("owner_team", "Owning team", "الفريق المسؤول", type="status", field="owner_team", choices=ROLE_NAMES),
        Col("approved", "Approved", "معتمد", type="bool", field="approved"),
        Col("approved_by", "Approved by", "اعتمده", field="approved_by__email", category="personal", default=False),
        Col("approved_at", "Approved on", "تاريخ الاعتماد", type="datetime", field="approved_at", default=False),
        Col("updated_at", "Last change", "آخر تغيير", type="datetime", field="updated_at", default=False),
    ]
    filters = [
        Filter("kind", "Type", "النوع", "multi", field="kind", choices=choices_of(DataDictionaryEntry, "kind")),
        Filter("module", "Module", "الوحدة", "text", field="module"),
        Filter("dataset", "Data source", "مصدر البيانات", "text", field="dataset"),
        Filter("approved", "Approved", "معتمد", "bool",
               apply=lambda qs, v: qs.filter(approved=v in (True, "true", "1"))),
        Filter("owner_team", "Owning team", "الفريق المسؤول", "multi", field="owner_team", choices=ROLE_NAMES),
    ]

    def base_queryset(self):
        return DataDictionaryEntry.objects.select_related("approved_by")

    def queryset(self, profile=False):
        from apps.control.history import ensure_dictionary_fresh

        ensure_dictionary_fresh()   # a deploy that added or reworded a field shows at once
        return super().queryset(profile)


@register
class ApprovedReports(Dataset):
    key, en, ar, module, entity = "approved_reports", "Approved reports archive", "أرشيف التقارير المعتمدة", "M14", "approved_report"
    date_field = "approved_at"
    default_sort = "-approved_at"
    search_fields = ("title", "library_code", "period_label")
    columns = [
        ref_col("approved_report"),
        Col("approved_at", "Approved", "تاريخ الاعتماد", type="datetime", field="approved_at"),
        Col("title", "Report", "التقرير", field="title"),
        Col("code", "Library report", "تقرير المكتبة", field="library_code"),
        Col("period", "Period", "الفترة", field="period_label"),
        Col("as_of", "Figures as of", "الأرقام حتى", type="datetime", field="as_of"),
        Col("by", "Approved by", "اعتمده", field="approved_by__email", category="personal"),
        Col("corrections", "Later corrections", "التصحيحات اللاحقة", type="int",
            value=lambda o: o.corrections.count()),
        Col("hash", "Data fingerprint", "بصمة البيانات", field="data_hash", default=False),
    ]

    def base_queryset(self):
        return ApprovedReport.objects.select_related("approved_by")


@register
class ReportCorrections(Dataset):
    key, en, ar, module, entity = "report_corrections", "Corrections after approval", "التصحيحات بعد الاعتماد", "M14", "approved_report"
    open_field = "report_id"   # a correction opens its approved report (a report may have several)
    date_field = "recorded_at"
    default_sort = "-recorded_at"
    columns = [
        ref_col("approved_report", link_field="report_id"),
        Col("recorded_at", "Recorded", "تاريخ التسجيل", type="datetime", field="recorded_at"),
        Col("report", "Report", "التقرير", field="report__title", link=("approved_report", "report_id")),
        Col("figure", "Figure", "الرقم", field="figure"),
        # A report's figure is an aggregate: shown to roles that see figures — masked ones too, as on the
        # approved report's page — and hidden from roles without them.
        Col("approved", "As approved", "كما اعتُمد", field="value_as_approved", category="numbers", masker=lambda v: v),
        Col("now", "Corrected value", "القيمة المصححة", field="value_now", category="numbers", masker=lambda v: v),
        Col("explanation", "Explanation", "التوضيح", field="explanation"),
        Col("audit_ref", "Audit reference", "مرجع التدقيق", type="ref", field="audit_ref"),
        Col("by", "Recorded by", "سجّله", field="recorded_by__email", category="personal"),
    ]

    def base_queryset(self):
        return ReportCorrection.objects.select_related("report", "recorded_by")


@register
class FxRates(Dataset):
    key, en, ar, module, entity = "fx_rates", "Exchange rates", "أسعار الصرف", "M09", "fx_rate"
    description_en = "USD value of one unit of each currency on each date — kept with every converted transaction (DF-07)."
    description_ar = "قيمة الوحدة الواحدة من كل عملة بالدولار في كل تاريخ — تُحفظ مع كل عملية محوّلة (DF-07)."
    date_field = "rate_date"
    default_sort = "-rate_date"
    search_fields = ("currency", "source")
    columns = [
        Col("date", "Rate date", "تاريخ السعر", type="date", field="rate_date"),
        Col("currency", "Currency", "العملة", field="currency"),
        Col("rate", "USD per unit", "دولار لكل وحدة", type="number", field="rate_to_usd"),
        Col("source", "Source", "المصدر", field="source"),
        Col("recorded", "Recorded", "تاريخ التسجيل", type="datetime", field="created_at", default=False),
    ]
    filters = [Filter("currency", "Currency", "العملة", "text", field="currency", lookup="iexact")]

    def base_queryset(self):
        return FxRate.objects.all()


@register
class FundingPacks(Dataset):
    key, en, ar, module, entity = "funding_packs", "Funding & acquisition packs", "حزم التمويل والاستحواذ", "M16", "funding_pack"
    date_field = "prepared_at"
    default_sort = "-prepared_at"
    search_fields = ("title",)
    columns = [
        ref_col("funding_pack"),
        Col("prepared_at", "Prepared", "تاريخ الإعداد", type="datetime", field="prepared_at"),
        Col("title", "Pack", "الحزمة", field="title"),
        Col("from", "Period from", "الفترة من", type="date", field="period_start"),
        Col("to", "Period to", "الفترة إلى", type="date", field="period_end"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(FundingPack, "status")),
        Col("by", "Prepared by", "أعدّها", field="prepared_by__email", category="personal"),
        Col("approved_by", "Approved by", "اعتمدها", field="approved_by__email", category="personal"),
        Col("approved_at", "Approved", "تاريخ الاعتماد", type="datetime", field="approved_at"),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(FundingPack, "status"))]

    def base_queryset(self):
        return FundingPack.objects.select_related("prepared_by", "approved_by")

