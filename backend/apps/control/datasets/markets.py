"""Secondary market, liquidity market, distributions, transfers, family, certificates, brokers'
referrals & commissions, support (M06, M07, M08, M11, M12)."""
from __future__ import annotations

from django.db.models import (BooleanField, Case, CharField, DateField, DateTimeField, DecimalField, Exists, ExpressionWrapper, F, Func, IntegerField,
                              OuterRef, Q, Subquery, Value, When)
from django.db.models.functions import Cast, Coalesce, Now, NullIf, Round
from django.utils import timezone

from apps.broker.models import BrokerCommission, BrokerLead, BrokerProfile
from apps.control.refs import ref, ref_for
from apps.certificates.models import Certificate
from apps.core.models import Profile
from apps.distributions.models import Distribution, DistributionPayout
from apps.family.models import FamilyAccount, FamilyAccrual
from apps.investments.models import Investment
from apps.lp.models import LiquidityProvider, LPHolding, LPMarketListing, LPTransaction
from apps.properties.models import Property
from apps.secondary_market.models import SecondaryMarketListing
from apps.support.models import SupportTicket
from apps.transfers.models import Beneficiary, BeneficiaryDocument, EstateClaim, UnitTransfer

from .base import Col, Dataset, Filter, register
from .helpers import (PURCHASE_CHANNELS, bool_choices, choices_of, hours_between, lp_name, property_names, ref_col, sub_count,
                      sub_sum)
from .parties import (_HELD_VALUE, KYC_CHOICES, LP_HOLDING_OPEN, PRIMARY, SOLD, _invested_names, _names_ar,
                      lp_tx_test_source, offering_purchase)

MONEY = DecimalField(max_digits=20, decimal_places=2)


def _test_slugs():
    """Test properties, as the liquidity market references them (by slug)."""
    return Property.objects.filter(is_test=True).values("slug")


def _lp_label(v):
    lp = LiquidityProvider.objects.filter(pk=v).first()
    if lp is None:
        return ""
    name = lp.company_name or ref(lp)
    return (name, name)


def _lp_open_filter(qs, v):
    """A pending request: listed and still valid, waiting for a provider to buy (the platform never holds a
    request half-way — a provider's purchase completes it in one step)."""
    cond = Q(status__in=["listed", "pending"]) & (Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()))
    return qs.filter(cond) if v in (True, "true", "1") else qs.exclude(cond)


def _lp_closed_filter(qs, v):
    """Closed without a sale: cancelled, expired — or listed but past its validity, not yet closed by the
    clean-up (close_stale_lp_requests)."""
    cond = Q(status__in=["cancelled", "expired"]) | (Q(status__in=["listed", "pending"]) & Q(expires_at__lte=timezone.now()))
    return qs.filter(cond) if v in (True, "true", "1") else qs.exclude(cond)


LP_TX_TYPES = {"deposit": ("Deposit", "إيداع"), "withdrawal": ("Withdrawal", "سحب"),
               "purchase": ("Purchase", "شراء"), "sale": ("Sale", "بيع"),
               "earning": ("Earnings", "أرباح"), "earnings": ("Earnings", "أرباح"),
               "fee_share": ("Fee share", "حصة الرسوم")}
# An open position is worth its units at today's unit price; a sold one what it sold for (apps/lp/accounting.value_now).
_PRICE_NOW = Subquery(Property.objects.filter(slug=OuterRef("property_id")).values("token_price")[:1])
# Part of an installment plan: the installments the provider took over with these units (the request's share,
# in proportion to the units still in this position).
LP_TAKEN_OVER = Case(
    When(listing__isnull=False, listing__token_amount__gt=0, then=Round(ExpressionWrapper(
        Coalesce(F("listing__assumed_principal"), Value(0, output_field=MONEY)) * F("token_amount")
        / F("listing__token_amount"), output_field=MONEY), 2)),
    default=Value(0, output_field=MONEY), output_field=MONEY)
LP_POSITION_VALUE = Case(
    When(status="sold", then=F("current_value")),
    default=Coalesce(ExpressionWrapper(F("token_amount") * _PRICE_NOW, output_field=MONEY), F("current_value")),
    output_field=MONEY)


def _seller_units_now():
    """D14 / E7: units of the deal's property the seller still holds today."""
    from django.db.models import OuterRef

    from apps.wallets.models import OwnershipToken

    return sub_sum(OwnershipToken, "wallet__user", "token_amount", on="seller_id", status="active",
                   property_id=OuterRef("property_id"), out=IntegerField())


def _partial(qs, v):
    """E7: a partial exit — the seller sold some units of the property and kept others (they still
    hold units of it today), or sold part of an installment plan."""
    yes = v in (True, "true", "1")
    # D14: the units the seller held right after the sale (recorded since then); a sale settled
    # before that was recorded falls back to what the seller holds today.
    cond = Q(seller_units_after__gt=0) | Q(seller_units_after__isnull=True, _a_seller_units_now__gt=0)
    if hasattr(qs.model, "plan_part"):
        cond |= Q(plan_part=True)
    return qs.filter(cond) if yes else qs.exclude(cond)


SELLER_UNITS_NOW = dict(
    description_en="Units of this property the seller still holds today (not a figure frozen at the sale).",
    description_ar="وحدات هذا العقار التي ما زال البائع يملكها اليوم (وليست رقماً مثبتاً وقت البيع).")


SELLER_UNITS_AFTER = dict(
    description_en="Units of this property the seller still held right after this sale settled (recorded at "
                   "settlement; blank for sales settled before it was recorded — see the seller's units now).",
    description_ar="وحدات هذا العقار التي بقيت مع البائع مباشرة بعد تسوية هذا البيع (تُسجَّل عند التسوية؛ فارغة "
                   "للمبيعات التي سُوّيت قبل بدء تسجيلها — انظر وحدات البائع الآن).")
OFFERED_UNITS = dict(
    description_en="The units first offered on the listing (a part of a plan: the units still offered just before "
                   "that part was sold; blank where that was not recorded).",
    description_ar="الوحدات المعروضة أصلاً في العرض (جزء من خطة: الوحدات التي كانت معروضة قبل بيع ذلك الجزء "
                   "مباشرة؛ فارغة حيث لم يُسجَّل ذلك).")


_BUYER_FEE = Case(When(fee_payer__in=["buyer", "both"], then=F("platform_fee_amount")), default=Value(0),
                  output_field=MONEY)
_SELLER_FEE = Case(When(fee_payer="seller", then=F("platform_fee_amount")), default=F("seller_fee_amount"),
                   output_field=MONEY)


