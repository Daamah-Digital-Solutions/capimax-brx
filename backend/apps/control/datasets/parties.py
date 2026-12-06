"""Parties: investors, developers, owners, brokers, liquidity providers, partners (M02, M05, M06, M08)."""
from __future__ import annotations

from django.db.models import Exists, F, OuterRef, Q, Value
from django.db.models.functions import Coalesce, NullIf

from apps.broker.models import BrokerCommission, BrokerProfile
from apps.control.models import ArchivedDocument, Project, PropertyOwnerLink
from apps.properties.models import Property
from apps.core.models import Profile, User
from apps.developer.models import DeveloperProfile
from apps.investments.models import PLAN_SPLIT_METHOD, RESALE_PAYMENT_METHODS, Investment
from apps.kyc.models import UserKYC
from apps.lp.models import LiquidityProvider
from apps.owner.models import OwnerProfile
from apps.partners.models import PartnerProfile
from apps.wallets.models import OwnershipToken

from .base import Col, Dataset, Filter, register
from .helpers import choices_of, ref_col, sub_count, sub_sum

PRIMARY = Q(payment_status="completed") & ~Q(payment_method__in=list(RESALE_PAYMENT_METHODS) + [PLAN_SPLIT_METHOD])


def investor_queryset():
    """Investors = non-staff accounts registered as investors, plus any account (of any role)
    that has bought units — so every buyer is counted once (P-03)."""
    bought = Investment.objects.filter(user=OuterRef("pk"), payment_status="completed")
    return (User.objects.filter(is_staff=False, is_superuser=False)
            .annotate(_bought=Exists(bought))
            .filter(Q(profile__role="investor") | Q(_bought=True))
            .select_related("profile", "kyc", "balance", "profile__referred_by_broker"))


def _depositor(qs, yes: bool):
    """Accounts with at least one credited wallet deposit (card, crypto or bank)."""
    from apps.wallets.models import Deposit

    has = Exists(Deposit.objects.filter(user=OuterRef("pk"), credited=True))
    return qs.annotate(_deposited=has).filter(_deposited=yes)


def _funded(qs, yes: bool):
    """First money in: a credited deposit OR a completed purchase paid directly (card / crypto)."""
    from apps.wallets.models import Deposit

    dep = Exists(Deposit.objects.filter(user=OuterRef("pk"), credited=True))
    paid = Exists(Investment.objects.filter(user=OuterRef("pk"), payment_status="completed"))
    qs = qs.annotate(_dep=dep, _paid=paid)
    return qs.filter(Q(_dep=True) | Q(_paid=True)) if yes else qs.filter(_dep=False, _paid=False)


def _inactive(qs, yes: bool):
    """No sign-in and no purchase in the last 90 days."""
    import datetime as _dt

    from django.utils import timezone as _tz

    cutoff = _tz.now() - _dt.timedelta(days=90)
    recent = Exists(Investment.objects.filter(user=OuterRef("pk"), created_at__gte=cutoff))
    qs = qs.annotate(_recent=recent)
    active = Q(_recent=True) | Q(last_login__gte=cutoff)
    return qs.exclude(active) if yes else qs.filter(active)


def _country():
    return Coalesce(NullIf(F("kyc__country"), Value("")), NullIf(F("profile__country"), Value("")), Value(""))


