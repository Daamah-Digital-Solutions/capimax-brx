"""Properties, projects, prices, rent periods, smart contracts, listing requests (M04, M05, M11)."""
from __future__ import annotations

from decimal import Decimal

from django.db.models import (BooleanField, Case, CharField, DateField, DecimalField, ExpressionWrapper, F, Func, IntegerField, JSONField,
                              OuterRef, Q, Subquery,
                              Value, When)
from django.db.models.functions import Cast, Coalesce, Concat, Now, NullIf

from apps.control.models import Project, PropertyOwnerLink, RentPeriod
from apps.distributions.models import DistributionPayout
from apps.investments.models import Investment
from apps.owner.models import PropertySubmission
from apps.properties.models import (ConstructionMilestone, InsuranceInfo, Property, PropertyDocument, PropertyPhase, PropertyPrice, TokenMetadata,
                                     ValuationReport)
from apps.wallets.models import OwnershipToken

from .base import Col, Dataset, Filter, property_name_in, register
from .helpers import ZERO, choices_of, ref_col, sub_count, sub_sum
from .parties import PERSON, PRIMARY, SOLD, offering_purchase

# A property document's type, in both languages (the words are generic, so they are named here, not in AR)
_DOC_AR = {"valuation": "تقييم", "legal": "قانوني", "insurance": "تأمين", "financial": "مالي",
           "construction": "الإنشاء", "studies": "دراسات", "brochure": "كتيّب تعريفي",
           "tokenization": "اتفاقية الترميز", "lease": "عقد الإيجار", "audit": "تدقيق العقد الذكي",
           "diligence": "العناية الواجبة", "payment_plan": "خطة الدفع", "handover_terms": "شروط ما بعد التسليم"}
DOC_TYPES = {k: (en, _DOC_AR.get(k, ar)) for k, (en, ar) in choices_of(PropertyDocument, "doc_type").items()}


# A8: the register's sales figures count REAL investors only, like every KPI (test accounts are
# excluded by default); units taken by test accounts are shown in their own column, so
# sold + held by test accounts + remaining = units offered.
REAL = Q(user__is_test=False)


def _owner_names():
    from django.contrib.postgres.aggregates import StringAgg

    name = Coalesce(NullIf(F("owner__company_name"), Value("")), F("owner__contact_name"))
    return Subquery(PropertyOwnerLink.objects.filter(property=OuterRef("pk")).order_by().values("property")
                    .annotate(_n=StringAgg(name, delimiter=", ", ordering="owner__company_name")).values("_n")[:1],
                    output_field=CharField())


def _units_sold():
    return sub_sum(Investment, "property", "token_amount", q=SOLD & REAL, out=IntegerField())


def _units_test():
    return sub_sum(Investment, "property", "token_amount", q=SOLD & ~REAL, out=IntegerField())


def _phase_name(text, lang):
    """A phase with no Arabic name of its own reads "المرحلة 3" for "Phase 3"."""
    import re

    m = re.fullmatch(r"\s*phase\s+(\d+)\s*", text or "", re.I)
    return f"المرحلة {m.group(1)}" if (m and lang == "ar") else text


