"""
The registers' lists (apps/registers): provider fees & subscriptions, technical assets & renewals,
expenses & their documents, ownership & rights — each one a dataset like every other list of the
Control Center, so its screen, search, totals, drill-downs, reports and exports are the same records
(P-02), and the role's register matrix decides who may open it (`register_section`).
"""
from __future__ import annotations

import datetime as dt

from django.db.models import (Case, CharField, Count, DecimalField, ExpressionWrapper, F, IntegerField, OuterRef, Q,
                              Subquery, Sum, Value, When)
from django.db.models.functions import Coalesce, ExtractMonth, ExtractYear, Greatest, NullIf
from django.db.models.signals import post_save
from django.utils import timezone

from apps.registers import labels as L
from apps.registers.models import (AssetEvent, Expense, ExpenseAllocation, ExpensePayment, Option, Provider,
                                   ProviderFee, ProviderService, RecurringExpense, RegisterAlert, RegisterDocument,
                                   RightRecord, ServiceRate, TechAsset)

from .base import Col, Dataset, Filter, register
from .helpers import bool_choices, sub_count

D2 = DecimalField(max_digits=20, decimal_places=2)
YES_NO = bool_choices(("Yes", "نعم"), ("No", "لا"))
COUNTED = ["approved", "partly_paid", "paid"]


def _today():
    return timezone.localdate()


_AR_NAMES: dict = {}


def _ar_names():
    """English → Arabic names of the list entries and providers (cached; cleared when one is saved)."""
    if not _AR_NAMES:
        _AR_NAMES["option"] = {o.name_en: o.name_ar for o in Option.objects.exclude(name_ar="")}
        _AR_NAMES["provider"] = {p.name: p.name_ar for p in Provider.objects.exclude(name_ar="")}
    return _AR_NAMES


def _forget_names(**_kw):
    _AR_NAMES.clear()


post_save.connect(_forget_names, sender=Option, dispatch_uid="registers_option_names")
post_save.connect(_forget_names, sender=Provider, dispatch_uid="registers_provider_names")


def _option_name_in(text, lang):
    """A grouped figure buckets on the English name of a list entry; an Arabic reader sees its Arabic name."""
    if lang != "ar" or not text:
        return text
    return _ar_names()["option"].get(text, text)


def _provider_name_in(text, lang):
    if lang != "ar" or not text:
        return text
    return _ar_names()["provider"].get(text, text)


def opt_col(key, en, ar, path, **kw):
    """An entry of an editable list (platform, entity, category…) in the reader's language."""
    return Col(key, en, ar, field=f"{path}__name_en", field_ar=f"{path}__name_ar", localize=_option_name_in, **kw)


def _opt_choices(kind):
    def get():
        return {str(o.pk): (o.name_en, o.name_ar or o.name_en) for o in Option.objects.filter(kind=kind)}
    return get


def _provider_choices():
    return {str(p.pk): (p.name, p.name_ar or p.name) for p in Provider.objects.only("id", "name", "name_ar")}


def doc_count(record_type):
    """Current documents kept with each record (its own and those linked to it)."""
    from apps.registers.models import DocumentLink

    own = (RegisterDocument.objects.filter(record_type=record_type, record_id=Cast_pk(), is_current=True)
           .exclude(status="withdrawn").order_by().values("record_type").annotate(c=Count("pk")).values("c"))
    linked = (DocumentLink.objects.filter(record_type=record_type, record_id=Cast_pk(), document__is_current=True)
              .order_by().values("record_type").annotate(c=Count("pk")).values("c"))
    return Coalesce(Subquery(own, output_field=IntegerField()), Value(0)) + \
        Coalesce(Subquery(linked, output_field=IntegerField()), Value(0))


def Cast_pk():
    from django.db.models.functions import Cast

    return Cast(OuterRef("pk"), output_field=CharField())


# --------------------------------------------------------------------------- #
# The monthly cost of a subscription in USD — one definition for the list, the dashboard and the
# commitments figure (one-time and usage-based costs are not commitments; cancelled assets neither)
# --------------------------------------------------------------------------- #
def months_of_term():
    span = (ExtractYear("end_date") - ExtractYear("start_date")) * 12 + ExtractMonth("end_date") - ExtractMonth("start_date")
    return Case(When(start_date__isnull=False, end_date__isnull=False, then=Greatest(span, Value(1))),
                default=Value(24), output_field=IntegerField())


def monthly_usd():
    return Case(
        When(status="cancelled", then=Value(None)),
        When(billing_cycle="monthly", then=F("total_usd")),
        When(billing_cycle="quarterly", then=ExpressionWrapper(F("total_usd") / Value(3), output_field=D2)),
        When(billing_cycle="annual", then=ExpressionWrapper(F("total_usd") / Value(12), output_field=D2)),
        When(billing_cycle="multi_year", then=ExpressionWrapper(F("total_usd") / months_of_term(), output_field=D2)),
        default=Value(None), output_field=D2)


def next_date():
    return Coalesce("renewal_date", "end_date")


