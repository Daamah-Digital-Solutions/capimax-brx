"""Secondary market, liquidity market, distributions, transfers, family, certificates, brokers'
referrals & commissions, support (M06, M07, M08, M11, M12)."""
from __future__ import annotations

from django.db.models import BooleanField, DateField, DecimalField, ExpressionWrapper, F, Func, IntegerField, Q
from django.db.models.functions import Cast, Coalesce, Now
from django.utils import timezone

from apps.broker.models import BrokerCommission, BrokerLead, BrokerProfile
from apps.control.refs import ref
from apps.certificates.models import Certificate
from apps.core.models import Profile
from apps.distributions.models import Distribution, DistributionPayout
from apps.family.models import FamilyAccount
from apps.investments.models import Investment
from apps.lp.models import LiquidityProvider, LPHolding, LPMarketListing, LPTransaction
from apps.secondary_market.models import SecondaryMarketListing
from apps.support.models import SupportTicket
from apps.transfers.models import Beneficiary, EstateClaim, UnitTransfer

from .base import Col, Dataset, Filter, register
from .helpers import choices_of, hours_between, ref_col, sub_count, sub_sum
from .parties import PRIMARY

MONEY = DecimalField(max_digits=20, decimal_places=2)


@register
class SecondaryDeals(Dataset):
    key, en, ar, module, entity = "secondary_deals", "Secondary market offers & deals", "عروض وصفقات السوق الثانوي", "M07", "secondary_deal"
    date_field = "listed_at"
    party_field = "seller"
    test_field = "seller__is_test"
    default_sort = "-listed_at"
    search_fields = ("seller__email", "buyer__email", "property_name", "settlement_tx_hash")
    columns = [
        ref_col("secondary_deal"),
        Col("listed", "Listed", "تاريخ العرض", type="datetime", field="listed_at"),
        Col("seller", "Seller", "البائع", field="seller__email", category="personal", link=("investor", "seller_id")),
        Col("buyer", "Buyer", "المشتري", field="buyer__email", category="personal", link=("investor", "buyer_id")),
        Col("property", "Property", "العقار", field="property_name", link=("property_slug", "property_id")),
        Col("units", "Units", "الوحدات", type="int", field="token_amount", agg="sum"),
        Col("unit_price", "Unit price (USD)", "سعر الوحدة (دولار)", type="money", field="unit_price"),
        Col("value", "Value (USD)", "القيمة (دولار)", type="money", field="total_value", agg="sum"),
        Col("buyer_fee", "Buyer fee (USD)", "رسوم المشتري (دولار)", type="money", field="platform_fee_amount", agg="sum"),
        Col("seller_fee", "Seller fee (USD)", "رسوم البائع (دولار)", type="money", field="seller_fee_amount", agg="sum",
            default=False),
        Col("lp_share", "LP's fee share (USD)", "حصة مزود السيولة (دولار)", type="money", field="lp_fee_share_amount",
            default=False),
        Col("seller_net", "Seller receives (USD)", "صافي البائع (دولار)", type="money", field="net_amount", default=False),
        Col("age_days", "Days on offer", "أيام العرض", type="int", default=False,
            annot=Func(Cast(Coalesce(F("completed_at"), Now()), DateField()), Cast(F("listed_at"), DateField()),
                       template="(%(expressions)s)", arg_joiner=" - ", output_field=IntegerField()),
            description_en="Days from listing to completion (still open: until today).",
            description_ar="الأيام من العرض حتى الإتمام (المفتوح: حتى اليوم)."),
        Col("plan", "Installment position", "مركز تقسيط", type="bool", annot=ExpressionWrapper(
            Q(plan__isnull=False), output_field=BooleanField()), default=False,
            choices={"True": ("Installment position", "مركز تقسيط"), "False": ("Fully paid", "مدفوعة بالكامل")}),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(SecondaryMarketListing, "status")),
        Col("completed", "Executed", "تاريخ التنفيذ", type="datetime", field="completed_at"),
        Col("time_to_deal", "Time to execution (hours)", "زمن التنفيذ (ساعات)", type="number",
            annot=hours_between("listed_at", "completed_at")),
        Col("tx", "Settlement tx", "معاملة التسوية", type="hash", field="settlement_tx_hash", default=False),
    ]
    filters = [
               Filter("plan", "Installment positions only", "مراكز التقسيط فقط", "bool",
                      apply=lambda qs, v: qs.filter(plan__isnull=not (v in (True, "true", "1")))),
        Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(SecondaryMarketListing, "status")),
        Filter("property", "Property", "العقار", "text", field="property_name"),
        Filter("completed", "Executed between", "تاريخ التنفيذ", "daterange", field="completed_at"),
    ]

    def base_queryset(self):
        return SecondaryMarketListing.objects.select_related("seller", "buyer", "plan")