@register
class Properties(Dataset):
    key, en, ar, module, entity = "properties", "Properties", "العقارات", "M04", "property"
    description_en = "Property register with offering, sales and ownership figures."
    description_ar = "سجل العقارات مع أرقام الطرح والمبيعات والملكية."
    date_field = "created_at"
    test_field = "is_test"
    default_sort = "display_order"
    search_fields = ("name", "name_ar", "slug", "city", "location")
    columns = [
        ref_col("property"),
        # grouped figures (a chart by property) bucket on the English name: `localize` labels them in Arabic
        Col("name", "Property", "العقار", field="name", field_ar="name_ar", link=("property", "pk"),
            localize=property_name_in),
        Col("name_ar", "Arabic name", "الاسم بالعربية", field="name_ar", default=False),
        Col("slug", "Code", "الكود", field="slug", default=False),
        Col("country", "Country", "الدولة", type="country", field="country"),
        Col("city", "City", "المدينة", field="city"),
        Col("location", "Location", "الموقع", field="location", field_ar="location_ar"),
        Col("project", "Project", "المشروع", field="project__name", field_ar="project__name_ar",
            link=("project", "project_id")),
        # a developer without a company name reads by its contact name, as the developers register
        Col("developer", "Developer", "المطور", annot=Coalesce(NullIf(F("developer_account__company_name"), Value("")), F("developer_account__contact_name"), output_field=CharField()),
            link=("developer", "developer_account_id")),
        # C1: who owns it — the owner accounts linked to the property (company, else contact name)
        Col("owner_names", "Owners", "الملاك", category="personal", annot=_owner_names(),
            description_en="The owner accounts linked to the property (company name, else the contact's name).",
            description_ar="حسابات الملاك المرتبطة بالعقار (اسم الشركة، وإلا اسم جهة الاتصال)."),
        Col("owners", "Owner accounts", "حسابات الملاك", type="int", annot=sub_count(PropertyOwnerLink, "property"),
            default=False),
        Col("legal_entity", "Legal entity", "الكيان القانوني", field="legal_entity", default=False),
        Col("model", "Offering model", "نموذج الطرح", type="status", field="model", choices=choices_of(Property, "model")),
        Col("construction", "Construction status", "حالة الإنشاء", type="status", field="construction_status",
            choices=choices_of(Property, "construction_status")),
        Col("offering", "Offering status", "حالة الطرح", type="status", field="offering_status",
            choices=choices_of(Property, "offering_status")),
        Col("value", "Approved value", "القيمة المعتمدة", type="money", field="total_value", agg="sum",
            currency_field="currency", total_within="currency"),
        Col("currency", "Value currency", "عملة القيمة", field="approved_value_currency"),
        Col("price", "Unit price (USD)", "سعر الوحدة (دولار)", type="money", field="token_price"),
        Col("supply", "Units offered", "الوحدات المطروحة", type="int", field="token_supply", agg="sum"),
        Col("offering_value", "Offering value (USD)", "قيمة الطرح (دولار)", type="money", agg="sum",
            annot=ExpressionWrapper(F("token_price") * F("token_supply"),
                                    output_field=DecimalField(max_digits=24, decimal_places=2)),
            description_en="Units offered × unit price.", description_ar="الوحدات المطروحة × سعر الوحدة."),
        Col("sold", "Units sold", "الوحدات المباعة", type="int", agg="sum", annot=_units_sold()),
        # C11: the latest valuation on record and whether the property is insured.
        Col("last_valuation", "Latest valuation", "آخر تقييم", type="money", default=False,
            annot=Subquery(ValuationReport.objects.filter(property=OuterRef("pk")).order_by("-date")
                           .values("valuation")[:1], output_field=DecimalField(max_digits=16, decimal_places=2))),
        Col("last_valuation_date", "Latest valuation date", "تاريخ آخر تقييم", type="date", default=False,
            annot=Subquery(ValuationReport.objects.filter(property=OuterRef("pk")).order_by("-date")
                           .values("date")[:1])),
        Col("insured", "Insurance active", "التأمين ساري", type="bool", field="insurance_active", default=False),
        Col("test_units", "Units held by test accounts", "وحدات لدى حسابات الاختبار", type="int", agg="sum",
            annot=_units_test(),
            description_en="Units bought by the platform's test and demo accounts — not counted as sold, so "
                           "units offered = sold + held by test accounts + remaining.",
            description_ar="وحدات اشترتها حسابات الاختبار والعرض بالمنصة — لا تُحسب مبيعات، لذا "
                           "الوحدات المطروحة = المباعة + لدى حسابات الاختبار + المتبقية."),
        Col("remaining", "Units remaining", "الوحدات المتبقية", type="int", agg="sum",
            annot=F("token_supply") - _units_sold() - _units_test(),
            description_en="Units offered − units sold − units held by test accounts.",
            description_ar="الوحدات المطروحة − الوحدات المباعة − وحدات حسابات الاختبار."),
        Col("sales", "Primary sales (USD)", "المبيعات الأولية (دولار)", type="money", agg="sum",
            annot=sub_sum(Investment, "property", "amount_invested", q=SOLD & REAL)),
        Col("buyers", "Unique buyers", "المشترون (بدون تكرار)", type="int",
            annot=sub_count(Investment, "property", "user", q=offering_purchase() & PERSON),
            drill=lambda p: ("investors", {"pin": {"bought_property_id": str(p.pk)}})),
        Col("holders", "Current holders", "الحائزون حالياً", type="int",
            annot=sub_count(OwnershipToken, "property_id", "wallet__user", on="slug", status="active",
                            token_amount__gt=0, wallet__user__is_test=False),
            # the holdings themselves (one per holder), so an LP's inventory is listed as well
            drill=lambda p: ("holdings", {"pin": {"held_units_of": p.slug}})),
        Col("expected_yield", "Expected yield %", "العائد المتوقع %", type="percent", field="expected_yield", default=False),
        Col("contract", "Smart contract", "العقد الذكي", type="address", field="token_metadata__deployed_contract_address",
            default=False),
        Col("published", "Published", "منشور", type="bool", field="is_published"),
        Col("created", "Created", "تاريخ الإنشاء", type="datetime", field="created_at", default=False),
    ]
    filters = [
        Filter("no_contract", "Without a smart contract", "بلا عقد ذكي", "bool",
               apply=lambda qs, v: qs.filter(Q(token_metadata__isnull=True) | Q(token_metadata__deployed_contract_address=""))
               if v in (True, "true", "1") else qs),
        Filter("country", "Country", "الدولة", "multi", field="country"),
        Filter("model", "Offering model", "نموذج الطرح", "multi", field="model", choices=choices_of(Property, "model")),
        Filter("offering", "Offering status", "حالة الطرح", "multi", field="offering_status",
               choices=choices_of(Property, "offering_status")),
        Filter("construction", "Construction status", "حالة الإنشاء", "multi", field="construction_status",
               choices=choices_of(Property, "construction_status")),
        Filter("published", "Published", "منشور", "bool", field="is_published"),
        Filter("project", "Project", "المشروع", "choice", field="project_id",
               choices=lambda: {str(p.pk): (p.name, p.name_ar or p.name) for p in Project.objects.all()}),
    ]

    def base_queryset(self):
        return Property.objects.select_related("project", "developer_account", "token_metadata")