# --------------------------------------------------------------------------- #
# 1 — providers, services, fees
# --------------------------------------------------------------------------- #
@register
class Providers(Dataset):
    key, en, ar, module, entity = "providers", "Service providers", "مزودو الخدمات", "M17", "provider"
    register_section = "fees"
    default_sort = "name"
    date_field = "created_at"
    search_fields = ("name", "name_ar", "account_ref", "contact_name")
    columns = [
        Col("name", "Provider", "المزود", field="name", field_ar="name_ar", link=("provider", "pk")),
        opt_col("category", "Category", "التصنيف", "category"),
        Col("services", "Services", "الخدمات", type="int", annot=sub_count(ProviderService, "provider")),
        Col("fees", "Fees recorded", "الرسوم المسجلة", type="int", annot=sub_count(ProviderFee, "provider")),
        Col("fees_usd", "Fees (USD)", "الرسوم (دولار)", type="money", agg="sum",
            annot=Coalesce(Subquery(ProviderFee.objects.filter(provider=OuterRef("pk"), is_test=False)
                                    .exclude(payment_status="cancelled").order_by().values("provider")
                                    .annotate(s=Sum("total_usd")).values("s"), output_field=D2), Value(0, output_field=D2))),
        Col("account", "Our account there", "حسابنا لديه", field="account_ref", default=False),
        Col("contact", "Contact", "جهة التواصل", field="contact_name", category="personal", default=False),
        Col("contact_email", "Contact e-mail", "بريد التواصل", type="email", field="contact_email", category="personal",
            default=False),
        Col("website", "Website", "الموقع", field="website", default=False),
        Col("integration", "Automatic import", "الاستيراد الآلي", type="status", field="integration",
            choices={"stripe": ("Stripe", "Stripe"), "nowpayments": ("NOWPayments", "NOWPayments")}),
        Col("active", "Active", "فعال", type="bool", field="is_active", choices=YES_NO),
    ]
    filters = [Filter("category", "Category", "التصنيف", "choice", field="category_id",
                      choices=_opt_choices(Option.Kind.PROVIDER_CATEGORY)),
               Filter("active", "Active", "فعال", "bool", field="is_active")]

    def base_queryset(self):
        return Provider.objects.select_related("category")


def _current_price(svc):
    r = svc.rate_on(_today())
    if r is None:
        return ""
    pct = f"{r.percent.normalize():f}% + " if r.percent else ""
    return f"{pct}{r.price.normalize():f} {r.currency}"


@register
class ProviderServices(Dataset):
    key, en, ar, module, entity = "provider_services", "Provider services & agreed prices", "خدمات المزودين والأسعار المتفق عليها", "M17", ""
    register_section = "fees"
    default_sort = "provider__name"
    search_fields = ("name", "name_ar", "provider__name", "account_ref")
    columns = [
        Col("provider", "Provider", "المزود", field="provider__name", field_ar="provider__name_ar", localize=_provider_name_in, link=("provider", "provider_id")),
        Col("name", "Service", "الخدمة", field="name", field_ar="name_ar"),
        Col("basis", "Charged", "أساس الاحتساب", type="status", field="basis", choices=L.BASIS),
        Col("price", "Agreed price now", "السعر المتفق عليه حالياً", value=_current_price),
        Col("price_from", "Latest price effective from", "آخر سعر ساري من", type="date",
            annot=Subquery(ServiceRate.objects.filter(service=OuterRef("pk"))
                           .order_by("-effective_from").values("effective_from")[:1])),
        Col("account", "Account", "الحساب", field="account_ref"),
        opt_col("platform", "Platform", "المنصة", "platform"),
        opt_col("entity", "Legal entity", "الكيان القانوني", "legal_entity"),
        Col("active", "Active", "فعالة", type="bool", field="is_active", choices=YES_NO),
    ]
    filters = [Filter("provider", "Provider", "المزود", "choice", field="provider_id", choices=_provider_choices),
               Filter("basis", "Charged", "أساس الاحتساب", "multi", field="basis", choices=L.BASIS)]

    def base_queryset(self):
        return ProviderService.objects.select_related("provider", "platform", "legal_entity")


def _counted_in(f):
    return ("expense", "المصروفات") if f.expense_id else ("fees", "الرسوم")