@register
class LPDeals(Dataset):
    key, en, ar, module, entity = "lp_deals", "Liquidity market requests", "طلبات سوق السيولة", "M08", "lp_deal"
    date_field = "listed_at"
    party_field = "seller"
    test_field = "seller__is_test"
    default_sort = "-listed_at"
    search_fields = ("seller__email", "lp__company_name", "property_name", "settlement_tx_hash")
    columns = [
        ref_col("lp_deal"),
        Col("listed", "Requested", "تاريخ الطلب", type="datetime", field="listed_at"),
        Col("seller", "Seller", "البائع", field="seller__email", category="personal", link=("investor", "seller_id")),
        Col("lp", "Liquidity provider", "مزود السيولة", field="lp__company_name", link=("lp", "lp_id")),
        Col("property", "Property", "العقار", field="property_name", link=("property_slug", "property_id")),
        Col("units", "Units", "الوحدات", type="int", field="token_amount", agg="sum"),
        Col("unit_price", "Unit price (USD)", "سعر الوحدة (دولار)", type="money", field="unit_price"),
        Col("value", "Value (USD)", "القيمة (دولار)", type="money", field="total_value", agg="sum"),
        Col("fee", "Seller fee (USD)", "رسوم البائع (دولار)", type="money", field="platform_fee_amount", agg="sum"),
        Col("lp_share", "LP's fee share (USD)", "حصة مزود السيولة (دولار)", type="money", field="lp_fee_share_amount",
            agg="sum", default=False),
        Col("pricing", "Pricing", "التسعير", type="status", field="pricing", choices=choices_of(LPMarketListing, "pricing"),
            default=False),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(LPMarketListing, "status")),
        Col("completed", "Executed", "تاريخ التنفيذ", type="datetime", field="completed_at"),
        Col("tx", "Settlement tx", "معاملة التسوية", type="hash", field="settlement_tx_hash", default=False),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(LPMarketListing, "status")),
               Filter("completed", "Completed between", "تاريخ الإتمام بين", "daterange", field="completed_at"),
               Filter("lp", "Liquidity provider", "مزود السيولة", "choice", field="lp_id", choices=lambda: {
                   str(x.pk): (x.company_name or x.contact_name, x.company_name or x.contact_name)
                   for x in LiquidityProvider.objects.all()})]

    def base_queryset(self):
        return LPMarketListing.objects.select_related("seller", "lp")


@register
class LPTransactions(Dataset):
    key, en, ar, module, entity = "lp_transactions", "Liquidity provider account entries", "حركات حسابات مزودي السيولة", "M08", "lp_tx"
    date_field = "created_at"
    party_field = "lp__user"
    test_field = "lp__user__is_test"
    default_sort = "-created_at"
    search_fields = ("lp__company_name", "bank_reference", "crypto_tx_hash")
    columns = [
        ref_col("lp_tx"),
        Col("date", "Date", "التاريخ", type="datetime", field="created_at"),
        Col("lp", "Liquidity provider", "مزود السيولة", field="lp__company_name", link=("lp", "lp_id")),
        Col("type", "Type", "النوع", type="status", field="tx_type"),
        Col("amount", "Amount", "المبلغ", type="money", field="amount", agg="sum"),
        Col("currency", "Currency", "العملة", field="currency"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(LPTransaction, "status")),
        Col("method", "Method", "الطريقة", field="withdrawal_method"),
        Col("reference", "Bank reference", "المرجع البنكي", field="bank_reference", category="bank"),
        Col("hash", "Crypto tx", "معاملة الكريبتو", type="hash", field="crypto_tx_hash", default=False),
        Col("processed", "Executed", "تاريخ التنفيذ", type="datetime", field="processed_at"),
    ]
    filters = [Filter("type", "Type", "النوع", "multi", field="tx_type", choices=lambda: {
        s: (s.replace("_", " "), s.replace("_", " ")) for s in LPTransaction.objects.order_by().values_list("tx_type", flat=True).distinct()}),
        Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(LPTransaction, "status")),
        Filter("lp", "Liquidity provider", "مزود السيولة", "choice", field="lp_id", choices=lambda: {
            str(x.pk): (x.company_name or x.contact_name, x.company_name or x.contact_name)
            for x in LiquidityProvider.objects.all()})]

    def base_queryset(self):
        return LPTransaction.objects.select_related("lp")