@register
class SecondaryDeals(Dataset):
    key, en, ar, module, entity = "secondary_deals", "Secondary market offers & deals", "عروض وصفقات السوق الثانوي", "M07", "secondary_deal"
    date_field = "listed_at"
    party_field = ("seller", "buyer")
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
        # D20 (client definition): a deal's value is the full value of its units (units × price) —
        # for an installment position too — and the cash the seller receives is shown beside it.
        Col("value", "Value (USD)", "القيمة (دولار)", type="money", agg="sum",
            annot=ExpressionWrapper(F("token_amount") * F("unit_price"), output_field=MONEY),
            description_en="Full value of the units (units × price). For an installment position it includes the "
                           "installments the buyer takes over; the seller's cash is in 'Paid to the seller'.",
            description_ar="القيمة الكاملة للوحدات (الوحدات × السعر). لمركز التقسيط تشمل الأقساط التي يتحملها "
                           "المشتري؛ ونقد البائع في عمود «المدفوع للبائع»."),
        Col("seller_cash", "Paid to the seller (USD)", "المدفوع للبائع (دولار)", type="money", field="total_value",
            agg="sum", description_en="Cash the buyer pays for the units, before fees (an installment position: the "
                                      "value less the installments taken over).",
            description_ar="النقد الذي يدفعه المشتري مقابل الوحدات قبل الرسوم (مركز التقسيط: القيمة ناقص الأقساط "
                           "المنتقلة)."),
        Col("assumed", "Installments taken over (USD)", "الأقساط المنتقلة (دولار)", type="money", agg="sum",
            default=False, annot=ExpressionWrapper(F("token_amount") * F("unit_price") - F("total_value"), output_field=MONEY)),
        # D15: who carried the fee follows the deal's fee_payer (older listings: the seller paid it,
        # recorded in platform_fee_amount) — exactly the model's own buyer_fee rule.
        Col("buyer_fee", "Buyer fee (USD)", "رسوم المشتري (دولار)", type="money", agg="sum", annot=_BUYER_FEE),
        # shown by default: most deals carry the seller's fee only, so the buyer's alone would hide them
        Col("seller_fee", "Seller fee (USD)", "رسوم البائع (دولار)", type="money", agg="sum", annot=_SELLER_FEE),
        Col("fees", "Fees (USD)", "الرسوم (دولار)", type="money", agg="sum", default=False,
            annot=ExpressionWrapper(_BUYER_FEE + _SELLER_FEE, output_field=MONEY),
            description_en="All the fees charged on the deal: the buyer's and the seller's.",
            description_ar="كل الرسوم المحصلة على الصفقة: رسوم المشتري ورسوم البائع."),
        Col("fee_payer", "Fee paid by", "الرسوم على", type="status", field="fee_payer", default=False,
            choices=choices_of(SecondaryMarketListing, "fee_payer")),
        Col("lp_share", "LP's fee share (USD)", "حصة مزود السيولة (دولار)", type="money", field="lp_fee_share_amount",
            default=False),
        Col("seller_net", "Seller receives (USD)", "صافي البائع (دولار)", type="money", field="net_amount", default=False),
        Col("age_days", "Days on offer", "أيام العرض", type="int", default=False,
            annot=Func(Cast(Coalesce(F("completed_at"), Now()), DateField()), Cast(F("listed_at"), DateField()),
                       template="(%(expressions)s)", arg_joiner=" - ", output_field=IntegerField()),
            description_en="Days from listing to completion (still open: until today).",
            description_ar="الأيام من العرض حتى الإتمام (المفتوح: حتى اليوم)."),
        Col("seller_units_now", "Seller's units now", "وحدات البائع الآن", type="int", default=False,
            annot=_seller_units_now(), **SELLER_UNITS_NOW),
        Col("seller_units_after", "Seller's units after the sale", "وحدات البائع بعد البيع", type="int", default=False,
            field="seller_units_after", **SELLER_UNITS_AFTER),
        Col("offered_units", "Units first offered", "الوحدات المعروضة أصلاً", type="int", default=False,
            field="offered_units", **OFFERED_UNITS),
        Col("paid_principal", "Seller paid (USD)", "سدّده البائع (دولار)", type="money",
            field="paid_principal", agg="sum", default=False,
            description_en="Installment plan: the principal the seller had already paid.",
            description_ar="خطة التقسيط: الأصل الذي سدّده البائع بالفعل."),
        Col("assumed_principal", "Buyer takes over (USD)", "يتحمله المشتري (دولار)",
            type="money", field="assumed_principal", agg="sum", default=False,
            description_en="Installment plan: the unpaid principal the buyer takes over.",
            description_ar="خطة التقسيط: الأصل غير المسدد الذي ينتقل إلى المشتري."),
        Col("plan_part", "Part of a plan", "جزء من خطة", type="bool", field="plan_part", default=False),
        Col("plan_ref", "Installment plan", "خطة التقسيط", type="ref", default=False, link=("plan", "plan_id"),
            value=lambda o: ref(o.plan) if o.plan_id else ""),
        Col("plan", "Installment position", "مركز تقسيط", type="bool", annot=ExpressionWrapper(
            Q(plan__isnull=False), output_field=BooleanField()), default=False,
            choices=bool_choices(("Installment position", "مركز تقسيط"), ("Fully paid", "مدفوعة بالكامل"))),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(SecondaryMarketListing, "status")),
        Col("completed", "Executed", "تاريخ التنفيذ", type="datetime", field="completed_at"),
        Col("time_to_deal", "Time to execution (hours)", "زمن التنفيذ (ساعات)", type="number",
            annot=hours_between("listed_at", "completed_at")),
        Col("tx", "Settlement tx", "معاملة التسوية", type="hash", field="settlement_tx_hash", default=False),
    ]
    filters = [
               Filter("plan", "Installment positions only", "مراكز التقسيط فقط", "bool",
                      apply=lambda qs, v: qs.filter(plan__isnull=not (v in (True, "true", "1")))),
               Filter("partial", "Partial exits", "الخروج الجزئي", "bool", apply=_partial),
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
    # one rule across the liquidity market: a test seller, a test provider or a test property is test data
    test_field = staticmethod(lambda: Q(seller__is_test=True) | Q(lp__user__is_test=True)
                              | Q(property_id__in=_test_slugs()))
    default_sort = "-listed_at"
    search_fields = ("seller__email", "lp__company_name", "property_name", "settlement_tx_hash")
    pin_labels = {"lp_id": ("Liquidity provider", "مزود السيولة", lambda v: _lp_label(v))}
    columns = [
        ref_col("lp_deal"),
        Col("listed", "Requested", "تاريخ الطلب", type="datetime", field="listed_at"),
        Col("seller", "Seller", "البائع", field="seller__email", category="personal", link=("investor", "seller_id")),
        Col("lp", "Liquidity provider", "مزود السيولة", annot=lp_name("lp__"), link=("lp", "lp_id")),
        Col("property", "Property", "العقار", field="property_name", link=("property_slug", "property_id")),
        Col("units", "Units", "الوحدات", type="int", field="token_amount", agg="sum"),
        Col("unit_price", "Unit price (USD)", "سعر الوحدة (دولار)", type="money", field="unit_price"),
        # D20, as on the secondary market: the full value of the units; the cash beside it
        Col("value", "Value (USD)", "القيمة (دولار)", type="money", agg="sum",
            annot=ExpressionWrapper(F("token_amount") * F("unit_price"), output_field=MONEY),
            description_en="Full value of the units (units × price). For a part of an installment plan it includes the "
                           "installments the provider takes over; the cash is in 'Paid for the units'.",
            description_ar="القيمة الكاملة للوحدات (الوحدات × السعر). لجزء من خطة تقسيط تشمل الأقساط التي يتحملها "
                           "المزود؛ والنقد في عمود «المدفوع مقابل الوحدات»."),
        Col("cash", "Paid for the units (USD)", "المدفوع مقابل الوحدات (دولار)", type="money", field="total_value",
            agg="sum", description_en="Cash the provider pays for the units, before the seller's fee.",
            description_ar="النقد الذي يدفعه المزود مقابل الوحدات قبل رسوم البائع."),
        Col("assumed", "Installments taken over (USD)", "الأقساط المنتقلة (دولار)", type="money", agg="sum",
            default=False, field="assumed_principal"),
        Col("fee", "Seller fee (USD)", "رسوم البائع (دولار)", type="money", field="platform_fee_amount", agg="sum"),
        Col("lp_share", "Of which the provider's share (USD)", "منها حصة المزود (دولار)", type="money",
            field="lp_fee_share_amount", agg="sum",
            description_en="The part of the seller's fee paid to the provider that bought.",
            description_ar="الجزء من رسوم البائع الذي يُدفع للمزود المشتري."),
        Col("platform_fee", "Of which the platform's (USD)", "منها للمنصة (دولار)", type="money", agg="sum", default=False,
            annot=ExpressionWrapper(F("platform_fee_amount") - F("lp_fee_share_amount"), output_field=MONEY)),
        Col("net", "Paid to the seller (USD)", "المدفوع للبائع (دولار)", type="money", field="net_amount", agg="sum",
            default=False),
        Col("pricing", "Pricing", "التسعير", type="status", field="pricing", choices=choices_of(LPMarketListing, "pricing"),
            default=False),
        Col("seller_units_now", "Seller's units now", "وحدات البائع الآن", type="int", default=False,
            annot=_seller_units_now(), **SELLER_UNITS_NOW),
        Col("seller_units_after", "Seller's units after the sale", "وحدات البائع بعد البيع", type="int", default=False,
            field="seller_units_after", **SELLER_UNITS_AFTER),
        Col("offered_units", "Units first offered", "الوحدات المعروضة أصلاً", type="int", default=False,
            field="offered_units", **OFFERED_UNITS),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(LPMarketListing, "status")),
        Col("expires", "Offer valid until", "صلاحية العرض حتى", type="datetime", field="expires_at", default=False),
        Col("completed", "Executed", "تاريخ التنفيذ", type="datetime", field="completed_at"),
        Col("time_to_deal", "Time to execution (hours)", "زمن التنفيذ (ساعات)", type="number", agg="avg",
            default=False, annot=hours_between("listed_at", "completed_at"),
            description_en="Hours from the request to its execution by a provider.",
            description_ar="الساعات من تقديم الطلب حتى تنفيذه من مزود."),
        Col("tx", "Settlement tx", "معاملة التسوية", type="hash", field="settlement_tx_hash", default=False),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(LPMarketListing, "status")),
               Filter("open", "Pending — waiting for a provider", "معلقة — بانتظار مزود", "bool", apply=_lp_open_filter),
               Filter("closed", "Closed without a sale (cancelled, expired or lapsed)",
                      "مغلقة دون بيع (ملغاة أو منتهية أو انقضت صلاحيتها)", "bool", apply=_lp_closed_filter),
               Filter("completed", "Completed between", "تاريخ الإتمام بين", "daterange", field="completed_at"),
               Filter("partial", "Partial exits", "الخروج الجزئي", "bool", apply=_partial),
               Filter("lp", "Liquidity provider", "مزود السيولة", "choice", field="lp_id", choices=lambda: {
                   str(x.pk): (x.company_name or x.contact_name, x.company_name or x.contact_name)
                   for x in LiquidityProvider.objects.all()})]

    def base_queryset(self):
        return LPMarketListing.objects.select_related("seller", "lp")