@register
class ProviderFees(Dataset):
    key, en, ar, module, entity = "provider_fees", "Provider fees", "رسوم مزودي الخدمات", "M17", "provider_fee"
    register_section = "fees"
    date_field = "occurred_on"
    default_sort = "-occurred_on"
    test_field = "is_test"
    property_field = "property"
    party_field = "investor"
    search_fields = ("provider__name", "description", "invoice_no", "source_ref", "payment_reference",
                     "source_record_ref", "expense__number")
    columns = [
        Col("date", "Date", "التاريخ", type="date", field="occurred_on"),
        Col("provider", "Provider", "المزود", field="provider__name", field_ar="provider__name_ar", localize=_provider_name_in,
            link=("provider", "provider_id")),
        Col("service", "Service", "الخدمة", field="service__name", field_ar="service__name_ar"),
        Col("kind", "Type", "النوع", type="status", field="kind", choices=L.FEE_KIND),
        Col("basis", "Charged", "أساس الاحتساب", type="status", field="basis", choices=L.BASIS, default=False),
        Col("description", "Description", "الوصف", field="description"),
        Col("amount", "Amount", "المبلغ", type="money", field="amount", currency_field="currency", default=False),
        Col("tax", "Tax", "الضريبة", type="money", field="tax", currency_field="currency", default=False),
        Col("total", "Total", "الإجمالي", type="money", field="total", currency_field="currency", agg="sum",
            total_within="currency"),
        Col("currency", "Currency", "العملة", field="currency"),
        Col("total_usd", "Total (USD)", "الإجمالي (دولار)", type="money", field="total_usd", agg="sum"),
        Col("fx_rate", "Rate to USD", "سعر الصرف للدولار", type="number", field="fx_rate", default=False),
        Col("fx_date", "Rate date", "تاريخ السعر", type="date", field="fx_date", default=False),
        Col("gross", "Gross amount", "المبلغ الإجمالي للعملية", type="money", field="gross_amount",
            currency_field="currency", default=False),
        Col("net", "Net received", "الصافي المستلم", type="money", field="net_amount", currency_field="currency",
            default=False),
        Col("borne_by", "Borne by", "يتحملها", type="status", field="borne_by", choices=L.BORNE_BY, default=False),
        opt_col("platform", "Platform", "المنصة", "platform"),
        opt_col("entity", "Legal entity", "الكيان القانوني", "legal_entity", default=False),
        Col("invoice_no", "Invoice no.", "رقم الفاتورة", field="invoice_no", default=False),
        Col("invoice_date", "Invoice date", "تاريخ الفاتورة", type="date", field="invoice_date", default=False),
        Col("due_date", "Due", "الاستحقاق", type="date", field="due_date"),
        Col("paid_date", "Paid", "تاريخ السداد", type="date", field="paid_date"),
        Col("payment_status", "Payment", "حالة الدفع", type="status", field="payment_status", choices=L.FEE_PAYMENT),
        Col("payment_ref", "Payment reference", "مرجع الدفع", field="payment_reference", default=False),
        Col("transaction", "Operation", "العملية", type="ref", field="source_record_ref", default=False),
        Col("investor", "Investor", "المستثمر", field="investor__email", category="personal",
            link=("investor", "investor_id"), default=False),
        Col("property", "Property", "العقار", field="property__name", field_ar="property__name_ar",
            link=("property", "property_id"), default=False),
        Col("expense", "Booked as expense", "مسجل كمصروف", type="ref", field="expense__number", link=("expense", "expense_id")),
        Col("origin", "Source", "المصدر", type="status", field="origin", choices=L.ORIGIN, default=False),
        Col("source_ref", "Source reference", "مرجع المصدر", field="source_ref", default=False),
        Col("documents", "Documents", "المستندات", type="int", annot=doc_count("fee"), default=False),
    ]
    filters = [
        Filter("provider", "Provider", "المزود", "choice", field="provider_id", choices=_provider_choices),
        Filter("service", "Service", "الخدمة", "choice", field="service_id",
               choices=lambda: {str(s.pk): (f"{s.provider.name} — {s.name}", f"{s.provider.name} — {s.name_ar or s.name}")
                                for s in ProviderService.objects.select_related("provider")}),
        Filter("kind", "Type", "النوع", "multi", field="kind", choices=L.FEE_KIND),
        Filter("payment_status", "Payment", "حالة الدفع", "multi", field="payment_status", choices=L.FEE_PAYMENT),
        Filter("platform", "Platform", "المنصة", "choice", field="platform_id", choices=_opt_choices(Option.Kind.PLATFORM)),
        Filter("legal_entity", "Legal entity", "الكيان القانوني", "choice", field="legal_entity_id",
               choices=_opt_choices(Option.Kind.LEGAL_ENTITY)),
        Filter("origin", "Source", "المصدر", "multi", field="origin", choices=L.ORIGIN),
        Filter("booked", "Booked as an expense", "مسجل كمصروف", "bool",
               apply=lambda qs, v: qs.filter(expense__isnull=v not in (True, "true", "1"))),
        Filter("counted", "Counted as a provider cost", "يُحتسب تكلفة مزود", "bool",
               apply=lambda qs, v: qs.filter(expense__isnull=True).exclude(payment_status="cancelled")
               if v in (True, "true", "1") else qs),
        Filter("unpaid", "Not paid yet", "غير مسدد", "bool",
               apply=lambda qs, v: qs.filter(payment_status__in=["unpaid", "partly_paid"]) if v in (True, "true", "1") else qs),
        Filter("no_rate", "Without a USD rate", "بلا سعر صرف للدولار", "bool",
               apply=lambda qs, v: qs.filter(total_usd__isnull=True) if v in (True, "true", "1") else qs),
        Filter("paid_on", "Paid between", "سُدد بين", "daterange", field="paid_date"),
        Filter("due", "Due between", "يستحق بين", "daterange", field="due_date"),
        Filter("ids", "Records", "السجلات", "multi", field="pk"),
    ]

    def base_queryset(self):
        return ProviderFee.objects.select_related("provider", "service", "platform", "legal_entity", "investor",
                                                  "property", "expense")


# --------------------------------------------------------------------------- #
# 2 — technical assets
# --------------------------------------------------------------------------- #
def _platform_names(obj):
    from .base import LANG

    if LANG.get() == "ar":
        return "، ".join(o.name_ar or o.name_en for o in obj.platforms.all())
    return ", ".join(o.name_en for o in obj.platforms.all())


def _renewal_state(a):
    from apps.registers.services import renewal_state

    return renewal_state(a)


def _overdue(qs, v):
    if v not in (True, "true", "1"):
        return qs
    return qs.exclude(status__in=["cancelled", "suspended"]).filter(_a_next__lt=_today())


def _due_soon(qs, v):
    try:
        days = int(v) if str(v) not in ("True", "true", "1") else 30
    except (TypeError, ValueError):
        days = 30
    t = _today()
    return qs.exclude(status__in=["cancelled", "suspended"]).filter(_a_next__gte=t, _a_next__lte=t + dt.timedelta(days=days))