@register
class LPPositions(Dataset):
    key, en, ar, module, entity = "lp_positions", "Liquidity provider positions", "مراكز مزودي السيولة", "M08", "lp_position"
    date_field = "purchase_date"
    party_field = "lp__user"
    test_field = "lp__user__is_test"
    default_sort = "-purchase_date"
    columns = [
        Col("lp", "Liquidity provider", "مزود السيولة", field="lp__company_name", link=("lp", "lp_id")),
        Col("property", "Property", "العقار", field="property_name", link=("property_slug", "property_id")),
        Col("units", "Units", "الوحدات", type="int", field="token_amount", agg="sum"),
        Col("cost", "Purchase price (USD)", "سعر الشراء (دولار)", type="money", field="purchase_price", agg="sum"),
        Col("value", "Current value (USD)", "القيمة الحالية (دولار)", type="money", field="current_value", agg="sum"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(LPHolding, "status")),
        Col("bought", "Bought", "تاريخ الشراء", type="datetime", field="purchase_date"),
        Col("sold", "Sold", "تاريخ البيع", type="datetime", field="sold_at"),
        Col("deal", "Source request", "الطلب المصدر", type="ref", value=lambda o: ref(o.listing) if o.listing_id else "", link=("lp_deal", "listing_id")),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(LPHolding, "status"))]

    def base_queryset(self):
        return LPHolding.objects.select_related("lp", "listing")


@register
class Distributions(Dataset):
    key, en, ar, module, entity = "distributions", "Distributions", "التوزيعات", "M12", "distribution"
    date_field = "pay_date"
    default_sort = "-pay_date"
    search_fields = ("property_name", "period_label")
    columns = [
        ref_col("distribution"),
        Col("property", "Property", "العقار", field="property_name", link=("property_slug", "property_id")),
        Col("period", "Period", "الفترة", field="period_label"),
        Col("type", "Cadence", "الدورية", field="dist_type"),
        Col("pool", "Amount (USD)", "المبلغ (دولار)", type="money", field="pool_amount_usd", agg="sum"),
        Col("holders", "Investors", "المستثمرون", type="int", annot=sub_count(DistributionPayout, "distribution")),
        Col("pay_date", "Pay date", "تاريخ الصرف", type="date", field="pay_date"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(Distribution, "status")),
        Col("declared_by", "Declared by", "أقرها", field="declared_by__email", category="personal", default=False),
    ]
    filters = [Filter("property", "Property", "العقار", "text", field="property_name")]

    def base_queryset(self):
        return Distribution.objects.select_related("declared_by")


@register
class DistributionPayouts(Dataset):
    key, en, ar, module, entity = "distribution_payouts", "Distribution payouts", "توزيعات المستثمرين", "M12", "payout"
    date_field = "created_at"
    party_field = "user"
    test_field = "user__is_test"
    default_sort = "-created_at"
    columns = [
        Col("investor", "Investor", "المستثمر", field="user__email", category="personal", link=("investor", "user_id")),
        Col("property", "Property", "العقار", field="distribution__property_name",
            link=("property_slug", "distribution__property_id")),
        Col("period", "Period", "الفترة", field="distribution__period_label"),
        Col("units", "Units at snapshot", "الوحدات وقت الاحتساب", type="int", field="tokens_at_snapshot"),
        Col("pct", "Share %", "النسبة %", type="percent", field="ownership_pct_at_snapshot"),
        Col("amount", "Amount (USD)", "المبلغ (دولار)", type="money", field="share_amount_usd", agg="sum"),
        Col("credited", "Credited", "تمت الإضافة", type="bool", field="credited"),
        Col("date", "Date", "التاريخ", type="datetime", field="created_at"),
    ]
    filters = [Filter("credited", "Credited to wallets", "أضيفت للمحافظ", "bool", field="credited")]

    def base_queryset(self):
        return DistributionPayout.objects.select_related("user", "distribution")