# A broker's referral: a client invited, or a property brought for listing — and the owner's authorization of it
LEAD_KINDS = {"client": ("Client", "عميل"), "property": ("Property", "عقار")}
LEAD_AUTHORIZATION = {"none": ("Not yet", "لم يُطلب بعد"), "requested": ("Sent to the owner", "أُرسل إلى المالك"),
                      "uploaded": ("Signed authorization uploaded", "رُفع التفويض الموقّع"),
                      "confirmed": ("Confirmed by the owner", "أكّده المالك")}
# Entries that take money out of a provider's account (everything else adds to it).
LP_OUT = ["withdrawal", "purchase"]
# The entries a provider's balance is made of: the completed ones, and a withdrawal that took the money when it
# was requested and is not paid out yet (a failed one gave it back).
LP_COUNTED = Q(status="completed") | Q(tx_type="withdrawal", balance_debited=True, status__in=["pending", "processing"])
# What produced an entry → the profile it opens
LP_SOURCE_ENTITY = {"lp.lpmarketlisting": "lp_deal", "secondary_market.secondarymarketlisting": "secondary_deal",
                    "wallets.deposit": "deposit", "distributions.distribution": "distribution"}


@register
class LPTransactions(Dataset):
    key, en, ar, module, entity = "lp_transactions", "Liquidity provider account entries", "حركات حسابات مزودي السيولة", "M08", "lp_tx"
    date_field = "created_at"
    party_field = "lp__user"
    # a test provider's entries, and those produced by a test deal (the deal's own rule)
    test_field = staticmethod(lambda: Q(lp__user__is_test=True) | lp_tx_test_source())
    default_sort = "-created_at"
    search_fields = ("lp__company_name", "bank_reference", "crypto_tx_hash")
    pin_labels = {"lp_id": ("Liquidity provider", "مزود السيولة", lambda v: _lp_label(v))}
    columns = [
        ref_col("lp_tx"),
        Col("date", "Date", "التاريخ", type="datetime", field="created_at"),
        Col("lp", "Liquidity provider", "مزود السيولة", annot=lp_name("lp__"), link=("lp", "lp_id")),
        Col("type", "Type", "النوع", type="status", field="tx_type", choices=LP_TX_TYPES),
        # D6: money in and money out are never added together — each has its own total, and the
        # net is in minus out.
        Col("direction", "Direction", "الاتجاه", type="status", annot=Case(
            When(tx_type__in=LP_OUT, then=Value("out")), default=Value("in"), output_field=CharField()),
            choices={"in": ("Money in", "وارد"), "out": ("Money out", "صادر")}),
        Col("amount", "Amount", "المبلغ", type="money", field="amount"),
        # Only the entries the balance is made of (LP_COUNTED): a pending or failed deposit and a failed
        # withdrawal moved nothing, so money in less money out over a provider is its balance.
        Col("money_in", "Money in (USD)", "الوارد (دولار)", type="money", agg="sum", annot=Case(
            When(LP_COUNTED & ~Q(tx_type__in=LP_OUT), then=F("amount")), default=Value(0), output_field=MONEY)),
        Col("money_out", "Money out (USD)", "الصادر (دولار)", type="money", agg="sum", annot=Case(
            When(LP_COUNTED & Q(tx_type__in=LP_OUT), then=F("amount")), default=Value(0), output_field=MONEY)),
        Col("net", "Net (USD)", "الصافي (دولار)", type="money", agg="sum", default=False, annot=Case(
            When(LP_COUNTED & Q(tx_type__in=LP_OUT), then=-F("amount")), When(LP_COUNTED, then=F("amount")),
            default=Value(0), output_field=MONEY),
            description_en="Money in less money out.", description_ar="الوارد ناقص الصادر."),
        Col("currency", "Currency", "العملة", field="currency"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(LPTransaction, "status")),
        # C4: the record behind each entry — the deal of a purchase, sale, profit or fee share, the deposit of a
        # top-up, the distribution of a rental return
        Col("source", "Source record", "السجل المصدر", type="ref",
            value=lambda o: ref_for(o.source_type, o.source_id) if o.source_type and o.source_id else "",
            link=(lambda o: LP_SOURCE_ENTITY.get(o.source_type), "source_id"),
            description_en="The deal, deposit or distribution that produced the entry (a withdrawal is its own record).",
            description_ar="الصفقة أو الإيداع أو التوزيع الذي أنشأ القيد (السحب سجلٌّ قائم بذاته)."),
        Col("method", "Method", "الطريقة", field="withdrawal_method"),
        Col("destination", "Account used", "الحساب المستخدم", field="destination_label", category="bank",
            default=False),
        Col("reference", "Payment reference", "مرجع الدفع", category="bank",
            annot=Coalesce(NullIf(F("bank_reference"), Value("")), NullIf(F("crypto_tx_hash"), Value("")), Value(""),
                           output_field=CharField()),
            description_en="The bank transfer reference, or the crypto transaction of a crypto payout.",
            description_ar="مرجع التحويل البنكي، أو معاملة الكريبتو للسحب بالكريبتو."),
        Col("hash", "Crypto tx", "معاملة الكريبتو", type="hash", field="crypto_tx_hash", default=False),
        Col("processed", "Executed", "تاريخ التنفيذ", type="datetime", field="processed_at"),
        Col("notes", "Description", "الوصف", field="notes", default=False),
    ]
    filters = [Filter("type", "Type", "النوع", "multi", field="tx_type", choices=lambda: {
        s: LP_TX_TYPES.get(s, (s.replace("_", " "), s.replace("_", " ")))
        for s in LPTransaction.objects.order_by().values_list("tx_type", flat=True).distinct()}),
        Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(LPTransaction, "status")),
        Filter("counted", "In the balance (completed, or a withdrawal holding the money)",
               "ضمن الرصيد (مكتملة، أو سحب يحجز المبلغ)", "bool",
               apply=lambda qs, v: qs.filter(LP_COUNTED) if v in (True, "true", "1") else qs.exclude(LP_COUNTED)),
        # D8: a withdrawal that took the money from the balance at request and is not paid yet.
        Filter("method", "Withdrawal method", "طريقة السحب", "multi", field="withdrawal_method",
               choices={"bank": ("Bank transfer", "تحويل بنكي"), "crypto": ("Crypto", "عملات رقمية")}),
        Filter("processed", "Executed between", "تاريخ التنفيذ بين", "daterange", field="processed_at"),
        Filter("held", "Withdrawal holding money (not paid yet)", "سحب يحجز المبلغ (لم يُدفع بعد)", "bool",
               apply=lambda qs, v: qs.filter(tx_type="withdrawal", balance_debited=True,
                                             status__in=["pending", "processing"]) if v in (True, "true", "1") else qs),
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
    test_field = staticmethod(lambda: Q(lp__user__is_test=True) | Q(property_id__in=_test_slugs()))
    default_sort = "-purchase_date"
    pin_labels = {"lp_id": ("Liquidity provider", "مزود السيولة", lambda v: _lp_label(v))}
    columns = [
        Col("lp", "Liquidity provider", "مزود السيولة", annot=lp_name("lp__"), link=("lp", "lp_id")),
        Col("property", "Property", "العقار", field="property_name", link=("property_slug", "property_id")),
        Col("units", "Units", "الوحدات", type="int", field="token_amount", agg="sum"),
        Col("cost", "Purchase price (USD)", "سعر الشراء (دولار)", type="money", field="purchase_price", agg="sum",
            description_en="Cash paid for the units.", description_ar="النقد المدفوع مقابل الوحدات."),
        Col("taken_over", "Installments taken over (USD)", "الأقساط المنتقلة (دولار)", type="money", agg="sum",
            annot=LP_TAKEN_OVER, default=False,
            description_en="For part of an installment plan: the installments the provider took over with the units.",
            description_ar="لجزء من خطة تقسيط: الأقساط التي تحملها المزود مع الوحدات."),
        Col("value", "Value now (USD)", "القيمة الآن (دولار)", type="money", agg="sum", annot=LP_POSITION_VALUE,
            description_en="An open position: its units at today's unit price. A sold one: what it sold for.",
            description_ar="المركز المفتوح: وحداته بسعر الوحدة اليوم. المركز المباع: ما بيع به."),
        Col("gain", "Gain / loss (USD)", "الربح / الخسارة (دولار)", type="money", agg="sum", default=False,
            annot=Case(
                # sold units of a plan: the sale value is the cash only — the next buyer took over what was still
                # owed, which is not recorded on the position — so no gain is stated rather than a wrong one
                When(Q(status="sold") & Q(listing__assumed_principal__gt=0), then=Value(None, output_field=MONEY)),
                default=ExpressionWrapper(LP_POSITION_VALUE - F("purchase_price") - LP_TAKEN_OVER, output_field=MONEY),
                output_field=MONEY),
            description_en="Value now (or sale value) less what the units cost: the cash paid and, for part of an "
                           "installment plan, the installments taken over. Not stated for sold units of a plan.",
            description_ar="القيمة الآن (أو قيمة البيع) ناقص تكلفة الوحدات: النقد المدفوع، ولجزء من خطة تقسيط الأقساط "
                           "المنتقلة. لا يُذكر للوحدات المباعة من خطة."),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(LPHolding, "status")),
        Col("bought", "Bought", "تاريخ الشراء", type="datetime", field="purchase_date"),
        Col("sold", "Sold", "تاريخ البيع", type="datetime", field="sold_at"),
        Col("deal", "Source request", "الطلب المصدر", type="ref", value=lambda o: ref(o.listing) if o.listing_id else "", link=("lp_deal", "listing_id")),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(LPHolding, "status")),
               Filter("open", "Open positions (held or offered)", "المراكز المفتوحة (محتفظ بها أو معروضة)", "bool",
                      apply=lambda qs, v: qs.filter(status__in=LP_HOLDING_OPEN) if v in (True, "true", "1")
                      else qs.exclude(status__in=LP_HOLDING_OPEN))]

    def base_queryset(self):
        return LPHolding.objects.select_related("lp", "listing")