@register
class TechAssets(Dataset):
    key, en, ar, module, entity = "tech_assets", "Technical assets & services", "الأصول والخدمات التقنية", "M18", "tech_asset"
    register_section = "assets"
    date_field = "created_at"
    default_sort = "_a_next"
    search_fields = ("name", "name_ar", "subscription_no", "provider__name", "description", "management_url")
    columns = [
        Col("name", "Asset / service", "الأصل / الخدمة", field="name", field_ar="name_ar", link=("tech_asset", "pk")),
        opt_col("category", "Category", "التصنيف", "category"),
        Col("provider", "Provider", "المزود", field="provider__name", field_ar="provider__name_ar", localize=_provider_name_in,
            link=("provider", "provider_id")),
        Col("platforms", "Platforms served", "المنصات المستفيدة", value=_platform_names),
        Col("criticality", "Importance", "الأهمية للتشغيل", type="status", field="criticality", choices=L.CRITICALITY),
        Col("status", "Status", "الحالة", type="status", field="status", choices=L.ASSET_STATUS),
        Col("next", "Next date", "التاريخ القادم", type="date", annot=next_date()),
        Col("renewal_state", "Renewal", "التجديد", type="status", value=_renewal_state, choices=L.RENEWAL_STATE),
        opt_col("owner_entity", "Account holder (company)", "الشركة صاحبة الحساب", "owner_entity", default=False),
        Col("internal_owner", "Internal owner", "المسؤول الداخلي", field="internal_owner__email", category="personal",
            default=False),
        Col("follow_up", "Follow-up", "مسؤول المتابعة", field="follow_up__email", category="personal"),
        Col("subscription_no", "Subscription / contract no.", "رقم الاشتراك / العقد", field="subscription_no", default=False),
        Col("start", "Start", "البدء", type="date", field="start_date", default=False),
        Col("end", "End", "الانتهاء", type="date", field="end_date", default=False),
        Col("renewal", "Renewal date", "تاريخ التجديد", type="date", field="renewal_date", default=False),
        Col("cycle", "Billing", "دورية الدفع", type="status", field="billing_cycle", choices=L.CYCLE),
        Col("cost", "Cost per cycle", "التكلفة لكل دورة", type="money", field="cost", currency_field="currency",
            agg="sum", total_within="currency"),
        Col("currency", "Currency", "العملة", field="currency", default=False),
        Col("cost_usd", "Cost per cycle (USD)", "التكلفة لكل دورة (دولار)", type="money", field="total_usd", default=False),
        Col("monthly_usd", "Monthly commitment (USD)", "الالتزام الشهري (دولار)", type="money", annot=monthly_usd(), agg="sum"),
        Col("auto_renew", "Auto-renew", "تجديد تلقائي", type="bool", field="auto_renew", choices=YES_NO, default=False),
        Col("cancel", "Cancel before renewal", "إلغاء قبل التجديد", type="bool", field="cancel_before_renewal",
            choices=YES_NO, default=False),
        Col("backup_location", "Backup location", "مكان النسخ الاحتياطي", field="backup_location", default=False),
        Col("backup_frequency", "Backup frequency", "وتيرة النسخ", field="backup_frequency", default=False),
        Col("restore_test", "Last restore test", "آخر اختبار استعادة", type="date", field="last_restore_test", default=False),
        Col("restore_result", "Restore result", "نتيجة الاستعادة", type="status", field="last_restore_result",
            choices=L.RESTORE, default=False),
        Col("documents", "Documents", "المستندات", type="int", annot=doc_count("asset"), default=False),
    ]
    filters = [
        Filter("status", "Status", "الحالة", "multi", field="status", choices=L.ASSET_STATUS),
        Filter("category", "Category", "التصنيف", "choice", field="category_id", choices=_opt_choices(Option.Kind.ASSET_CATEGORY)),
        Filter("provider", "Provider", "المزود", "choice", field="provider_id", choices=_provider_choices),
        Filter("platform", "Platform", "المنصة", "choice", field="platforms", choices=_opt_choices(Option.Kind.PLATFORM)),
        Filter("criticality", "Importance", "الأهمية", "multi", field="criticality", choices=L.CRITICALITY),
        Filter("overdue", "Overdue", "متأخرة", "bool", apply=_overdue),
        Filter("due_soon", "Due within 30 days", "تستحق خلال 30 يوماً", "bool", apply=_due_soon),
        Filter("next", "Next date between", "التاريخ القادم بين", "daterange", field="_a_next"),
        Filter("no_restore_test", "Backups never restore-tested", "نسخ احتياطية لم تُختبر استعادتها", "bool",
               apply=lambda qs, v: qs.exclude(backup_location="").filter(last_restore_test__isnull=True)
               if v in (True, "true", "1") else qs),
    ]

    def base_queryset(self):
        return (TechAsset.objects.select_related("category", "provider", "owner_entity", "internal_owner", "follow_up")
                .prefetch_related("platforms").distinct())


@register
class AssetEvents(Dataset):
    key, en, ar, module, entity = "asset_events", "Asset changes, renewals & restore tests", "تغييرات الأصول والتجديدات واختبارات الاستعادة", "M18", ""
    register_section = "assets"
    date_field = "happened_on"
    default_sort = "-happened_on"
    search_fields = ("asset__name", "note")
    columns = [
        Col("date", "Date", "التاريخ", type="date", field="happened_on"),
        Col("asset", "Asset", "الأصل", field="asset__name", field_ar="asset__name_ar", link=("tech_asset", "asset_id")),
        Col("kind", "What happened", "ما حدث", type="status", field="kind", choices=L.EVENT),
        Col("note", "Note", "ملاحظة", field="note"),
        Col("new_renewal", "New renewal date", "تاريخ التجديد الجديد", type="date", field="new_renewal_date"),
        Col("new_end", "New end date", "تاريخ الانتهاء الجديد", type="date", field="new_end_date", default=False),
        Col("amount", "Amount", "المبلغ", type="money", field="amount", currency_field="currency", default=False),
        Col("restore", "Restore result", "نتيجة الاستعادة", type="status", field="restore_result", choices=L.RESTORE),
        Col("expense", "Expense", "المصروف", type="ref", field="expense__number", link=("expense", "expense_id"), default=False),
        Col("responsible", "Responsible", "المسؤول", field="responsible__email", category="personal"),
    ]
    filters = [Filter("kind", "What happened", "ما حدث", "multi", field="kind", choices=L.EVENT),
               Filter("asset", "Asset", "الأصل", "choice", field="asset_id",
                      choices=lambda: {str(a.pk): (a.name, a.name_ar or a.name) for a in TechAsset.objects.all()})]

    def base_queryset(self):
        return AssetEvent.objects.select_related("asset", "expense", "responsible")


# --------------------------------------------------------------------------- #
# 3 — expenses
# --------------------------------------------------------------------------- #
def _remaining():
    return ExpressionWrapper(F("total") - F("paid_amount"), output_field=D2)


def _flag(cond):
    return lambda qs, v: qs.filter(cond) if v in (True, "true", "1") else qs


def _overdue_expense():
    return Q(status__in=["approved", "partly_paid"], due_date__lt=_today())