@register
class Transfers(Dataset):
    key, en, ar, module, entity = "transfers", "Transfers & gifts", "التحويلات والهدايا", "M12", "transfer"
    date_field = "created_at"
    party_field = "sender"
    test_field = "sender__is_test"
    default_sort = "-created_at"
    search_fields = ("reference", "sender__email", "recipient_email", "property_name", "tx_hash")
    columns = [
        ref_col("transfer"),
        Col("date", "Created", "تاريخ الإنشاء", type="datetime", field="created_at"),
        Col("kind", "Type", "النوع", type="status", field="kind", choices=choices_of(UnitTransfer, "kind")),
        Col("asset", "Asset", "الأصل", type="status", field="asset", choices=choices_of(UnitTransfer, "asset")),
        Col("sender", "Sender", "المرسل", field="sender__email", category="personal", link=("investor", "sender_id")),
        Col("recipient", "Recipient", "المستلم", field="recipient_email", category="personal",
            link=("investor", "recipient_id")),
        Col("property", "Property", "العقار", field="property_name", link=("property_slug", "property_slug")),
        Col("units", "Units", "الوحدات", type="int", field="units", agg="sum"),
        Col("amount", "Value (USD)", "القيمة (دولار)", type="money", field="amount", agg="sum"),
        Col("fee", "Fee (USD)", "الرسوم (دولار)", type="money", field="fee_amount", agg="sum", default=False),
        Col("deliver_on", "Delivery date", "تاريخ التسليم", type="date", field="deliver_on"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(UnitTransfer, "status")),
        Col("delivered", "Delivered", "تم التسليم", type="datetime", field="delivered_at", default=False),
        Col("tx", "Blockchain tx", "معاملة البلوكشين", type="hash", field="tx_hash", default=False),
    ]
    filters = [Filter("kind", "Type", "النوع", "multi", field="kind", choices=choices_of(UnitTransfer, "kind")),
               Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(UnitTransfer, "status"))]

    def base_queryset(self):
        return UnitTransfer.objects.select_related("sender", "recipient")


@register
class EstateClaims(Dataset):
    key, en, ar, module, entity = "estate_claims", "Inheritance claims", "مطالبات الميراث", "M12", "claim"
    date_field = "created_at"
    party_field = "holder"
    test_field = "holder__is_test"
    default_sort = "-created_at"
    columns = [
        ref_col("claim"),
        Col("holder", "Deceased holder", "الحائز المتوفى", field="holder__email", category="personal",
            link=("investor", "holder_id")),
        Col("claimant", "Claimant", "المطالب", field="claimant__email", category="personal",
            link=("investor", "claimant_id")),
        Col("certificate", "Death certificate no.", "رقم شهادة الوفاة", field="certificate_number", category="id_documents"),
        Col("date_of_death", "Date of death", "تاريخ الوفاة", type="date", field="date_of_death", category="personal"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(EstateClaim, "status")),
        Col("decided", "Decided", "تاريخ القرار", type="datetime", field="decided_at"),
        Col("date", "Submitted", "تاريخ التقديم", type="datetime", field="created_at"),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(EstateClaim, "status"))]

    def base_queryset(self):
        return EstateClaim.objects.select_related("holder", "claimant")


@register
class Beneficiaries(Dataset):
    key, en, ar, module, entity = "beneficiaries", "Beneficiaries", "المستفيدون", "M12", "beneficiary"
    date_field = "created_at"
    party_field = "holder"
    test_field = "holder__is_test"
    default_sort = "-created_at"
    columns = [
        Col("holder", "Investor", "المستثمر", field="holder__email", category="personal", link=("investor", "holder_id")),
        Col("name", "Beneficiary", "المستفيد", field="full_name", category="personal"),
        Col("email", "Email", "البريد الإلكتروني", type="email", field="email", category="personal"),
        Col("relationship", "Relationship", "صلة القرابة", field="relationship"),
        Col("percent", "Share %", "النسبة %", type="percent", field="percent"),
        Col("date", "Added", "تاريخ الإضافة", type="datetime", field="created_at"),
    ]
    filters = []

    def base_queryset(self):
        return Beneficiary.objects.select_related("holder")