def _slug_choices():
    return {p.slug: (p.name, p.name_ar or p.name) for p in Property.objects.only("slug", "name", "name_ar")}


# the cadences staff can declare (distributions admin) — older free text shows as written
DIST_TYPES = {"monthly": ("Monthly", "شهرية"), "quarterly": ("Quarterly", "ربع سنوية"),
              "semi-annual": ("Semi-annual", "نصف سنوية"), "annual": ("Annual", "سنوية"),
              "special": ("Special / one-off", "استثنائية / لمرة واحدة")}
# M12: a transfer that did not go out returned its units or amount to the sender
TRANSFER_STATUS = {**choices_of(UnitTransfer, "status"),
                   "cancelled": ("Cancelled — returned", "ملغى — أُعيد للمرسل"),
                   "expired": ("Expired — returned", "منتهي — أُعيد للمرسل"),
                   "failed": ("Failed — returned", "فشل — أُعيد للمرسل")}
CLAIM_STATUS = {**choices_of(EstateClaim, "status"),
                "approved": ("Approved — estate distributed", "معتمدة — وُزّعت التركة")}


@register
class Distributions(Dataset):
    key, en, ar, module, entity = "distributions", "Distributions", "التوزيعات", "M12", "distribution"
    date_field = "pay_date"
    # B6: a distribution of a test property is test data (the property is referenced by slug)
    test_field = staticmethod(lambda: Q(property_id__in=Property.objects.filter(is_test=True).values("slug")))
    default_sort = "-pay_date"
    search_fields = ("property_name", "period_label")
    pin_labels = {"property_id": ("Property", "العقار", lambda v: property_names(slug=v))}
    columns = [
        ref_col("distribution"),
        Col("property", "Property", "العقار", field="property_name", link=("property_slug", "property_id")),
        Col("period", "Period", "الفترة", field="period_label"),
        Col("type", "Cadence", "الدورية", type="status", field="dist_type", choices=DIST_TYPES),
        Col("pool", "Amount (USD)", "المبلغ (دولار)", type="money", field="pool_amount_usd", agg="sum"),
        Col("holders", "Investors", "المستثمرون", type="int",
            annot=sub_count(DistributionPayout, "distribution", user__is_test=False),
            description_en="Investors paid (test accounts left out).",
            description_ar="المستثمرون الذين صُرف لهم (دون حسابات الاختبار)."),
        Col("pay_date", "Pay date", "تاريخ الصرف", type="date", field="pay_date"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(Distribution, "status")),
        Col("declared_by", "Declared by", "أقرها", field="declared_by__email", category="personal", default=False),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(Distribution, "status")),
               Filter("property", "Property", "العقار", "choice", field="property_id", choices=_slug_choices),
               Filter("type", "Cadence", "الدورية", "multi", field="dist_type", choices=DIST_TYPES)]

    def base_queryset(self):
        return Distribution.objects.select_related("declared_by")