@register
class Expenses(Dataset):
    key, en, ar, module, entity = "expenses", "Expenses", "المصروفات", "M19", "expense"
    register_section = "expenses"
    date_field = "expense_date"
    default_sort = "-expense_date"
    test_field = "is_test"
    property_field = "property"
    search_fields = ("number", "description", "payee", "provider__name", "notes", "payments__reference")
    columns = [
        Col("date", "Date", "التاريخ", type="date", field="expense_date"),
        Col("description", "Description", "الوصف", field="description"),
        opt_col("category", "Category", "التصنيف", "category"),
        Col("payee", "Paid to", "الجهة المستفيدة", annot=Coalesce(NullIf(F("provider__name"), Value("")), F("payee"),
                                                                    output_field=CharField())),
        Col("requested_by", "Requested by", "مقدم الطلب", field="requested_by__email", category="personal", default=False),
        opt_col("platform", "Platform", "المنصة", "platform"),
        opt_col("entity", "Legal entity", "الكيان القانوني", "legal_entity"),
        opt_col("department", "Department", "القسم", "department", default=False),
        Col("property", "Property", "العقار", field="property__name", field_ar="property__name_ar",
            link=("property", "property_id"), default=False),
        Col("project", "Project", "المشروع", field="project__name", field_ar="project__name_ar", default=False),
        Col("amount", "Amount", "المبلغ", type="money", field="amount", currency_field="currency", default=False),
        Col("tax", "Tax", "الضريبة", type="money", field="tax", currency_field="currency", default=False),
        Col("total", "Total", "الإجمالي", type="money", field="total", currency_field="currency", agg="sum",
            total_within="currency"),
        Col("currency", "Currency", "العملة", field="currency", default=False),
        Col("paid", "Paid", "المدفوع", type="money", field="paid_amount", currency_field="currency", agg="sum",
            total_within="currency"),
        Col("remaining", "Remaining", "المتبقي", type="money", annot=_remaining(), currency_field="currency", agg="sum",
            total_within="currency"),
        Col("total_usd", "Total (USD)", "الإجمالي (دولار)", type="money", field="total_usd", agg="sum"),
        Col("paid_usd", "Paid (USD)", "المدفوع (دولار)", type="money", agg="sum", default=False,
            annot=ExpressionWrapper(F("paid_amount") * F("fx_rate"), output_field=D2)),
        Col("remaining_usd", "Remaining (USD)", "المتبقي (دولار)", type="money", agg="sum", default=False,
            annot=ExpressionWrapper((F("total") - F("paid_amount")) * F("fx_rate"), output_field=D2)),
        Col("fx_rate", "Rate to USD", "سعر الصرف للدولار", type="number", field="fx_rate", default=False),
        Col("fx_date", "Rate date", "تاريخ السعر", type="date", field="fx_date", default=False),
        Col("due_date", "Due", "الاستحقاق", type="date", field="due_date"),
        Col("paid_date", "Fully paid on", "تاريخ السداد الكامل", type="date", field="paid_date", default=False),
        Col("method", "Payment method", "وسيلة الدفع", type="status", field="payment_method", choices=L.METHOD, default=False),
        Col("status", "Status", "الحالة", type="status", field="status", choices=L.EXPENSE_STATUS),
        Col("source", "Origin", "المنشأ", type="status", field="source", choices=L.EXPENSE_SOURCE, default=False),
        Col("shared", "Shared", "مشترك", type="bool", choices=YES_NO, default=False,
            annot=Case(When(Q(n_alloc__gt=1), then=Value(True)), default=Value(False))),
        Col("documents", "Documents", "المستندات", type="int", annot=doc_count("expense")),
        Col("approved_by", "Approved by", "اعتمده", field="approved_by__email", category="personal", default=False),
        Col("approved_at", "Approved on", "تاريخ الاعتماد", type="datetime", field="approved_at", default=False),
        Col("reason", "Rejection / cancellation reason", "سبب الرفض / الإلغاء", field="decision_reason", default=False),
    ]
    filters = [
        Filter("status", "Status", "الحالة", "multi", field="status", choices=L.EXPENSE_STATUS),
        Filter("category", "Category", "التصنيف", "choice", field="category_id", choices=_opt_choices(Option.Kind.EXPENSE_CATEGORY)),
        Filter("platform", "Platform", "المنصة", "choice", field="platform_id", choices=_opt_choices(Option.Kind.PLATFORM)),
        Filter("legal_entity", "Legal entity", "الكيان القانوني", "choice", field="legal_entity_id",
               choices=_opt_choices(Option.Kind.LEGAL_ENTITY)),
        Filter("department", "Department", "القسم", "choice", field="department_id", choices=_opt_choices(Option.Kind.DEPARTMENT)),
        Filter("provider", "Provider", "المزود", "choice", field="provider_id", choices=_provider_choices),
        Filter("source", "Origin", "المنشأ", "multi", field="source", choices=L.EXPENSE_SOURCE),
        Filter("counted", "Approved (counted)", "معتمدة (محتسبة)", "bool", apply=_flag(Q(status__in=COUNTED))),
        Filter("outstanding", "Approved, not fully paid", "معتمدة ولم تُسدد بالكامل", "bool",
               apply=_flag(Q(status__in=["approved", "partly_paid"]))),
        Filter("overdue", "Payment overdue", "متأخرة السداد", "bool", apply=lambda qs, v: qs.filter(_overdue_expense())
               if v in (True, "true", "1") else qs),
        Filter("awaiting", "Awaiting approval", "بانتظار الاعتماد", "bool", apply=_flag(Q(status="in_review"))),
        Filter("due", "Due between", "يستحق بين", "daterange", field="due_date"),
        Filter("paid_on", "Fully paid between", "سُدد بالكامل بين", "daterange", field="paid_date"),
        Filter("no_rate", "Without a USD rate", "بلا سعر صرف للدولار", "bool", apply=_flag(Q(total_usd__isnull=True))),
        Filter("recurring", "From a recurring schedule", "من جدول متكرر", "bool",
               apply=lambda qs, v: qs.filter(recurring__isnull=v not in (True, "true", "1"))),
        Filter("ids", "Records", "السجلات", "multi", field="pk"),
    ]

    def base_queryset(self):
        return (Expense.objects.select_related("category", "provider", "platform", "legal_entity", "department",
                                               "property", "project", "requested_by", "approved_by")
                .annotate(n_alloc=Count("allocations", distinct=True)))