@register
class FamilyAccounts(Dataset):
    key, en, ar, module, entity = "family_accounts", "Family accounts", "الحسابات العائلية", "M12", "family"
    date_field = "created_at"
    party_field = "investor"
    test_field = "investor__is_test"
    default_sort = "-created_at"
    columns = [
        Col("investor", "Investor", "المستثمر", field="investor__email", category="personal", link=("investor", "investor_id")),
        Col("member", "Member", "العضو", field="member_name", category="personal"),
        Col("member_email", "Member email", "بريد العضو", type="email", field="member_email", category="personal"),
        Col("relationship", "Relationship", "صلة القرابة", field="relationship"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(FamilyAccount, "status")),
        Col("access", "Access", "الصلاحية", type="status", field="access_level", choices=choices_of(FamilyAccount, "access_level")),
        Col("allocation", "Returns allocated %", "نسبة العوائد المخصصة %", type="percent", field="allocated_returns_percent"),
        Col("transferred", "Transferred (USD)", "المحول (دولار)", type="money", field="total_transferred", agg="sum"),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(FamilyAccount, "status"))]

    def base_queryset(self):
        return FamilyAccount.objects.select_related("investor")


@register
class Certificates(Dataset):
    key, en, ar, module, entity = "certificates", "Certificates", "الشهادات", "M11", "certificate"
    date_field = "created_at"
    party_field = "user"
    test_field = "user__is_test"
    default_sort = "-created_at"
    search_fields = ("certificate_id", "user__email", "property_name", "verification_code")
    columns = [
        Col("number", "Certificate no.", "رقم الشهادة", type="ref", field="certificate_id", link=("certificate", "pk")),
        Col("investor", "Investor", "المستثمر", field="user__email", category="personal", link=("investor", "user_id")),
        Col("property", "Property", "العقار", field="property__name", link=("property", "property_id")),
        Col("units", "Units", "الوحدات", type="int", field="units_purchased", agg="sum"),
        Col("value", "Value (USD)", "القيمة (دولار)", type="money", field="investment_amount", agg="sum"),
        Col("purchase", "Purchase", "عملية الشراء", type="ref", value=lambda o: ref(o.investment) if o.investment_id else "",
            link=("investment", "investment_id")),
        Col("transfer", "Unit transfer", "تحويل الوحدات", type="ref", value=lambda o: o.transfer.reference if o.transfer_id else "",
            link=("transfer", "transfer_id"), default=False),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(Certificate, "status")),
        Col("issued", "Issued", "تاريخ الإصدار", type="date", field="issue_date"),
        Col("final", "Final since", "نهائية منذ", type="datetime", field="finalized_at", default=False),
        Col("verification", "Verification code", "رمز التحقق", field="verification_code"),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(Certificate, "status"))]

    def base_queryset(self):
        return Certificate.objects.select_related("user", "property", "investment", "transfer")


@register
class PendingCertificates(Dataset):
    key, en, ar, module, entity = "pending_certificates", "Completed investments without a certificate", "استثمارات مكتملة بلا شهادة", "M11", "investment"
    date_field = "created_at"
    party_field = "user"
    test_field = "user__is_test"
    default_sort = "created_at"
    columns = [
        ref_col("investment"),
        Col("date", "Completed", "تاريخ الإكمال", type="datetime", field="created_at"),
        Col("investor", "Investor", "المستثمر", field="user__email", category="personal", link=("investor", "user_id")),
        Col("property", "Property", "العقار", field="property__name", link=("property", "property_id")),
        Col("units", "Units", "الوحدات", type="int", field="token_amount", agg="sum"),
        Col("value", "Value (USD)", "القيمة (دولار)", type="money", field="amount_invested", agg="sum"),
        Col("channel", "Channel", "القناة", type="status", field="payment_method"),
    ]
    filters = []

    def base_queryset(self):
        return (Investment.objects.filter(payment_status="completed", refunded_at__isnull=True)
                .annotate(_n=sub_count(Certificate, "investment")).filter(_n=0).select_related("user", "property"))