@register
class DistributionPayouts(Dataset):
    key, en, ar, module, entity = "distribution_payouts", "Distribution payouts", "توزيعات المستثمرين", "M12", "payout"
    date_field = "created_at"
    party_field = "user"
    # a payout is test data when its investor or its distribution's property is (as the distributions list)
    test_field = staticmethod(lambda: Q(user__is_test=True)
                              | Q(distribution__property_id__in=Property.objects.filter(is_test=True).values("slug")))
    default_sort = "-created_at"
    search_fields = ("user__email", "distribution__property_name", "distribution__period_label")
    columns = [
        ref_col("payout"),
        Col("investor", "Investor", "المستثمر", field="user__email", category="personal", link=("investor", "user_id")),
        Col("distribution", "Distribution", "التوزيع", type="ref", value=lambda o: ref(o.distribution),
            link=("distribution", "distribution_id")),
        Col("property", "Property", "العقار", field="distribution__property_name",
            link=("property_slug", "distribution__property_id")),
        Col("period", "Period", "الفترة", field="distribution__period_label"),
        Col("units", "Units at snapshot", "الوحدات وقت الاحتساب", type="int", field="tokens_at_snapshot"),
        Col("pct", "Share %", "النسبة %", type="percent", field="ownership_pct_at_snapshot"),
        Col("amount", "Amount (USD)", "المبلغ (دولار)", type="money", field="share_amount_usd", agg="sum"),
        Col("credited", "Credited", "تمت الإضافة", type="bool", field="credited"),
        Col("date", "Date", "التاريخ", type="datetime", field="created_at"),
    ]
    filters = [Filter("credited", "Credited to wallets", "أضيفت للمحافظ", "bool", field="credited"),
               Filter("property", "Property", "العقار", "choice", field="distribution__property_id",
                      choices=_slug_choices)]

    def base_queryset(self):
        return DistributionPayout.objects.select_related("user", "distribution")


@register
class Transfers(Dataset):
    key, en, ar, module, entity = "transfers", "Transfers & gifts", "التحويلات والهدايا", "M12", "transfer"
    date_field = "created_at"
    party_field = ("sender", "recipient")
    # test data: from or to a test account, or units of a test property
    test_field = staticmethod(lambda: Q(sender__is_test=True) | Q(recipient__is_test=True)
                              | Q(property_slug__in=Property.objects.filter(is_test=True).values("slug")))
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
        Col("recipient_name", "Recipient name", "اسم المستلم", field="recipient_name", category="personal",
            default=False),
        Col("property", "Property", "العقار", field="property_name", link=("property_slug", "property_slug")),
        Col("units", "Units", "الوحدات", type="int", field="units", agg="sum"),
        Col("amount", "Value (USD)", "القيمة (دولار)", type="money", field="amount", agg="sum"),
        Col("fee", "Fee (USD)", "الرسوم (دولار)", type="money", field="fee_amount", agg="sum", default=False),
        Col("deliver_on", "Delivery date", "تاريخ التسليم", type="date", field="deliver_on"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=TRANSFER_STATUS),
        Col("delivered", "Delivered", "تم التسليم", type="datetime", field="delivered_at", default=False),
        Col("expires", "Recipient must accept by", "آخر موعد لقبول المستلم", type="datetime", field="expires_at",
            default=False),
        Col("closed_reason", "Why it was returned", "سبب الإرجاع", field="closed_reason", default=False),
        Col("plan", "Installment plan", "خطة التقسيط", type="ref", default=False,
            value=lambda o: ref(o.plan) if o.plan_id else None, link=("plan", "plan_id")),
        Col("family", "Family account", "الحساب العائلي", type="ref", default=False,
            value=lambda o: ref(o.family_account) if o.family_account_id else None, link=("family", "family_account_id")),
        Col("claim", "Inheritance claim", "مطالبة الميراث", type="ref", default=False,
            value=lambda o: ref(o.estate_claim) if o.estate_claim_id else None, link=("claim", "estate_claim_id")),
        Col("tx", "Blockchain tx", "معاملة البلوكشين", type="hash", field="tx_hash", default=False),
    ]
    filters = [Filter("kind", "Type", "النوع", "multi", field="kind", choices=choices_of(UnitTransfer, "kind")),
               Filter("asset", "Asset", "الأصل", "multi", field="asset", choices=choices_of(UnitTransfer, "asset")),
               Filter("status", "Status", "الحالة", "multi", field="status", choices=TRANSFER_STATUS),
               Filter("property", "Property", "العقار", "choice", field="property_slug", choices=_slug_choices)]

    def base_queryset(self):
        return UnitTransfer.objects.select_related("sender", "recipient", "plan", "family_account", "estate_claim")