@register
class Projects(Dataset):
    key, en, ar, module, entity = "projects", "Projects", "المشاريع", "M05", "project"
    date_field = "created_at"
    test_field = "is_test"
    default_sort = "name"
    search_fields = ("name", "name_ar", "city")
    columns = [
        ref_col("project"),
        Col("name", "Project", "المشروع", field="name", field_ar="name_ar", link=("project", "pk")),
        Col("developer", "Developer", "المطور", annot=Coalesce(NullIf(F("developer__company_name"), Value("")), F("developer__contact_name"), output_field=CharField()),
            link=("developer", "developer_id")),
        Col("country", "Country", "الدولة", type="country", field="country"),
        Col("city", "City", "المدينة", field="city"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(Project, "status")),
        Col("value", "Project value (USD)", "قيمة المشروع (دولار)", type="money", field="total_value_usd", agg="sum"),
        Col("completion", "Completion %", "نسبة الإنجاز %", type="percent", field="completion_percent"),
        Col("properties", "Properties", "العقارات", type="int", annot=sub_count(Property, "project", is_test=False)),
        # C15: the same definition as on the properties list — units offered × unit price.
        Col("offering_value", "Offering value (USD)", "قيمة الطرح (دولار)", type="money", agg="sum",
            annot=sub_sum(Property, "project", ExpressionWrapper(F("token_price") * F("token_supply"),
                                                                 output_field=DecimalField(max_digits=24, decimal_places=2)),
                          is_test=False),
            description_en="Units offered × unit price, over the project's properties.",
            description_ar="الوحدات المطروحة × سعر الوحدة لعقارات المشروع."),
        Col("approved_value", "Approved value of its properties", "القيمة المعتمدة لعقاراته", type="money",
            annot=sub_sum(Property, "project", "total_value", is_test=False), default=False),
        Col("expected_completion", "Expected completion", "الإنجاز المتوقع", type="date", field="expected_completion"),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(Project, "status"))]

    def base_queryset(self):
        return Project.objects.select_related("developer")