@register
class Commissions(Dataset):
    key, en, ar, module, entity = "commissions", "Commissions", "العمولات", "M06", "commission"
    date_field = "created_at"
    party_field = "broker__user"
    test_field = "broker__user__is_test"
    default_sort = "-created_at"
    search_fields = ("broker__contact_name", "broker__email", "property_name", "payout_reference")
    columns = [
        ref_col("commission"),
        Col("date", "Accrued", "تاريخ الاستحقاق", type="datetime", field="created_at"),
        Col("broker", "Broker", "الوسيط", field="broker__contact_name", category="personal", link=("broker", "broker_id")),
        Col("investor", "Referred investor", "المستثمر المحال", field="investment__user__email", category="personal",
            link=("investor", "investment__user_id")),
        Col("property", "Property", "العقار", field="property_name", link=("property_slug", "property_slug")),
        Col("basis", "Basis (USD)", "أساس الاحتساب (دولار)", type="money", field="gross", agg="sum"),
        Col("rate", "Rate %", "النسبة %", type="percent", field="rate_applied"),
        Col("commission", "Commission (USD)", "العمولة (دولار)", type="money", field="commission", agg="sum"),
        Col("currency", "Currency", "العملة", value=lambda o: "USD", default=False),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(BrokerCommission, "status")),
        Col("approved", "Approved", "تاريخ الاعتماد", type="datetime", field="approved_at", default=False),
        Col("paid_amount", "Paid (USD)", "المدفوع (دولار)", type="money", field="paid_amount", agg="sum"),
        Col("remaining", "Remaining (USD)", "المتبقي (دولار)", type="money", agg="sum",
            annot=ExpressionWrapper(F("commission") - F("paid_amount"), output_field=MONEY)),
        Col("paid_at", "Paid", "تاريخ الدفع", type="datetime", field="paid_at"),
        Col("payout", "Paid via", "طريقة الدفع", type="ref", value=lambda o: (
            o.paid_via_withdrawal.reference if o.paid_via_withdrawal_id else o.payout_reference),
            link=("withdrawal", "paid_via_withdrawal_id")),
        Col("bank", "Bank account used", "الحساب البنكي المستخدم", field="paid_via_withdrawal__destination_label",
            category="bank", default=False),
        Col("legacy", "Legacy record", "سجل قديم", type="bool", field="is_legacy", default=False),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(BrokerCommission, "status")),
               Filter("broker", "Broker", "الوسيط", "choice", field="broker_id", choices=lambda: {
                   str(b.pk): (b.contact_name, b.contact_name)
                   for b in BrokerProfile.objects.all()})]

    def base_queryset(self):
        return BrokerCommission.objects.select_related("broker", "investment__user", "paid_via_withdrawal")


@register
class Referrals(Dataset):
    key, en, ar, module, entity = "referrals", "Referrals", "الإحالات", "M06", "investor"
    id_field = "user_id"  # one row per referred investor → opens the investor profile
    date_field = "user__date_joined"
    party_field = "user"
    test_field = "user__is_test"
    default_sort = "-user__date_joined"
    search_fields = ("user__email", "full_name", "referred_by_broker__contact_name")
    columns = [
        Col("broker", "Broker", "الوسيط", field="referred_by_broker__contact_name", category="personal",
            link=("broker", "referred_by_broker_id")),
        Col("investor", "Referred investor", "المستثمر المحال", field="user__email", category="personal",
            link=("investor", "user_id")),
        Col("joined", "Registered", "تاريخ التسجيل", type="datetime", field="user__date_joined"),
        Col("kyc", "Verification", "التحقق", type="status", field="user__kyc__status"),
        Col("properties", "Properties bought", "العقارات المشتراة", type="int",
            annot=sub_count(Investment, "user", "property", on="user_id", q=PRIMARY)),
        Col("purchases", "Purchases", "عمليات الشراء", type="int", annot=sub_count(Investment, "user", on="user_id", q=PRIMARY)),
        Col("invested", "Invested (USD)", "المستثمر (دولار)", type="money", agg="sum",
            annot=sub_sum(Investment, "user", "amount_invested", on="user_id", q=PRIMARY)),
        Col("commission", "Commission (USD)", "العمولة (دولار)", type="money", agg="sum",
            annot=sub_sum(BrokerCommission, "investment__user", "commission", on="user_id")),
    ]
    filters = [Filter("broker", "Broker", "الوسيط", "choice", field="referred_by_broker_id", choices=lambda: {
        str(b.pk): (b.contact_name, b.contact_name)
        for b in BrokerProfile.objects.all()})]

    def base_queryset(self):
        return Profile.objects.filter(referred_by_broker__isnull=False).select_related("user", "user__kyc", "referred_by_broker")