@register
class Investors(Dataset):
    key, en, ar, module, entity = "investors", "Investors", "المستثمرون", "M02", "investor"
    description_en = "Every investor account: identity, verification, activity and balances."
    description_ar = "كل حسابات المستثمرين: الهوية والتحقق والنشاط والأرصدة."
    date_field = "date_joined"
    party_field = "pk"
    test_field = "is_test"
    default_sort = "-date_joined"
    search_fields = ("email", "profile__full_name", "kyc__first_name", "kyc__last_name", "profile__phone")
    columns = [
        ref_col("investor"),
        Col("name", "Name", "الاسم", field="profile__full_name", category="personal", link=("investor", "pk")),
        Col("email", "Email", "البريد الإلكتروني", type="email", field="email", category="personal"),
        Col("phone", "Phone", "الهاتف", field="profile__phone", category="personal", default=False),
        Col("residence", "Residence country", "دولة الإقامة", type="country", annot=_country()),
        Col("nationality", "Nationality", "الجنسية", type="country", field="kyc__nationality", category="personal"),
        Col("joined", "Registered", "تاريخ التسجيل", type="datetime", field="date_joined"),
        Col("role", "Account role", "نوع الحساب", type="status", field="profile__role",
            choices=choices_of(Profile, "role"), default=False),
        Col("account_status", "Account status", "حالة الحساب", type="status", field="is_active",
            default=False),
        Col("kyc", "Verification", "التحقق", type="status", field="kyc__status", choices=choices_of(UserKYC, "status")),
        Col("kyc_approved", "Verified on", "تاريخ التحقق", type="datetime", field="kyc__approved_at", default=False),
        Col("broker", "Referring broker", "الوسيط المحيل", field="profile__referred_by_broker__contact_name",
            link=("broker", "profile__referred_by_broker_id")),
        Col("source", "Registration source", "مصدر التسجيل", annot=Coalesce(
            NullIf(F("profile__referred_by_broker__referral_code"), Value("")), Value("direct")), default=False,
            choices={"direct": ("Direct (no referral)", "مباشر (بدون إحالة)")}),
        Col("properties", "Properties", "العقارات", type="int",
            annot=sub_count(Investment, "user", "property", payment_status="completed"),
            description_en="Distinct properties bought (primary or market).",
            description_ar="عدد العقارات المختلفة المشتراة (أولي أو من السوق)."),
        Col("purchases", "Primary purchases", "عمليات الشراء الأولية", type="int",
            annot=sub_count(Investment, "user", q=PRIMARY)),
        Col("invested", "Total invested (USD)", "إجمالي الاستثمار (دولار)", type="money", agg="sum",
            annot=sub_sum(Investment, "user", "amount_invested", q=PRIMARY),
            description_en="Unit value of completed primary purchases (fees excluded).",
            description_ar="قيمة الوحدات في عمليات الشراء الأولية المكتملة (بدون الرسوم)."),
        Col("units", "Units held", "الوحدات المملوكة", type="int", agg="sum",
            annot=sub_sum(OwnershipToken, "wallet__user", "token_amount", status="active")),
        Col("balance", "Wallet available (USD)", "المتاح في المحفظة (دولار)", type="money", agg="sum",
            field="balance__current_balance"),
        Col("reserved", "Reserved for withdrawals (USD)", "محجوز لطلبات السحب (دولار)", type="money",
            field="balance__reserved", default=False),
        Col("last_login", "Last sign-in", "آخر دخول", type="datetime", field="last_login", default=False),
        Col("is_test", "Test account", "حساب تجريبي", type="bool", field="is_test", default=False),
    ]
    filters = [
        Filter("kyc", "Verification", "التحقق", "multi", field="kyc__status", choices=choices_of(UserKYC, "status")),
        Filter("residence", "Residence country", "دولة الإقامة", "text", apply=lambda qs, v: qs.filter(
            Q(kyc__country__iexact=v) | Q(profile__country__iexact=v))),
        Filter("nationality", "Nationality", "الجنسية", "text", field="kyc__nationality"),
        Filter("broker", "Referred by broker", "عن طريق وسيط", "bool",
               apply=lambda qs, v: qs.filter(profile__referred_by_broker__isnull=not (v in (True, "true", "1")))),
        Filter("verified_on", "Verified between", "تاريخ التحقق بين", "daterange", field="kyc__approved_at"),
        Filter("depositor", "Funded the wallet", "أودع في المحفظة", "bool",
               apply=lambda qs, v: _depositor(qs, v in (True, "true", "1"))),
        Filter("inactive", "Inactive for 90 days", "غير نشط منذ 90 يوماً", "bool",
               apply=lambda qs, v: _inactive(qs, v in (True, "true", "1"))),
        Filter("no_documents", "No document archived", "لا توجد مستندات مؤرشفة", "bool",
               apply=lambda qs, v: qs.annotate(_has_doc=Exists(ArchivedDocument.objects.filter(party_user=OuterRef("pk"))))
               .filter(_has_doc=not (v in (True, "true", "1")))),
        Filter("funded", "Funded (deposit or paid purchase)", "موّل حسابه (إيداع أو شراء مدفوع)", "bool",
               apply=lambda qs, v: _funded(qs, v in (True, "true", "1"))),
        Filter("buyer", "Completed a purchase", "أتم عملية شراء", "bool",
               apply=lambda qs, v: qs.filter(_bought=v in (True, "true", "1"))),
        Filter("repeat", "Bought more than once", "اشترى أكثر من مرة", "bool",
               apply=lambda qs, v: qs.annotate(_n_done=sub_count(Investment, "user", payment_status="completed"))
               .filter(**({"_n_done__gte": 2} if v in (True, "true", "1") else {"_n_done__lt": 2}))),
        Filter("holder", "Currently holds units", "يملك وحدات حالياً", "bool",
               apply=lambda qs, v: qs.filter(**{"wallet__ownership_tokens__status": "active",
                                                "wallet__ownership_tokens__token_amount__gt": 0}).distinct()
               if v in (True, "true", "1") else qs.exclude(wallet__ownership_tokens__status="active")),
        Filter("joined", "Registered between", "تاريخ التسجيل", "daterange", field="date_joined"),
    ]

    def base_queryset(self):
        return investor_queryset()

    def profile_base_queryset(self):
        # Any account opens as a party profile (an LP or owner who sold units, a requester…).
        return User.objects.select_related("profile", "kyc", "balance", "profile__referred_by_broker")