@register
class ExpenseShares(Dataset):
    key, en, ar, module, entity = "expense_shares", "Expenses by platform & legal entity", "المصروفات حسب المنصة والكيان القانوني", "M19", ""
    register_section = "expenses"
    date_field = "expense__expense_date"
    default_sort = "-expense__expense_date"
    test_field = "expense__is_test"
    search_fields = ("expense__number", "expense__description")
    columns = [
        Col("expense", "Expense", "المصروف", type="ref", field="expense__number", link=("expense", "expense_id")),
        Col("date", "Date", "التاريخ", type="date", field="expense__expense_date"),
        Col("description", "Description", "الوصف", field="expense__description"),
        opt_col("category", "Category", "التصنيف", "expense__category"),
        Col("status", "Status", "الحالة", type="status", field="expense__status", choices=L.EXPENSE_STATUS),
        opt_col("platform", "Platform", "المنصة", "platform"),
        opt_col("entity", "Legal entity", "الكيان القانوني", "legal_entity"),
        Col("percent", "Share", "الحصة", type="percent", field="percent"),
        Col("amount", "Amount", "المبلغ", type="money", field="amount", currency_field="currency", agg="sum",
            total_within="currency"),
        Col("currency", "Currency", "العملة", field="expense__currency"),
        Col("amount_usd", "Amount (USD)", "المبلغ (دولار)", type="money", agg="sum",
            annot=ExpressionWrapper(F("amount") * F("expense__fx_rate"), output_field=D2)),
        Col("paid_usd", "Paid share (USD)", "الحصة المدفوعة (دولار)", type="money", agg="sum", default=False,
            annot=ExpressionWrapper(F("expense__paid_amount") * F("percent") / Value(100) * F("expense__fx_rate"),
                                    output_field=D2)),
    ]
    filters = [
        Filter("status", "Status", "الحالة", "multi", field="expense__status", choices=L.EXPENSE_STATUS),
        Filter("counted", "Approved (counted)", "معتمدة (محتسبة)", "bool", apply=_flag(Q(expense__status__in=COUNTED))),
        Filter("platform", "Platform", "المنصة", "choice", field="platform_id", choices=_opt_choices(Option.Kind.PLATFORM)),
        Filter("legal_entity", "Legal entity", "الكيان القانوني", "choice", field="legal_entity_id",
               choices=_opt_choices(Option.Kind.LEGAL_ENTITY)),
        Filter("category", "Category", "التصنيف", "choice", field="expense__category_id",
               choices=_opt_choices(Option.Kind.EXPENSE_CATEGORY)),
    ]

    def base_queryset(self):
        return ExpenseAllocation.objects.select_related("expense", "expense__category", "platform", "legal_entity")


@register
class ExpensePayments(Dataset):
    key, en, ar, module, entity = "expense_payments", "Expense payments", "مدفوعات المصروفات", "M19", ""
    register_section = "expenses"
    date_field = "paid_on"
    default_sort = "-paid_on"
    test_field = "expense__is_test"
    search_fields = ("expense__number", "reference", "expense__description")
    columns = [
        Col("date", "Paid on", "تاريخ الدفع", type="date", field="paid_on"),
        Col("expense", "Expense", "المصروف", type="ref", field="expense__number", link=("expense", "expense_id")),
        Col("description", "Description", "الوصف", field="expense__description"),
        Col("amount", "Amount", "المبلغ", type="money", field="amount", currency_field="currency", agg="sum",
            total_within="currency"),
        Col("currency", "Currency", "العملة", field="expense__currency"),
        Col("amount_usd", "Amount (USD)", "المبلغ (دولار)", type="money", agg="sum",
            annot=ExpressionWrapper(F("amount") * F("expense__fx_rate"), output_field=D2)),
        Col("method", "Method", "الوسيلة", type="status", field="method", choices=L.METHOD),
        Col("account", "Paid from", "الحساب المستخدم", annot=Coalesce(NullIf(F("account__label"), Value("")),
                                                                        F("account_text"), output_field=CharField())),
        Col("reference", "Transfer reference", "مرجع التحويل", field="reference", category="bank"),
        Col("by", "Recorded by", "سجله", field="recorded_by__email", category="personal", default=False),
    ]
    filters = [Filter("method", "Method", "الوسيلة", "multi", field="method", choices=L.METHOD)]

    def base_queryset(self):
        return ExpensePayment.objects.select_related("expense", "account", "recorded_by")


@register
class RecurringExpenses(Dataset):
    key, en, ar, module, entity = "recurring_expenses", "Recurring expenses", "المصروفات المتكررة", "M19", ""
    register_section = "expenses"
    default_sort = "next_date"
    search_fields = ("description", "payee", "provider__name")
    columns = [
        Col("description", "Description", "الوصف", field="description"),
        opt_col("category", "Category", "التصنيف", "category"),
        Col("payee", "Paid to", "الجهة المستفيدة", annot=Coalesce(NullIf(F("provider__name"), Value("")), F("payee"),
                                                                    output_field=CharField())),
        Col("amount", "Amount", "المبلغ", type="money", field="amount", currency_field="currency"),
        Col("currency", "Currency", "العملة", field="currency"),
        Col("frequency", "Every", "التكرار", type="status", field="frequency", choices=L.FREQUENCY),
        Col("next_date", "Next", "التالي", type="date", field="next_date"),
        Col("end_date", "Until", "حتى", type="date", field="end_date"),
        Col("generated", "Expenses created", "المصروفات المنشأة", type="int", annot=sub_count(Expense, "recurring")),
        Col("active", "Active", "فعال", type="bool", field="is_active", choices=YES_NO),
    ]
    filters = [Filter("active", "Active", "فعال", "bool", field="is_active")]

    def base_queryset(self):
        return RecurringExpense.objects.select_related("category", "provider")