@register
class Prices(Dataset):
    key, en, ar, module, entity = "prices", "Unit price history", "سجل أسعار الوحدات", "M04", "price"
    date_field = "effective_from"
    test_field = "property__is_test"
    default_sort = "-effective_from"
    property_field = "property"
    columns = [
        Col("property", "Property", "العقار", field="property__name", link=("property", "property_id")),
        Col("effective", "Effective from", "ساري من", type="datetime", field="effective_from"),
        Col("previous", "Previous price", "السعر السابق", type="money", field="previous_price"),
        Col("price", "New price", "السعر الجديد", type="money", field="price"),
        Col("phase", "Offering phase", "مرحلة الطرح", annot=Coalesce(NullIf(F("phase__name"), Value("")),
                                                                     NullIf(F("label"), Value("")), Value("")),
            field_ar="phase__name_ar", localize=_phase_name),
        Col("note", "Note", "ملاحظة", field="note", default=False),
        Col("by", "Recorded by", "سجله", field="created_by__email", category="personal", default=False),
    ]
    filters = [Filter("property", "Property", "العقار", "choice", field="property_id",
                      choices=lambda: {str(p.pk): (p.name, p.name_ar or p.name) for p in Property.objects.only("id", "name", "name_ar")})]

    def base_queryset(self):
        return PropertyPrice.objects.select_related("property", "phase", "created_by")


def _property_choices():
    return {str(p.pk): (p.name, p.name_ar or p.name) for p in Property.objects.only("id", "name", "name_ar")}


# C11 — what the data room, the valuation section and the insurance section of each property hold.
@register
class PropertyDocuments(Dataset):
    key, en, ar, module, entity = "property_documents", "Property documents", "مستندات العقارات", "M04", \
        "property_document"
    date_field = "date"
    test_field = "property__is_test"
    default_sort = "-date"
    property_field = "property"
    search_fields = ("name_en", "name", "property__name")
    columns = [
        Col("property", "Property", "العقار", field="property__name", field_ar="property__name_ar",
            link=("property", "property_id")),
        Col("name", "Document", "المستند", field="name_en", field_ar="name"),
        Col("type", "Type", "النوع", type="status", field="doc_type", choices=DOC_TYPES),
        Col("date", "Date", "التاريخ", type="date", field="date"),
        Col("has_file", "File attached", "الملف مرفق", type="bool",
            annot=Case(When(Q(file="") & Q(url=""), then=Value(False)), default=Value(True),
                       output_field=BooleanField())),
        Col("link", "Download link", "رابط التحميل", default=False, value=lambda o: o.download_url() or ""),
    ]
    filters = [
        Filter("property", "Property", "العقار", "choice", field="property_id", choices=_property_choices),
        Filter("type", "Type", "النوع", "multi", field="doc_type", choices=DOC_TYPES),
        Filter("no_file", "Listed without a file", "مدرج بلا ملف", "bool",
               apply=lambda qs, v: qs.filter(file="", url="") if v in (True, "true", "1") else qs),
    ]

    def base_queryset(self):
        return PropertyDocument.objects.select_related("property")


