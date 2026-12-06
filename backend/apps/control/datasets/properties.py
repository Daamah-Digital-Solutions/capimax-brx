"""Properties, projects, prices, rent periods, smart contracts, listing requests (M04, M05, M11)."""
from __future__ import annotations

from decimal import Decimal

from django.db.models import DecimalField, ExpressionWrapper, F, Func, IntegerField, Value
from django.db.models.functions import Coalesce, NullIf

from apps.control.models import Project, PropertyOwnerLink, RentPeriod
from apps.distributions.models import DistributionPayout
from apps.investments.models import Investment
from apps.owner.models import PropertySubmission
from apps.properties.models import Property, PropertyPrice, TokenMetadata
from apps.wallets.models import OwnershipToken

from .base import Col, Dataset, Filter, register
from .helpers import ZERO, choices_of, ref_col, sub_count, sub_sum
from .parties import PRIMARY


def _units_sold():
    return sub_sum(Investment, "property", "token_amount", q=PRIMARY, out=IntegerField())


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
        Col("name", "Property", "العقار", field="name", link=("property", "pk")),
        Col("name_ar", "Arabic name", "الاسم بالعربية", field="name_ar", default=False),
        Col("slug", "Code", "الكود", field="slug", default=False),
        Col("country", "Country", "الدولة", type="country", field="country"),
        Col("city", "City", "المدينة", field="city"),
        Col("project", "Project", "المشروع", field="project__name", field_ar="project__name_ar",
            link=("project", "project_id")),
        Col("developer", "Developer", "المطور", field="developer_account__company_name",
            link=("developer", "developer_account_id")),
        Col("owners", "Owner accounts", "حسابات الملاك", type="int", annot=sub_count(PropertyOwnerLink, "property"),
            default=False),
        Col("legal_entity", "Legal entity", "الكيان القانوني", field="legal_entity", default=False),
        Col("model", "Offering model", "نموذج الطرح", type="status", field="model", choices=choices_of(Property, "model")),
        Col("construction", "Construction status", "حالة الإنشاء", type="status", field="construction_status",
            choices=choices_of(Property, "construction_status")),
        Col("offering", "Offering status", "حالة الطرح", type="status", field="offering_status",
            choices=choices_of(Property, "offering_status")),
        Col("value", "Approved value", "القيمة المعتمدة", type="money", field="total_value", agg="sum"),
        Col("currency", "Value currency", "عملة القيمة", field="approved_value_currency", default=False),
        Col("price", "Unit price (USD)", "سعر الوحدة (دولار)", type="money", field="token_price"),
        Col("supply", "Units offered", "الوحدات المطروحة", type="int", field="token_supply", agg="sum"),
        Col("offering_value", "Offering value (USD)", "قيمة الطرح (دولار)", type="money", agg="sum",
            annot=ExpressionWrapper(F("token_price") * F("token_supply"),
                                    output_field=DecimalField(max_digits=24, decimal_places=2)),
            description_en="Units offered × unit price.", description_ar="الوحدات المطروحة × سعر الوحدة."),
        Col("sold", "Units sold", "الوحدات المباعة", type="int", agg="sum", annot=_units_sold()),
        Col("remaining", "Units remaining", "الوحدات المتبقية", type="int", agg="sum",
            annot=F("token_supply") - _units_sold()),
        Col("sales", "Primary sales (USD)", "المبيعات الأولية (دولار)", type="money", agg="sum",
            annot=sub_sum(Investment, "property", "amount_invested", q=PRIMARY)),
        Col("buyers", "Unique buyers", "المشترون (بدون تكرار)", type="int",
            annot=sub_count(Investment, "property", "user", q=PRIMARY)),
        Col("holders", "Current holders", "الحائزون حالياً", type="int",
            annot=sub_count(OwnershipToken, "property_id", "wallet__user", on="slug", status="active",
                            token_amount__gt=0)),
        Col("expected_yield", "Expected yield %", "العائد المتوقع %", type="percent", field="expected_yield", default=False),
        Col("contract", "Smart contract", "العقد الذكي", type="address", field="token_metadata__deployed_contract_address",
            default=False),
        Col("published", "Published", "منشور", type="bool", field="is_published"),
        Col("created", "Created", "تاريخ الإنشاء", type="datetime", field="created_at", default=False),
    ]
    filters = [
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
        Col("developer", "Developer", "المطور", field="developer__company_name", link=("developer", "developer_id")),
        Col("country", "Country", "الدولة", type="country", field="country"),
        Col("city", "City", "المدينة", field="city"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(Project, "status")),
        Col("value", "Project value (USD)", "قيمة المشروع (دولار)", type="money", field="total_value_usd", agg="sum"),
        Col("completion", "Completion %", "نسبة الإنجاز %", type="percent", field="completion_percent"),
        Col("properties", "Properties", "العقارات", type="int", annot=sub_count(Property, "project")),
        Col("offering_value", "Offering value (USD)", "قيمة الطرح (دولار)", type="money", agg="sum",
            annot=sub_sum(Property, "project", "total_value")),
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
                                                                     NullIf(F("label"), Value("")), Value(""))),
        Col("note", "Note", "ملاحظة", field="note", default=False),
        Col("by", "Recorded by", "سجله", field="created_by__email", category="personal", default=False),
    ]
    filters = [Filter("property", "Property", "العقار", "choice", field="property_id",
                      choices=lambda: {str(p.pk): (p.name, p.name_ar or p.name) for p in Property.objects.only("id", "name", "name_ar")})]

    def base_queryset(self):
        return PropertyPrice.objects.select_related("property", "phase", "created_by")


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
        Col("standard", "Standard", "المعيار", field="standard", default=False),
        Col("deployed", "Deployed", "تاريخ النشر", type="datetime", field="deployed_at"),
        Col("tx", "Deployment tx", "معاملة النشر", type="hash", field="deployment_tx"),
        Col("supply", "Total units", "إجمالي الوحدات", type="int", field="total_supply"),
        Col("factory", "Factory", "المصنع", type="address", field="factory_address", default=False),
        Col("verified", "Verified", "موثق", type="bool", field="verified"),
    ]
    filters = []

    def base_queryset(self):
        return TokenMetadata.objects.exclude(deployed_contract_address="").select_related("property")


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
        Col("type", "Type", "النوع", field="property_type"),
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