# --------------------------------------------------------------------------- #
# 4 — rights
# --------------------------------------------------------------------------- #
def _completeness(r):
    from apps.registers.services import completeness

    return completeness(r)["state"]


def _missing(r):
    from apps.control.datasets.base import LANG
    from apps.registers.services import completeness

    c = completeness(r)
    names = [L.name(L.DOC_TYPE, t, LANG.get()) for t in c["missing"] + c["expired"] + c["pending"]]
    return ("، " if LANG.get() == "ar" else ", ").join(names)


def _incomplete(qs, v):
    from apps.registers.services import completeness

    if v not in (True, "true", "1"):
        return qs
    ids = [r.pk for r in RightRecord.objects.all() if completeness(r)["state"] == "incomplete"]
    return qs.filter(pk__in=ids)


@register
class Rights(Dataset):
    key, en, ar, module, entity = "rights", "Ownership & rights register", "سجل الملكية والحقوق", "M20", "right_record"
    register_section = "rights"
    date_field = "document_date"
    default_sort = "title"
    search_fields = ("title", "title_ar", "legal_holder", "document_no", "repository_url", "release_covered",
                     "counterparty", "provider__name", "asset__name", "handover_ref")
    columns = [
        Col("title", "Record", "السجل", field="title", field_ar="title_ar", link=("right_record", "pk")),
        Col("subject", "Covers", "يغطي", type="status", field="subject", choices=L.SUBJECT),
        Col("right_type", "Right", "نوع الحق", type="status", field="right_type", choices=L.RIGHT_TYPE),
        Col("asset", "Linked asset", "الأصل المرتبط", field="asset__name", field_ar="asset__name_ar",
            link=("tech_asset", "asset_id")),
        Col("platforms", "Platforms", "المنصات", value=_platform_names, default=False),
        Col("legal_holder", "Legal holder", "صاحب الحق القانوني", field="legal_holder"),
        Col("contracting_party", "Contracting party", "الجهة المتعاقدة", field="contracting_party", default=False),
        Col("manager", "Authorised manager", "المفوض بالإدارة", field="authorized_manager", default=False),
        Col("counterparty", "Counterparty", "الطرف المتعاقد معه",
            annot=Coalesce(NullIf(F("provider__name"), Value("")), F("counterparty"), output_field=CharField())),
        Col("document_no", "Document no.", "رقم المستند", field="document_no", default=False),
        Col("document_date", "Document date", "تاريخ المستند", type="date", field="document_date", default=False),
        Col("version", "Version", "الإصدار", field="version_label", default=False),
        Col("status", "Status", "الحالة", type="status", field="status", choices=L.RIGHT_STATUS),
        Col("expires_on", "Expires", "ينتهي", type="date", field="expires_on"),
        Col("renewal_on", "Renewal", "التجديد", type="date", field="renewal_on", default=False),
        Col("repository", "Repository", "المستودع", field="repository_url", default=False),
        Col("release", "Version handed over", "الإصدار المسلَّم", field="release_covered", default=False),
        Col("custodian", "Custodian", "مسؤول الحفظ", field="custodian", default=False),
        Col("handover_ref", "Handover record", "مرجع محضر التسليم", field="handover_ref", default=False),
        Col("can_modify", "May modify", "حق التعديل", type="status", field="can_modify", choices=L.ANSWER, default=False),
        Col("can_operate", "May operate", "حق التشغيل", type="status", field="can_operate", choices=L.ANSWER, default=False),
        Col("can_transfer", "May transfer", "حق النقل", type="status", field="can_transfer", choices=L.ANSWER, default=False),
        Col("completeness", "File", "اكتمال الملف", type="status", value=_completeness, choices=L.COMPLETENESS),
        Col("missing", "Missing / expired / pending", "الناقص / المنتهي / بانتظار المراجعة", value=_missing),
        Col("completion_owner", "Responsible for completing", "مسؤول الاستكمال", field="completion_owner__email",
            category="personal", default=False),
        Col("reviewer", "Reviewer", "المراجع", field="reviewer__email", category="personal", default=False),
        Col("reviewed_at", "Reviewed", "تاريخ المراجعة", type="datetime", field="reviewed_at", default=False),
        Col("documents", "Documents", "المستندات", type="int", annot=doc_count("right")),
    ]
    filters = [
        Filter("subject", "Covers", "يغطي", "multi", field="subject", choices=L.SUBJECT),
        Filter("right_type", "Right", "نوع الحق", "multi", field="right_type", choices=L.RIGHT_TYPE),
        Filter("status", "Status", "الحالة", "multi", field="status", choices=L.RIGHT_STATUS),
        Filter("platform", "Platform", "المنصة", "choice", field="platforms", choices=_opt_choices(Option.Kind.PLATFORM)),
        Filter("incomplete", "Incomplete file", "ملف غير مكتمل", "bool", apply=_incomplete),
        Filter("expiring", "Expiring within 30 days", "ينتهي خلال 30 يوماً", "bool",
               apply=lambda qs, v: qs.filter(expires_on__gte=_today(), expires_on__lte=_today() + dt.timedelta(days=30))
               if v in (True, "true", "1") else qs),
        Filter("ids", "Records", "السجلات", "multi", field="pk"),
    ]

    def base_queryset(self):
        return (RightRecord.objects.select_related("asset", "provider", "completion_owner", "reviewer")
                .prefetch_related("platforms").distinct())