@register
class ConstructionPhases(Dataset):
    """M05-C1: completion milestones — the construction phases each property publishes, with their dates and
    progress, and whether each is done, late or under way."""
    key, en, ar, module, entity = "construction_phases", "Construction phases", "مراحل الإنشاء", "M05", ""
    date_field = "end_date"
    test_field = "property__is_test"
    default_sort = "end_date"
    property_field = "property"
    search_fields = ("name", "name_ar", "property__name")
    columns = [
        Col("property", "Property", "العقار", field="property__name", field_ar="property__name_ar",
            link=("property", "property_id")),
        Col("project", "Project", "المشروع", field="property__project__name", field_ar="property__project__name_ar",
            link=("project", "property__project_id")),
        Col("phase", "Phase", "المرحلة", field="name", field_ar="name_ar"),
        Col("start", "Starts", "تبدأ", type="date", field="start_date"),
        Col("end", "Due", "موعد الإنجاز", type="date", field="end_date"),
        Col("progress", "Progress %", "الإنجاز %", type="percent", field="progress"),
        Col("status", "Published status", "الحالة المعلنة", type="status", field="status",
            choices={**choices_of(PropertyPhase, "status"), "current": ("Current", "جارية")}, default=False),
        Col("token_price", "Unit price in this phase (USD)", "سعر الوحدة في هذه المرحلة (دولار)", type="money",
            field="token_price", default=False),
        Col("state", "State", "الحالة", type="status", annot=Case(
            When(Q(status="completed") | Q(progress__gte=100), then=Value("done")),
            When(end_date__lt=Cast(Now(), DateField()), then=Value("late")),
            When(Q(status="current") | Q(progress__gt=0), then=Value("in_progress")),
            default=Value("not_started"), output_field=CharField()),
            choices={"done": ("Done", "منجزة"), "late": ("Past its date", "تجاوزت موعدها"),
                     "in_progress": ("Under way", "قيد التنفيذ"), "not_started": ("Not started", "لم تبدأ")},
            description_en="Done when marked completed or at 100%; past its date when its due date has passed "
                           "before that.",
            description_ar="منجزة إذا أُعلنت مكتملة أو بلغت 100%؛ وتجاوزت موعدها إذا مرّ تاريخها قبل ذلك."),
    ]
    filters = [Filter("property", "Property", "العقار", "choice", field="property_id", choices=_property_choices)]

    def base_queryset(self):
        from apps.properties.models import PropertyPhase

        return PropertyPhase.objects.select_related("property", "property__project")


@register
class ConstructionMilestones(Dataset):
    """M05-C1: the construction milestones a property shows its investors, each reached once the property's
    construction progress gets to its threshold."""
    key, en, ar, module, entity = "construction_milestones", "Construction milestones", "معالم الإنشاء", "M05", ""
    test_field = "property__is_test"
    default_sort = "threshold"
    property_field = "property"
    search_fields = ("name_en", "name_ar", "property__name")
    columns = [
        Col("property", "Property", "العقار", field="property__name", field_ar="property__name_ar",
            link=("property", "property_id")),
        Col("project", "Project", "المشروع", field="property__project__name", field_ar="property__project__name_ar",
            link=("project", "property__project_id")),
        Col("milestone", "Milestone", "المعلم", field="name_en", field_ar="name_ar"),
        Col("threshold", "Reached at %", "يتحقق عند %", type="percent", field="threshold"),
        Col("progress", "Construction progress %", "تقدم الإنشاء %", type="percent",
            field="property__construction_progress"),
        Col("reached", "Reached", "تحقق", type="bool", annot=ExpressionWrapper(
            Q(property__construction_progress__gte=F("threshold")), output_field=BooleanField())),
    ]
    filters = [Filter("property", "Property", "العقار", "choice", field="property_id", choices=_property_choices)]

    def base_queryset(self):
        from apps.properties.models import ConstructionMilestone

        return ConstructionMilestone.objects.select_related("property", "property__project")


@register
class Valuations(Dataset):
    key, en, ar, module, entity = "valuations", "Valuations", "التقييمات", "M04", "valuation"
    date_field = "date"
    test_field = "property__is_test"
    default_sort = "-date"
    property_field = "property"
    search_fields = ("appraiser", "property__name")
    columns = [
        Col("property", "Property", "العقار", field="property__name", field_ar="property__name_ar",
            link=("property", "property_id")),
        Col("date", "Valuation date", "تاريخ التقييم", type="date", field="date"),
        Col("valuation", "Valuation", "قيمة التقييم", type="money", field="valuation"),
        Col("appraiser", "Appraiser", "المقيّم", field="appraiser"),
        Col("approved_value", "Approved value", "القيمة المعتمدة", type="money", field="property__total_value",
            currency_field="currency"),
        Col("currency", "Value currency", "عملة القيمة", field="property__approved_value_currency"),
    ]
    filters = [Filter("property", "Property", "العقار", "choice", field="property_id", choices=_property_choices)]

    def base_queryset(self):
        return ValuationReport.objects.select_related("property")