@register
class EstateClaims(Dataset):
    key, en, ar, module, entity = "estate_claims", "Inheritance claims", "مطالبات الميراث", "M12", "claim"
    date_field = "created_at"
    party_field = ("holder", "claimant")
    test_field = "holder__is_test"
    default_sort = "-created_at"
    search_fields = ("holder__email", "claimant__email")
    columns = [
        ref_col("claim"),
        Col("holder", "Deceased holder", "الحائز المتوفى", field="holder__email", category="personal",
            link=("investor", "holder_id")),
        Col("claimant", "Claimant", "المطالب", field="claimant__email", category="personal",
            link=("investor", "claimant_id")),
        # the number the claimant quoted: the holder's beneficiary designation certificate (CPB-…), not the death
        # certificate — that is the uploaded file
        Col("certificate", "Beneficiary certificate no.", "رقم شهادة المستفيدين", field="certificate_number",
            category="personal"),
        Col("date_of_death", "Date of death", "تاريخ الوفاة", type="date", field="date_of_death", category="personal"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=CLAIM_STATUS),
        Col("decided", "Decided", "تاريخ القرار", type="datetime", field="decided_at"),
        Col("decided_by", "Decided by", "صاحب القرار", field="decided_by__email", category="personal"),
        Col("decision", "Decision note", "ملاحظة القرار", field="decision_note", category="personal", default=False),
        Col("notes", "Claimant's notes", "ملاحظات المطالب", field="notes", category="personal", default=False),
        Col("transfers", "Estate transfers", "تحويلات التركة", type="int",
            annot=sub_count(UnitTransfer, "estate_claim")),
        Col("date", "Submitted", "تاريخ التقديم", type="datetime", field="created_at"),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=CLAIM_STATUS)]

    def base_queryset(self):
        return EstateClaim.objects.select_related("holder", "claimant", "decided_by")


BENEFICIARY_ROLES = {
    "beneficiary": ("Beneficiary", "مستفيد"), "heir": ("Heir", "وريث"),
    "authorized": ("Authorized Person", "شخص مفوَّض"), "legal": ("Legal Representative", "ممثل قانوني"),
}
BENEFICIARY_TRIGGERS = {
    "death": ("On verified death", "عند ثبوت الوفاة"), "inactivity_1y": ("After 12 months inactivity", "بعد 12 شهرًا من عدم النشاط"),
    "authorized": ("Authorized transfer event", "حدث نقل مفوَّض"), "manual": ("Manual / on request", "يدويًا / عند الطلب"),
}
BENEFICIARY_SCOPES_AR = {
    "Ownership Rights": "حقوق الملكية", "Passive Income": "الدخل السلبي", "Rental Returns": "عوائد الإيجار",
    "Wallet Balance": "رصيد المحفظة", "Full Portfolio": "المحفظة الاستثمارية كاملة",
}


def _scope_text(o) -> str:
    return ", ".join(Beneficiary.SCOPES.get(s, s) for s in (o.scope or []))


def _scope_localize(text, lang):
    if lang != "ar" or not text:
        return text
    return "، ".join(BENEFICIARY_SCOPES_AR.get(x.strip(), x.strip()) for x in text.split(","))


@register
class Beneficiaries(Dataset):
    key, en, ar, module, entity = "beneficiaries", "Beneficiaries", "المستفيدون", "M12", "beneficiary"
    date_field = "created_at"
    party_field = "holder"
    test_field = "holder__is_test"
    default_sort = "-created_at"
    search_fields = ("holder__email", "full_name", "email", "id_number", "phone", "certificate_no")
    columns = [
        ref_col("beneficiary"),
        Col("holder", "Investor", "المستثمر", field="holder__email", category="personal", link=("investor", "holder_id")),
        Col("name", "Beneficiary", "المستفيد", field="full_name", category="personal"),
        Col("email", "Email", "البريد الإلكتروني", type="email", field="email", category="personal"),
        Col("relationship", "Relationship", "صلة القرابة", field="relationship"),
        Col("role", "Designated as", "الصفة", type="status", field="role", choices=BENEFICIARY_ROLES),
        Col("phone", "Phone", "الهاتف", field="phone", category="personal"),
        Col("id_type", "Identity document", "وثيقة الهوية", field="id_type", category="id_documents"),
        Col("id_number", "Document number", "رقم الوثيقة", field="id_number", category="id_documents"),
        Col("id_copies", "Identity document copies", "نسخ وثيقة الهوية", type="int",
            annot=sub_count(BeneficiaryDocument, "beneficiary"), category="id_documents"),
        Col("percent", "Share %", "النسبة %", type="percent", field="percent"),
        Col("scope", "Coverage", "ما يشمله", value=_scope_text, localize=_scope_localize),
        Col("trigger", "Transfer condition", "شرط النقل", type="status", field="trigger", choices=BENEFICIARY_TRIGGERS),
        Col("notes", "Notes / instructions", "ملاحظات / تعليمات", field="notes", category="personal", default=False),
        Col("certificate", "Certificate no.", "رقم الشهادة", field="certificate_no"),
        Col("version", "Certificate version", "إصدار الشهادة", type="int", field="version", default=False),
        Col("date", "Added", "تاريخ الإضافة", type="datetime", field="created_at"),
        Col("claimed", "Holder's estate claimed", "طُولب بتركة الحائز", type="bool",
            annot=Exists(EstateClaim.objects.filter(holder_id=OuterRef("holder_id")).exclude(status="rejected")),
            description_en="A claim on the holder's estate is submitted or approved (a rejected one does not count).",
            description_ar="قُدّمت مطالبة بتركة الحائز أو اعتُمدت (المرفوضة لا تُحتسب)."),
    ]
    filters = [Filter("claimed", "Holder's estate claimed", "طُولب بتركة الحائز", "bool",
                      apply=lambda qs, v: qs.filter(_a_claimed=v in (True, "true", "1")))]

    def base_queryset(self):
        return Beneficiary.objects.select_related("holder")