# --------------------------------------------------------------------------- #
# Shared — documents and alerts (rows of the sections the role may open)
# --------------------------------------------------------------------------- #
def _types_for(grant):
    from apps.registers.services import SECTION_OF

    return [t for t, s in SECTION_OF.items() if grant.reg(s, "view")]


def _record_label(obj):
    from apps.registers.services import MODEL_OF

    m = MODEL_OF.get(obj.record_type)
    r = m.objects.filter(pk=obj.record_id).first() if m else None
    if r is None:
        return getattr(obj, "record_label", "") or ""
    return getattr(r, "number", None) or getattr(r, "name", None) or getattr(r, "title", None) or str(r)


@register
class RegisterDocuments(Dataset):
    key, en, ar, module, entity = "register_documents", "Register documents", "مستندات السجلات", "M20", ""
    row_scope = staticmethod(lambda grant: Q(record_type__in=_types_for(grant)))
    open_field = "record_id"       # a row opens the record the document is kept with
    date_field = "uploaded_at"
    default_sort = "-uploaded_at"
    search_fields = ("title", "number", "file_name")
    columns = [
        Col("record_type", "Kept with", "مرفق بـ", type="status", field="record_type", choices=L.RECORD_TYPE),
        Col("record", "Record", "السجل", value=_record_label),
        Col("doc_type", "Document type", "نوع المستند", type="status", field="doc_type", choices=L.DOC_TYPE),
        Col("title", "Title", "العنوان", field="title"),
        Col("number", "Number", "الرقم", field="number", default=False),
        Col("doc_date", "Document date", "تاريخ المستند", type="date", field="doc_date"),
        Col("version", "Version", "الإصدار", type="int", field="version"),
        Col("current", "Current version", "الإصدار الحالي", type="bool", field="is_current", choices=YES_NO, default=False),
        Col("status", "Status", "الحالة", type="status", field="status", choices=L.DOC_STATUS),
        Col("expires_on", "Expires", "ينتهي", type="date", field="expires_on"),
        Col("file_name", "File", "الملف", field="file_name", default=False),
        Col("size", "Size (bytes)", "الحجم (بايت)", type="int", field="size", default=False),
        Col("scan", "Upload check", "فحص الرفع", type="status", field="scan_status", choices=L.SCAN, default=False),
        Col("uploaded_by", "Uploaded by", "رفعه", field="uploaded_by__email", category="personal"),
        Col("uploaded_at", "Uploaded", "وقت الرفع", type="datetime", field="uploaded_at"),
        Col("approved_by", "Approved by", "اعتمده", field="approved_by__email", category="personal", default=False),
        Col("approved_at", "Approved on", "تاريخ الاعتماد", type="datetime", field="approved_at", default=False),
    ]
    filters = [
        Filter("record_type", "Kept with", "مرفق بـ", "multi", field="record_type", choices=L.RECORD_TYPE),
        Filter("doc_type", "Document type", "نوع المستند", "multi", field="doc_type", choices=L.DOC_TYPE),
        Filter("status", "Status", "الحالة", "multi", field="status", choices=L.DOC_STATUS),
        Filter("current", "Current versions only", "الإصدارات الحالية فقط", "bool", field="is_current"),
        Filter("expiring", "Expiring within 30 days", "ينتهي خلال 30 يوماً", "bool",
               apply=lambda qs, v: qs.filter(is_current=True, expires_on__gte=_today(),
                                             expires_on__lte=_today() + dt.timedelta(days=30))
               if v in (True, "true", "1") else qs),
        Filter("record", "Record", "السجل", "text", field="record_id", lookup="exact",
               apply=lambda qs, v: qs.filter(record_id=str(v))),
    ]

    def base_queryset(self):
        return RegisterDocument.objects.select_related("uploaded_by", "approved_by")


@register
class RegisterAlerts(Dataset):
    key, en, ar, module, entity = "register_alerts", "Renewal, expiry & completion alerts", "تنبيهات التجديد والانتهاء والاستكمال", "M18", ""
    row_scope = staticmethod(lambda grant: Q(record_type__in=_types_for(grant)))
    open_field = "record_id"       # a row opens the record the alert is about
    date_field = "due_on"
    default_sort = "due_on"
    search_fields = ("record_label",)
    columns = [
        Col("due_on", "Due", "الموعد", type="date", field="due_on"),
        Col("kind", "Alert", "التنبيه", type="status", field="kind", choices=L.ALERT_KIND),
        Col("record_type", "Record", "نوع السجل", type="status", field="record_type", choices=L.RECORD_TYPE),
        Col("record", "Name", "الاسم", field="record_label"),
        Col("days_before", "Reminder", "التذكير", type="int", field="days_before"),
        Col("assignee", "Follow-up", "مسؤول المتابعة", field="assignee__email", category="personal"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=L.ALERT_STATUS),
        Col("emailed", "E-mailed", "أُرسل بالبريد", type="datetime", field="emailed_at", default=False),
        Col("raised", "Raised", "وقت التنبيه", type="datetime", field="created_at", default=False),
        Col("resolved", "Closed", "وقت الإغلاق", type="datetime", field="resolved_at", default=False),
        Col("note", "Note", "ملاحظة", field="note", default=False),
    ]
    filters = [
        Filter("status", "Status", "الحالة", "multi", field="status", choices=L.ALERT_STATUS),
        Filter("kind", "Alert", "التنبيه", "multi", field="kind", choices=L.ALERT_KIND),
        Filter("record_type", "Record", "نوع السجل", "multi", field="record_type", choices=L.RECORD_TYPE),
        Filter("overdue", "Overdue", "متأخرة", "bool",
               apply=lambda qs, v: qs.filter(days_before=-1) if v in (True, "true", "1") else qs),
    ]

    def base_queryset(self):
        return RegisterAlert.objects.select_related("assignee")