@register
class BrokerLeads(Dataset):
    key, en, ar, module, entity = "broker_leads", "Broker leads", "عملاء الوسطاء المحتملون", "M06", "lead"
    date_field = "created_at"
    party_field = "broker__user"
    test_field = "broker__user__is_test"
    default_sort = "-created_at"
    columns = [
        Col("broker", "Broker", "الوسيط", field="broker__contact_name", category="personal", link=("broker", "broker_id")),
        Col("kind", "Type", "النوع", type="status", field="kind", choices=choices_of(BrokerLead, "kind")),
        Col("name", "Name", "الاسم", field="name", category="personal"),
        Col("email", "Email", "البريد الإلكتروني", type="email", field="email", category="personal"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(BrokerLead, "status")),
        Col("property", "Property", "العقار", field="property__name", link=("property", "property_id")),
        Col("date", "Created", "تاريخ الإنشاء", type="datetime", field="created_at"),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(BrokerLead, "status"))]

    def base_queryset(self):
        return BrokerLead.objects.select_related("broker", "property")


@register
class Tickets(Dataset):
    key, en, ar, module, entity = "tickets", "Support requests", "طلبات الدعم", "M12", "ticket"
    date_field = "created_at"
    party_field = "user"
    test_field = "user__is_test"
    default_sort = "-created_at"
    search_fields = ("reference", "subject", "user__email", "linked_ref")
    columns = [
        Col("reference", "Ticket", "رقم الطلب", type="ref", field="reference", link=("ticket", "pk")),
        Col("date", "Opened", "تاريخ الفتح", type="datetime", field="created_at"),
        Col("requester", "Requester", "مقدم الطلب", field="user__email", category="personal", link=("investor", "user_id")),
        Col("subject", "Subject", "الموضوع", field="subject"),
        Col("category", "Category", "التصنيف", type="status", field="category", choices=choices_of(SupportTicket, "category")),
        Col("priority", "Priority", "الأولوية", type="status", field="priority", choices=choices_of(SupportTicket, "priority")),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(SupportTicket, "status")),
        Col("assignee", "Owner", "المسؤول", field="assignee__email"),
        Col("first_response", "First response", "أول رد", type="datetime", field="first_response_at", default=False),
        Col("closed", "Closed", "تاريخ الإغلاق", type="datetime", field="closed_at"),
        Col("handling_hours", "Handling time (hours)", "زمن المعالجة (ساعات)", type="number",
            annot=hours_between("created_at", Coalesce(F("closed_at"), Now())),
            description_en="From the request to its close (still open: until now).",
            description_ar="من تقديم الطلب حتى إغلاقه (المفتوح: حتى الآن)."),
        Col("linked", "Linked record", "السجل المرتبط", type="ref", field="linked_ref"),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(SupportTicket, "status")),
               Filter("open", "Open requests", "الطلبات المفتوحة", "bool", apply=lambda qs, v: qs.filter(
                   status__in=("open", "pending")) if v in (True, "true", "1") else qs),
               Filter("category", "Category", "التصنيف", "multi", field="category", choices=choices_of(SupportTicket, "category")),
               Filter("assignee", "Unassigned", "بدون مسؤول", "bool",
                      apply=lambda qs, v: qs.filter(assignee__isnull=True) if v in (True, "true", "1") else qs)]

    def base_queryset(self):
        return SupportTicket.objects.select_related("user", "assignee")