@register
class FamilyAccounts(Dataset):
    key, en, ar, module, entity = "family_accounts", "Family accounts", "الحسابات العائلية", "M12", "family"
    date_field = "created_at"
    party_field = "investor"
    test_field = "investor__is_test"
    default_sort = "-created_at"
    search_fields = ("investor__email", "member_name", "member_email")
    columns = [
        ref_col("family"),
        Col("investor", "Investor", "المستثمر", field="investor__email", category="personal", link=("investor", "investor_id")),
        Col("member", "Member", "العضو", field="member_name", category="personal"),
        Col("member_email", "Member email", "بريد العضو", type="email", field="member_email", category="personal"),
        Col("relationship", "Relationship", "صلة القرابة", field="relationship"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(FamilyAccount, "status")),
        Col("access", "Access", "الصلاحية", type="status", field="access_level", choices=choices_of(FamilyAccount, "access_level")),
        Col("allocation", "Returns allocated %", "نسبة العوائد المخصصة %", type="percent", field="allocated_returns_percent"),
        # From the records, not the account's stored running total (which a withdrawal of set-aside returns
        # overwrites): what was delivered to the member plus the set-aside returns withdrawn for them.
        Col("transferred", "Transferred (USD)", "المحول (دولار)", type="money", agg="sum", annot=ExpressionWrapper(
            sub_sum(UnitTransfer, "family_account", "amount", status="delivered")
            + sub_sum(FamilyAccrual, "family_account", "amount_usd", q=~Q(withdrawal__status="failed"),
                      entry_type="withdrawal"), output_field=DecimalField(max_digits=20, decimal_places=2))),
        Col("transfers", "Transfers", "التحويلات", type="int", annot=sub_count(UnitTransfer, "family_account")),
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
        Col("date", "Purchased", "تاريخ الشراء", type="datetime", field="created_at"),
        Col("investor", "Investor", "المستثمر", field="user__email", category="personal", link=("investor", "user_id")),
        Col("property", "Property", "العقار", field="property__name", link=("property", "property_id")),
        Col("units", "Units", "الوحدات", type="int", field="token_amount", agg="sum"),
        Col("value", "Value (USD)", "القيمة (دولار)", type="money", field="amount_invested", agg="sum"),
        Col("channel", "Channel", "القناة", type="status", field="payment_method", choices=PURCHASE_CHANNELS),
    ]
    filters = []

    def base_queryset(self):
        return (Investment.objects.filter(payment_status="completed", refunded_at__isnull=True)
                .annotate(_n=sub_count(Certificate, "investment")).filter(_n=0).select_related("user", "property"))


def _broker_choices():
    return {str(b.pk): (b.contact_name, b.contact_name) for b in BrokerProfile.objects.all()}


def _purchase_ref(pk):
    from apps.control.refs import ref_for

    return ref_for("investments.investment", pk) if pk else ""


def _commission_tranche():
    """What a commission was earned on: the purchase itself (keyed on the purchase id — its full price or
    down payment) or one of its installments (keyed on that installment's id)."""
    from django.db.models import Exists, OuterRef

    from apps.installments.models import InstallmentPayment

    on_installment = Exists(InstallmentPayment.objects.annotate(_k=Cast("id", CharField()))
                            .filter(_k=OuterRef("balance_transaction__reference")))
    return Case(When(investment__isnull=False, balance_transaction__reference=Cast("investment_id", CharField()),
                     then=Value("purchase")),
                When(on_installment, then=Value("installment")),
                default=Value("other"), output_field=CharField())


def _commission_settlement():
    """How a commission was settled: the broker's bank or crypto withdrawal that paid it out, or a payout
    recorded with its reference. Not paid yet but already (partly) withdrawn by the broker — commissions are
    credited to the wallet at accrual, so the broker can cash them out before approval — says so."""
    return Case(When(status="paid", paid_via_withdrawal__isnull=False, then=F("paid_via_withdrawal__method")),
                When(status="paid", then=Value("recorded")),
                When(paid_amount__gte=F("commission"), commission__gt=0, then=Value("withdrawn_early")),
                When(paid_amount__gt=0, then=Value("partly")),
                default=Value("unpaid"), output_field=CharField())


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
        # M06-T: the transaction that produced it — the purchase, and whether it was the purchase itself (the
        # full price or the down payment) or a later installment of its plan
        Col("purchase", "Purchase", "عملية الشراء", type="ref", link=("investment", "investment_id"),
            value=lambda o: _purchase_ref(o.investment_id)),
        Col("tranche", "Earned on", "مستحقة على", type="status", annot=_commission_tranche(),
            choices={"purchase": ("The purchase (price or down payment)", "الشراء (الثمن أو الدفعة المقدمة)"),
                     "installment": ("An installment", "قسط"), "other": ("Not recorded", "غير مسجّل")}),
        Col("basis", "Basis (USD)", "أساس الاحتساب (دولار)", type="money", field="gross", agg="sum"),
        Col("rate", "Rate %", "النسبة %", type="percent", field="rate_applied"),
        Col("commission", "Commission (USD)", "العمولة (دولار)", type="money", field="commission", agg="sum",
            total_within="currency"),
        # C15: the currency of the wallet entry that paid it (the platform's wallets are USD).
        Col("currency", "Currency", "العملة",
            annot=Coalesce(NullIf(F("balance_transaction__currency"), Value("")), Value("USD"),
                           output_field=CharField())),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(BrokerCommission, "status")),
        Col("approved", "Approved", "تاريخ الاعتماد", type="datetime", field="approved_at", default=False),
        Col("paid_amount", "Paid (USD)", "المدفوع (دولار)", type="money", field="paid_amount", agg="sum"),
        Col("remaining", "Remaining (USD)", "المتبقي (دولار)", type="money", agg="sum",
            annot=ExpressionWrapper(F("commission") - F("paid_amount"), output_field=MONEY)),
        Col("paid_at", "Paid", "تاريخ الدفع", type="datetime", field="paid_at"),
        # the broker's withdrawal that paid it out (opens it)
        Col("payout", "Withdrawal", "عملية السحب", type="ref",
            value=lambda o: o.paid_via_withdrawal.reference if o.paid_via_withdrawal_id else "",
            link=("withdrawal", "paid_via_withdrawal_id")),
        # M06-C5: the bank / chain reference of that payout (set when the withdrawal was closed); for a
        # payout recorded without a withdrawal, the reference recorded with it
        Col("transfer_ref", "Transfer reference", "مرجع التحويل", category="bank",
            annot=Coalesce(NullIf(F("paid_via_withdrawal__payout_reference"), Value("")),
                           NullIf(F("payout_reference"), Value("")), Value(""), output_field=CharField())),
        Col("settlement", "Settled by", "طريقة التسوية", type="status", annot=_commission_settlement(),
            choices={"bank": ("Bank withdrawal", "سحب بنكي"), "crypto": ("Crypto withdrawal", "سحب كريبتو"),
                     "recorded": ("Payout recorded by finance", "صرف سجّلته المالية"),
                     "withdrawn_early": ("Withdrawn by the broker before approval", "سحبها الوسيط قبل الاعتماد"),
                     "partly": ("Partly withdrawn by the broker", "سحب الوسيط جزءاً منها"),
                     "unpaid": ("Not paid yet", "لم تُصرف بعد")}),
        # M06-C5: the account the payout went to — a bank account, or a crypto wallet for a crypto withdrawal
        Col("bank", "Paid to (account)", "الحساب المحوَّل إليه", field="paid_via_withdrawal__destination_label",
            category="bank", default=False),
        Col("legacy", "Legacy record", "سجل قديم", type="bool", field="is_legacy", default=False),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(BrokerCommission, "status")),
               Filter("broker", "Broker", "الوسيط", "choice", field="broker_id", choices=_broker_choices),
               # what the brokers register's "Paid out" adds up: any money already paid out, whatever the status
               Filter("paid_out", "Money paid out", "صُرف منها مبلغ", "bool",
                      apply=lambda qs, v: qs.filter(paid_amount__gt=0) if v in (True, "true", "1")
                      else qs.filter(paid_amount__lte=0))]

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
        Col("name", "Name", "الاسم", field="full_name", category="personal", link=("investor", "user_id")),
        Col("investor", "Referred investor", "المستثمر المحال", field="user__email", category="personal",
            link=("investor", "user_id")),
        Col("joined", "Registered", "تاريخ التسجيل", type="datetime", field="user__date_joined"),
        # as the investors register: no verification record yet reads "Not started"
        Col("kyc", "Verification", "التحقق", type="status", choices=KYC_CHOICES,
            annot=Coalesce(F("user__kyc__status"), Value("not_started"), output_field=CharField())),
        # what resulted: the purchases from the offering they made (as "units sold" and R-11 count them)
        Col("properties", "Properties bought", "العقارات المشتراة", type="int",
            annot=sub_count(Investment, "user", "property", on="user_id", q=offering_purchase())),
        Col("property_names", "Property names", "أسماء العقارات",
            annot=_invested_names("user_id", offering_purchase()), localize=_names_ar),
        Col("purchases", "Purchases", "عمليات الشراء", type="int",
            annot=sub_count(Investment, "user", on="user_id", q=offering_purchase())),
        Col("invested", "Invested (USD)", "المستثمر (دولار)", type="money", agg="sum",
            annot=sub_sum(Investment, "user", _HELD_VALUE, on="user_id", q=offering_purchase())),
        Col("commission", "Commission (USD)", "العمولة (دولار)", type="money", agg="sum",
            annot=sub_sum(BrokerCommission, "investment__user", "commission", on="user_id")),
    ]
    filters = [Filter("broker", "Broker", "الوسيط", "choice", field="referred_by_broker_id", choices=_broker_choices)]

    def base_queryset(self):
        return Profile.objects.filter(referred_by_broker__isnull=False).select_related("user", "user__kyc", "referred_by_broker")