def _kyb_party(model, key, en, ar, module, entity, extra_cols=(), date="applied_at"):
    class _DS(Dataset):
        pass
    _DS.key, _DS.en, _DS.ar, _DS.module, _DS.entity = key, en, ar, module, entity
    _DS.date_field = date
    _DS.party_field = "user"
    _DS.test_field = "user__is_test"
    _DS.default_sort = f"-{date}"
    names = {f.name for f in model._meta.fields}
    _DS.search_fields = tuple(x for x in ("company_name", "contact_name", "email", "user__email") if x in names or "__" in x)
    cols = [ref_col(entity)]
    if "company_name" in names:
        cols.append(Col("company", "Company", "الشركة", field="company_name", link=(entity, "pk")))
    cols += [
        Col("contact", "Contact", "جهة الاتصال", field="contact_name", category="personal",
            link=(entity, "pk") if "company_name" not in names else None),
        Col("email", "Email", "البريد الإلكتروني", type="email", field="email", category="personal"),
        Col("phone", "Phone", "الهاتف", field="phone", category="personal", default=False),
    ]
    if "country" in names:
        cols.append(Col("country", "Country", "الدولة", type="country", field="country"))
    cols += [
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(model, "status")),
    ]
    if "kyb_status" in names:
        cols.append(Col("kyb", "Business verification", "التحقق من المنشأة", type="status", field="kyb_status",
                        choices=choices_of(model, "kyb_status")))
    cols += [Col("applied", "Applied", "تاريخ الطلب", type="datetime", field=date),
             Col("approved", "Approved", "تاريخ الاعتماد", type="datetime", field="approved_at", default=False)]
    cols += list(extra_cols)
    _DS.columns = cols
    _DS.filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(model, "status"))]
    if "kyb_status" in names:
        _DS.filters.append(Filter("kyb", "Business verification", "التحقق من المنشأة", "multi", field="kyb_status",
                                  choices=choices_of(model, "kyb_status")))
    if "country" in names:
        _DS.filters.append(Filter("country", "Country", "الدولة", "text", field="country"))
    _DS.base_queryset = lambda self: model.objects.select_related("user")
    _DS.__name__ = f"DS_{key}"
    return register(_DS)


_kyb_party(DeveloperProfile, "developers", "Developers", "المطورون", "M05", "developer", extra_cols=[
    Col("projects", "Projects", "المشاريع", type="int", annot=sub_count(
        Project, "developer")),
    Col("properties", "Properties", "العقارات", type="int", annot=sub_count(
        Property, "developer_account")),
])
_kyb_party(OwnerProfile, "owners", "Owners", "الملاك", "M05", "owner", extra_cols=[
    Col("properties", "Properties", "العقارات", type="int", annot=sub_count(
        PropertyOwnerLink, "owner")),
])
_kyb_party(LiquidityProvider, "lps", "Liquidity providers", "مزودو السيولة", "M08", "lp", extra_cols=[
    Col("committed", "Registered liquidity (USD)", "السيولة المسجلة (دولار)", type="money", field="investment_amount", agg="sum"),
    Col("balance", "Available balance (USD)", "الرصيد المتاح (دولار)", type="money", field="current_balance", agg="sum"),
    Col("deposited", "Total deposited (USD)", "إجمالي الإيداعات (دولار)", type="money", field="total_deposited", default=False),
    Col("withdrawn", "Total withdrawn (USD)", "إجمالي السحوبات (دولار)", type="money", field="total_withdrawn", default=False),
    Col("earnings", "Earnings (USD)", "الأرباح (دولار)", type="money", field="total_earnings", default=False),
])
_kyb_party(PartnerProfile, "partners", "Partners", "الشركاء", "M05", "partner")


@register
class Brokers(Dataset):
    key, en, ar, module, entity = "brokers", "Brokers", "الوسطاء", "M06", "broker"
    date_field = "applied_at"
    party_field = "user"
    test_field = "user__is_test"
    default_sort = "-applied_at"
    search_fields = ("contact_name", "email", "referral_code", "license_number")
    columns = [
        ref_col("broker"),
        Col("name", "Broker", "الوسيط", field="contact_name", category="personal", link=("broker", "pk")),
        Col("email", "Email", "البريد الإلكتروني", type="email", field="email", category="personal"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(BrokerProfile, "status")),
        Col("code", "Referral code", "كود الإحالة", field="referral_code"),
        Col("rate", "Commission rate %", "نسبة العمولة %", type="percent", field="commission_rate"),
        Col("license", "Licence no.", "رقم الترخيص", field="license_number", default=False),
        Col("license_expiry", "Licence expiry", "انتهاء الترخيص", type="date", field="license_expiry", default=False),
        Col("referrals", "Referred investors", "المستثمرون المحالون", type="int",
            annot=sub_count(Profile, "referred_by_broker")),
        Col("commissions", "Commissions (USD)", "العمولات (دولار)", type="money", agg="sum",
            annot=sub_sum(BrokerCommission, "broker", "commission")),
        Col("paid", "Paid (USD)", "المدفوع (دولار)", type="money", agg="sum",
            annot=sub_sum(BrokerCommission, "broker", "paid_amount")),
        Col("applied", "Applied", "تاريخ الطلب", type="datetime", field="applied_at"),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(BrokerProfile, "status"))]

    def base_queryset(self):
        return BrokerProfile.objects.select_related("user")