@register
class Insurance(Dataset):
    key, en, ar, module, entity = "insurance", "Insurance", "التأمين", "M04", ""
    test_field = "property__is_test"
    default_sort = "property__name"
    property_field = "property"
    search_fields = ("provider", "policy_number", "property__name")
    columns = [
        Col("property", "Property", "العقار", field="property__name", field_ar="property__name_ar",
            link=("property", "property_id")),
        Col("active", "Insurance active", "التأمين ساري", type="bool", field="property__insurance_active"),
        Col("provider", "Insurer", "شركة التأمين", field="provider"),
        Col("policy", "Policy no.", "رقم الوثيقة", field="policy_number"),
        Col("coverage", "Coverage", "مبلغ التغطية", type="money", field="coverage_amount"),
        Col("reinsurer", "Reinsurer", "معيد التأمين", field="reinsurer", default=False),
        Col("valuation_firm", "Valuation firm", "شركة التقييم", field="valuation_firm", default=False),
    ]
    filters = [Filter("property", "Property", "العقار", "choice", field="property_id", choices=_property_choices)]

    def base_queryset(self):
        return InsuranceInfo.objects.select_related("property")


@register
class RentPeriods(Dataset):
    key, en, ar, module, entity = "rent_periods", "Rental returns by period", "العوائد الإيجارية حسب الفترة", "M04", "rent_period"
    date_field = "period_end"
    test_field = "property__is_test"
    default_sort = "-period_start"
    columns = [
        Col("property", "Property", "العقار", field="property__name", link=("property", "property_id")),
        Col("period", "Period", "الفترة", field="label"),
        Col("start", "From", "من", type="date", field="period_start"),
        Col("end", "To", "إلى", type="date", field="period_end"),
        Col("collected", "Rent collected (USD)", "الإيجار المحصل (دولار)", type="money", field="rent_collected_usd", agg="sum"),
        Col("expenses", "Expenses (USD)", "المصروفات (دولار)", type="money", field="expenses_usd", agg="sum"),
        Col("distributed", "Distributed (USD)", "الموزع (دولار)", type="money", agg="sum",
            annot=Coalesce(F("distribution__pool_amount_usd"), ZERO)),
        Col("remaining", "Remaining (USD)", "المتبقي (دولار)", type="money", agg="sum",
            annot=F("rent_collected_usd") - F("expenses_usd") - Coalesce(F("distribution__pool_amount_usd"), ZERO)),
        Col("expected_yield", "Expected yield %", "العائد المتوقع %", type="percent", field="expected_yield_percent"),
        Col("realised_yield", "Realised yield % (annualised)", "العائد المحقق % (سنوي)", type="percent",
            annot=ExpressionWrapper(
                Coalesce(F("distribution__pool_amount_usd"), ZERO) * Value(Decimal("36500")) / (
                    NullIf(F("property__total_value"), Value(Decimal("0"))) *
                    Func(F("period_end"), F("period_start"), template="((%(expressions)s) + 1)", arg_joiner=" - ",
                         output_field=IntegerField())),
                output_field=DecimalField(max_digits=12, decimal_places=2)),
            description_en="Distributed ÷ approved property value, annualised over the period's days.",
            description_ar="الموزع ÷ القيمة المعتمدة للعقار، محولاً لنسبة سنوية حسب أيام الفترة."),
        Col("entitlement_start", "Entitlement from", "الاستحقاق من", type="date", field="entitlement_start", default=False),
        Col("entitlement_end", "Entitlement to", "الاستحقاق إلى", type="date", field="entitlement_end", default=False),
        Col("investors", "Investors allocated", "المستثمرون المخصص لهم", type="int",
            annot=sub_count(DistributionPayout, "distribution", on="distribution_id")),
    ]
    filters = [Filter("property", "Property", "العقار", "choice", field="property_id",
                      choices=lambda: {str(p.pk): (p.name, p.name_ar or p.name) for p in Property.objects.only("id", "name", "name_ar")})]

    def base_queryset(self):
        return RentPeriod.objects.select_related("property", "distribution")