@register
class BrokerLeads(Dataset):
    key, en, ar, module, entity = ("broker_leads", "Broker referrals (properties & clients)",
                                   "إحالات الوسطاء (عقارات وعملاء)", "M06", "lead")
    date_field = "created_at"
    party_field = "broker__user"
    test_field = "broker__user__is_test"
    default_sort = "-created_at"
    columns = [
        Col("broker", "Broker", "الوسيط", field="broker__contact_name", category="personal", link=("broker", "broker_id")),
        Col("kind", "Type", "النوع", type="status", field="kind", choices=LEAD_KINDS),
        Col("name", "Name", "الاسم", field="name", category="personal"),
        Col("email", "Email", "البريد الإلكتروني", type="email", field="email", category="personal"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(BrokerLead, "status")),
        Col("property", "Property", "العقار", field="property__name", field_ar="property__name_ar",
            link=("property", "property_id")),
        Col("date", "Referred on", "تاريخ الإحالة", type="datetime", field="created_at"),
        Col("authorization", "Owner authorization", "تفويض المالك", type="status", field="authorization",
            choices=LEAD_AUTHORIZATION, default=False),
        # M06-C2: what a referred property produced once listed — units sold from its offering and their value
        Col("units_sold", "Units sold", "الوحدات المباعة", type="int", agg="sum",
            annot=sub_sum(Investment, "property", "token_amount", out=IntegerField(), on="property_id",
                          q=SOLD & Q(user__is_test=False))),
        Col("sales", "Sales (USD)", "المبيعات (دولار)", type="money", agg="sum",
            annot=sub_sum(Investment, "property", "amount_invested", on="property_id",
                          q=SOLD & Q(user__is_test=False))),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(BrokerLead, "status")),
               Filter("kind", "Type", "النوع", "multi", field="kind", choices=choices_of(BrokerLead, "kind")),
               Filter("broker", "Broker", "الوسيط", "choice", field="broker_id", choices=_broker_choices)]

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
        Col("first_response_hours", "First response (hours)", "أول رد (ساعات)", type="number", default=False,
            annot=hours_between("created_at", Coalesce(F("first_response_at"), Case(
                When(closed_at__isnull=True, then=Now()), default=Value(None), output_field=DateTimeField()))),
            description_en="From the request to staff's first reply (no reply yet: until now; closed with no reply: "
                           "blank).",
            description_ar="من تقديم الطلب حتى أول رد من الموظفين (بلا رد بعد: حتى الآن؛ أُغلق بلا رد: فارغ)."),
        Col("handling_hours", "Handling time (hours)", "زمن المعالجة (ساعات)", type="number",
            annot=hours_between("created_at", Coalesce(F("closed_at"), Now())),
            description_en="From the request to its close (still open: until now).",
            description_ar="من تقديم الطلب حتى إغلاقه (المفتوح: حتى الآن)."),
        Col("linked", "Linked record", "السجل المرتبط", type="ref", field="linked_ref", link=("source", "_src")),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(SupportTicket, "status")),
               Filter("open", "Open requests", "الطلبات المفتوحة", "bool", apply=lambda qs, v: qs.filter(
                   status__in=("open", "pending")) if v in (True, "true", "1") else qs),
               Filter("category", "Category", "التصنيف", "multi", field="category", choices=choices_of(SupportTicket, "category")),
               Filter("priority", "Priority", "الأولوية", "multi", field="priority",
                      choices=choices_of(SupportTicket, "priority")),
               Filter("owner", "Owner", "المسؤول", "choice", field="assignee_id", choices=lambda: _staff()),
               Filter("assignee", "Unassigned", "بدون مسؤول", "bool",
                      apply=lambda qs, v: qs.filter(assignee__isnull=True) if v in (True, "true", "1") else qs),
               Filter("linked", "Linked to a transaction", "مرتبط بمعاملة", "bool",
                      apply=lambda qs, v: qs.exclude(linked_type="") if v in (True, "true", "1")
                      else qs.filter(linked_type=""))]

    def base_queryset(self):
        from django.db.models.functions import Concat

        return SupportTicket.objects.select_related("user", "assignee").annotate(
            _src=Case(When(linked_type="", then=Value(None)),
                      default=Concat("linked_type", Value(":"), "linked_id"), output_field=CharField()))


def _staff():
    from .control import _staff_choices

    return _staff_choices()
