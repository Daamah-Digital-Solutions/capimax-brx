"""History & data quality (M14), exchange rates (M09) and funding packs (M16): snapshots and their
rows (reports as of a past date), the data & KPI dictionary, approved reports and their later
corrections."""
from __future__ import annotations

from django.db.models import IntegerField
from django.db.models.fields.json import KT
from django.db.models.functions import Cast

from apps.control.models import (
    ApprovedReport, DataDictionaryEntry, FundingPack, FxRate, ReportCorrection, Snapshot, SnapshotRow,
)

from .base import Col, Dataset, Filter, register
from .helpers import choices_of, ref_col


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
        Col("rows", "Records", "السجلات", type="int", value=lambda o: o.totals.get("rows")),
        Col("reconstructed", "Rebuilt from records", "أُعيد بناؤها من السجلات", type="bool", field="reconstructed"),
    ]
    filters = [Filter("kind", "Type", "النوع", "multi", field="kind", choices=choices_of(Snapshot, "kind")),
               Filter("reconstructed", "Rebuilt from records", "أُعيد بناؤها من السجلات", "bool",
                      apply=lambda qs, v: qs.filter(reconstructed=v in (True, "true", "1")))]

    def base_queryset(self):
        return Snapshot.objects.all()


def _snapshot_day(pk):
    snap = Snapshot.objects.filter(pk=pk).values_list("as_of", flat=True).first()
    if snap is None:
        return None
    day = snap.date().isoformat()  # UTC, as every Control Center date
    return (day, day)


@register
class SnapshotRows(Dataset):
    key, en, ar, module, entity = "snapshot_rows", "Figures as of a reference date", "الأرقام في تاريخ مرجعي", "M14", "investor"
    description_en = "One snapshot's records: each wallet balance, holding, installment in arrears or not yet due and provider balance as it stood."
    description_ar = "سجلات لقطة واحدة: كل رصيد محفظة وحيازة وقسط متأخر أو لم يستحق بعد ورصيد مزود سيولة كما كان."
    id_field = "user_id"
    party_field = "user"
    property_field = "property"
    pin_labels = {"snapshot_id": ("Snapshot of", "لقطة", lambda v: _snapshot_day(v))}
    test_field = "is_test"
    default_sort = "-amount_usd"
    search_fields = ("user__email", "property__name", "ref")
    columns = [
        Col("subject", "Record type", "نوع السجل", type="status", field="subject", choices=choices_of(SnapshotRow, "subject")),
        Col("party", "Account", "الحساب", field="user__email", category="personal", link=("investor", "user_id")),
        Col("property", "Property", "العقار", field="property__name", link=("property", "property_id")),
        Col("units", "Units", "الوحدات", type="number", field="quantity", agg="sum"),
        Col("amount", "Amount (USD)", "المبلغ (دولار)", type="money", field="amount_usd", agg="sum"),
        Col("reserved", "Reserved (USD)", "المحجوز (دولار)", type="money", value=lambda o: o.data.get("reserved")),
        Col("due_date", "Installment due", "استحقاق القسط", type="date", value=lambda o: o.data.get("due_date")),
        Col("days_overdue", "Days overdue", "أيام التأخير", type="int",
            annot=Cast(KT("data__days_overdue"), IntegerField()), agg="avg"),
        Col("record", "Record", "السجل", field="ref", default=False),
    ]
    filters = [Filter("subject", "Record type", "نوع السجل", "multi", field="subject",
                      choices=choices_of(SnapshotRow, "subject"))]

    def base_queryset(self):
        return SnapshotRow.objects.select_related("user", "property")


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
        Col("refresh", "Update", "التحديث", field="refresh", default=False),
        Col("category", "Data category", "فئة البيانات", type="status", field="data_category",
            choices={"general": ("General", "عام"), "numbers": ("Numbers", "أرقام"), "personal": ("Personal data", "بيانات شخصية"),
                     "id_documents": ("Identity documents", "مستندات تعريفية"), "bank": ("Bank data", "بيانات بنكية")}),
        Col("owner_team", "Owning team", "الفريق المسؤول", field="owner_team"),
        Col("approved", "Approved", "معتمد", type="bool", field="approved"),
        Col("approved_at", "Approved on", "تاريخ الاعتماد", type="datetime", field="approved_at", default=False),
    ]
    filters = [
        Filter("kind", "Type", "النوع", "multi", field="kind", choices=choices_of(DataDictionaryEntry, "kind")),
        Filter("module", "Module", "الوحدة", "text", field="module"),
        Filter("dataset", "Data source", "مصدر البيانات", "text", field="dataset"),
        Filter("approved", "Approved", "معتمد", "bool",
               apply=lambda qs, v: qs.filter(approved=v in (True, "true", "1"))),
    ]

    def base_queryset(self):
        return DataDictionaryEntry.objects.all()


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
    id_field = "report_id"
    date_field = "recorded_at"
    default_sort = "-recorded_at"
    columns = [
        ref_col("approved_report", link_field="report_id"),
        Col("recorded_at", "Recorded", "تاريخ التسجيل", type="datetime", field="recorded_at"),
        Col("report", "Report", "التقرير", field="report__title", link=("approved_report", "report_id")),
        Col("figure", "Figure", "الرقم", field="figure"),
        Col("approved", "As approved", "كما اعتُمد", field="value_as_approved"),
        Col("now", "Corrected value", "القيمة المصححة", field="value_now"),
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