@register
class Contracts(Dataset):
    key, en, ar, module, entity = "contracts", "Smart contracts", "العقود الذكية", "M11", "contract"
    date_field = "deployed_at"
    test_field = "property__is_test"
    default_sort = "-deployed_at"
    search_fields = ("deployed_contract_address", "property__name", "deployment_tx")
    columns = [
        Col("property", "Property", "العقار", field="property__name", link=("property", "property_id")),
        Col("address", "Contract address", "عنوان العقد", type="address", field="deployed_contract_address",
            link=("contract", "pk")),
        Col("network", "Network", "الشبكة", field="deployment_network"),
        Col("chain", "Chain id", "معرف الشبكة", type="int", field="deployment_chain_id", default=False),
        # C3: every contract in this register is the platform's PropertyToken (blockchain/contracts/
        # PropertyToken.sol: ERC-20 + AccessControl + Pausable). The catalogue's display fields
        # (TokenMetadata.standard "ERC-1155", .verified) are illustrative and never shown here as facts.
        Col("standard", "Standard", "المعيار", annot=Value("ERC-20"), default=False,
            description_en="PropertyToken — ERC-20 with roles and pause (the contract the platform deploys).",
            description_ar="PropertyToken — ERC-20 مع الأدوار والإيقاف المؤقت (العقد الذي تنشره المنصة)."),
        Col("version", "Version", "الإصدار", type="int",
            annot=Func(Coalesce(F("previous_deployments"), Value([], output_field=JSONField())),
                       function="jsonb_array_length", output_field=IntegerField()) + 1,
            description_en="1 for the property's first contract; +1 for each earlier deployment it replaced "
                           "(e.g. a testnet contract before the mainnet one).",
            description_ar="1 لأول عقد للعقار، ويزيد 1 لكل نشر سابق حلّ محله (مثل عقد الشبكة التجريبية قبل الرئيسية)."),
        Col("deployed", "Deployed", "تاريخ النشر", type="datetime", field="deployed_at"),
        Col("tx", "Deployment tx", "معاملة النشر", type="hash", field="deployment_tx"),
        Col("supply", "Units offered", "الوحدات المطروحة", type="int", field="total_supply",
            description_en="The property's offering: the units that can be issued on this contract.",
            description_ar="طرح العقار: الوحدات التي يمكن إصدارها على هذا العقد."),
        # M11-C1: the units the platform's record says exist on the contract — every active holding of the
        # property (listed units included: they sit in escrow on the same contract)
        Col("held", "Units held", "الوحدات المملوكة", type="int",
            annot=sub_sum(OwnershipToken, "property_id", "token_amount", out=IntegerField(), on="property__slug",
                          status="active"),
            description_en="Units of the property held now in the platform's record (all holders, listed units "
                           "included — they stay in the seller's wallet, locked in the record).",
            description_ar="وحدات العقار المملوكة حالياً في سجل المنصة (كل المالكين، والوحدات المعروضة للبيع ضمنها)."),
        # C14: what the contract itself said at its last successful read (nightly reconciliation).
        Col("onchain_supply", "On-chain units", "وحدات البلوكشين", type="int",
            field="control_check__onchain_supply",
            description_en="totalSupply() read from the contract at the last check; empty until it has been read.",
            description_ar="totalSupply() مقروءة من العقد عند آخر فحص؛ فارغة حتى تُقرأ."),
        Col("supply_diff", "On-chain minus record", "البلوكشين ناقص السجل", type="int",
            annot=ExpressionWrapper(F("control_check__onchain_supply") - sub_sum(
                OwnershipToken, "property_id", "token_amount", out=IntegerField(), on="property__slug",
                status="active"), output_field=IntegerField()),
            description_en="Units issued on the contract (last read) less the units held in the record; empty "
                           "until the contract has been read. Anything but 0 is an ownership difference.",
            description_ar="الوحدات الصادرة على العقد (آخر قراءة) ناقص الوحدات المملوكة في السجل؛ فارغة حتى يُقرأ "
                           "العقد. أي قيمة غير 0 فرق في الملكية."),
        Col("max_supply", "Maximum units (cap)", "الحد الأقصى للوحدات", type="int", field="control_check__max_supply",
            default=False),
        Col("state", "State", "الحالة", type="status", annot=Case(
            When(control_check__checked_at__isnull=True, then=Value("not_checked")),
            When(control_check__paused=True, then=Value("paused")),
            When(control_check__has_pause_switch=False, then=Value("no_pause_switch")),
            default=Value("active"), output_field=CharField()),
            choices={"active": ("Active", "نشط"), "paused": ("Paused", "موقوف مؤقتاً"),
                     "no_pause_switch": ("Active (no pause switch)", "نشط (بلا زر إيقاف)"),
                     "not_checked": ("Not read yet", "لم يُقرأ بعد")}),
        Col("checked", "State read at", "وقت قراءة الحالة", type="datetime", field="control_check__checked_at",
            default=False),
        Col("check_error", "Last read error", "خطأ آخر قراءة", field="control_check__check_error", default=False),
        Col("audit_ref", "Audit report", "تقرير التدقيق", field="control_check__audit_report_ref",
            description_en="The security audit report of the contract, as entered from the auditor's report.",
            description_ar="تقرير التدقيق الأمني للعقد كما أُدخل من تقرير المدقق."),
        Col("audit_url", "Audit report link", "رابط تقرير التدقيق", field="control_check__audit_report_url",
            default=False),
        Col("explorer", "Explorer link", "رابط المستكشف", default=False, annot=Concat(
            Case(When(deployment_chain_id=56, then=Value("https://bscscan.com/address/")),
                 default=Value("https://testnet.bscscan.com/address/"), output_field=CharField()),
            F("deployed_contract_address"), output_field=CharField()),
            description_en="On the network the contract was deployed to (its chain id).",
            description_ar="على الشبكة التي نُشر عليها العقد (معرّف الشبكة)."),
        Col("factory", "Factory", "المصنع", type="address", field="factory_address", default=False),
    ]
    filters = [
        Filter("state", "State", "الحالة", "multi", field="_a_state",
               choices={"active": ("Active", "نشط"), "paused": ("Paused", "موقوف مؤقتاً"),
                        "no_pause_switch": ("Active (no pause switch)", "نشط (بلا زر إيقاف)"),
                        "not_checked": ("Not read yet", "لم يُقرأ بعد")}),
        # bug fix: the units issued on the contract are compared with the units held in the record — not with
        # the offering, which every contract not sold out would "differ" from
        Filter("supply_differs", "On-chain units differ from the record", "وحدات البلوكشين تختلف عن السجل", "bool",
               apply=lambda qs, v: qs.filter(control_check__onchain_supply__isnull=False).exclude(
                   _a_supply_diff=0) if v in (True, "true", "1") else qs),
    ]

    chain_field = "deployment_chain_id"

    def base_queryset(self):
        return TokenMetadata.objects.exclude(deployed_contract_address="").select_related("property", "control_check")


from apps.properties.models import AssetType  # noqa: E402

from .helpers import AR as _AR  # noqa: E402

ASSET_TYPES = {v: (str(lbl), _AR.get(v, str(lbl))) for v, lbl in AssetType.choices}


@register
class ListingRequests(Dataset):
    key, en, ar, module, entity = "listing_requests", "Listing requests", "طلبات إدراج العقارات", "M05", "listing"
    date_field = "created_at"
    test_field = "submitter__is_test"
    default_sort = "-created_at"
    search_fields = ("name", "city", "submitter__email")
    columns = [
        ref_col("listing"),
        Col("name", "Property", "العقار", field="name"),
        Col("submitter", "Submitted by", "مقدم الطلب", field="submitter__email", category="personal",
            link=("owner_user", "submitter_id")),
        Col("type", "Type", "النوع", field="property_type", choices=ASSET_TYPES),
        Col("country", "Country", "الدولة", type="country", field="country"),
        Col("city", "City", "المدينة", field="city"),
        Col("value", "Value (USD)", "القيمة (دولار)", type="money", field="property_value_usd", agg="sum"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(PropertySubmission, "status")),
        Col("submitted", "Submitted", "تاريخ التقديم", type="datetime", field="submitted_at"),
        Col("reviewed", "Reviewed", "تاريخ المراجعة", type="datetime", field="reviewed_at", default=False),
        Col("published", "Published property", "العقار المنشور", field="published_property__name",
            link=("property", "published_property_id")),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status",
                      choices=choices_of(PropertySubmission, "status"))]

    def base_queryset(self):
        return PropertySubmission.objects.select_related("submitter", "published_property")
