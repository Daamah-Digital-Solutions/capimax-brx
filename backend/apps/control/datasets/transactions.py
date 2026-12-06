"""Money & ownership movements: purchases, installments, payments, deposits, withdrawals,
wallets, ledger entries, holdings, blockchain transactions, bank accounts (M02, M09, M10, M11, M12)."""
from __future__ import annotations

from datetime import timedelta

from django.db.models import Case, CharField, DateField, DecimalField, ExpressionWrapper, F, FloatField, Func, IntegerField, Min, Q, Value, When
from django.db.models.functions import Cast, Coalesce, Now
from django.utils import timezone

from apps.control.models import PaymentEvent
from apps.control.refs import ref
from apps.properties.models import Property

from apps.installments.models import InstallmentPayment, InstallmentPlan
from apps.investments.models import Investment
from apps.payments.models import Payment
from apps.wallets.models import (
    BalanceTransaction, Deposit, InvestorBankAccount, OwnershipToken, UserBalance, UserWallet,
    WalletTransaction, Withdrawal,
)

from .base import Col, Dataset, Filter, register
from .helpers import ZERO, choices_of, hours_between, ref_col, sub_count, sub_sum

MONEY = DecimalField(max_digits=20, decimal_places=2)


def _prop_filter(field="property_id"):
    return Filter("property", "Property", "العقار", "choice", field=field,
                  choices=lambda: {(str(p.pk) if field.endswith("_id") and "slug" not in field else p.slug):
                                   (p.name, p.name_ar or p.name) for p in Property.objects.only("id", "slug", "name", "name_ar")})


@register
class Purchases(Dataset):
    key, en, ar, module, entity = "purchases", "Purchases", "عمليات الشراء", "M02", "investment"
    description_en = "Every purchase of units: primary sales, market purchases and units received."
    description_ar = "كل عمليات شراء الوحدات: البيع الأولي والشراء من السوق والوحدات المستلمة."
    date_field = "created_at"
    party_field = "user"
    property_field = "property"
    test_field = "user__is_test"
    default_sort = "-created_at"
    search_fields = ("user__email", "property__name", "property_name", "token_symbol")
    columns = [
        ref_col("investment"),
        Col("date", "Date", "التاريخ", type="datetime", field="created_at"),
        Col("investor", "Investor", "المستثمر", field="user__email", category="personal", link=("investor", "user_id")),
        Col("property", "Property", "العقار", field="property__name", link=("property", "property_id")),
        Col("property_country", "Property country", "دولة العقار", type="country", field="property__country",
            default=False),
        Col("developer", "Developer", "المطور", field="property__developer_account__company_name",
            link=("developer", "property__developer_account_id"), default=False),
        Col("channel", "Channel", "القناة", type="status", field="payment_method"),
        Col("units", "Units", "الوحدات", type="int", field="token_amount", agg="sum"),
        Col("unit_price", "Unit price (USD)", "سعر الوحدة (دولار)", type="money", field="price_per_token"),
        Col("value", "Value (USD)", "القيمة (دولار)", type="money", field="amount_invested", agg="sum"),
        Col("fees", "Fees (USD)", "الرسوم (دولار)", type="money", field="fee_amount", agg="sum"),
        Col("discount", "Discount (USD)", "الخصم (دولار)", type="money", field="discount_amount", default=False),
        Col("installment", "Installment plan", "خطة تقسيط", type="bool", field="is_installment"),
        Col("paid", "Paid (USD)", "المدفوع (دولار)", type="money", agg="sum", annot=Case(
            When(is_installment=True, payment_status="completed",
                 then=Coalesce(F("down_payment_amount"), ZERO)
                 + sub_sum(InstallmentPayment, "plan", "amount", on="installment_plan_id", status="paid")),
            When(payment_status="completed", then=F("amount_invested")),
            default=ZERO, output_field=MONEY),
            description_en="Unit value paid so far (down payment + paid installments for a plan).",
            description_ar="قيمة الوحدات المدفوعة حتى الآن (الدفعة المقدمة + الأقساط المسددة للخطة)."),
        Col("remaining", "Remaining (USD)", "المتبقي (دولار)", type="money", agg="sum", annot=Case(
            When(is_installment=True, then=sub_sum(InstallmentPayment, "plan", "amount", on="installment_plan_id",
                                                   status__in=("pending", "missed"))),
            default=ZERO, output_field=MONEY)),
        Col("status", "Payment status", "حالة الدفع", type="status", field="payment_status",
            choices=choices_of(Investment, "payment_status")),
        Col("minted", "Units issued on-chain", "إصدار الوحدات على البلوكشين", type="bool", field="tokens_minted",
            default=False),
        Col("refunded", "Refunded", "تم الاسترداد", type="datetime", field="refunded_at", default=False),
        Col("settlement_hours", "Settlement time (hours)", "مدة التسوية (ساعة)", type="number", default=False,
            annot=hours_between("created_at", "minted_at"),
            description_en="From the purchase to its units being issued on-chain.",
            description_ar="من عملية الشراء حتى إصدار وحداتها على البلوكشين."),
    ]
    filters = [
        Filter("status", "Payment status", "حالة الدفع", "multi", field="payment_status",
               choices=choices_of(Investment, "payment_status")),
        Filter("channel", "Channel", "القناة", "multi", field="payment_method", choices={
            "card": ("Card", "بطاقة"), "crypto": ("Crypto", "عملات رقمية"), "balance": ("Wallet balance", "رصيد المحفظة"),
            "bank": ("Bank", "تحويل بنكي"), "secondary_market": ("Secondary market", "السوق الثانوي"),
            "lp_market": ("Liquidity market", "سوق السيولة"), "gift": ("Gift", "هدية"),
            "family_transfer": ("Family transfer", "تحويل عائلي"), "estate": ("Inheritance", "ميراث"),
            "plan_split": ("Plan split", "تقسيم خطة")}),
        Filter("primary", "Primary sales only", "المبيعات الأولية فقط", "bool", apply=lambda qs, v: qs.exclude(
            payment_method__in=["secondary_market", "lp_market", "gift", "family_transfer", "estate", "plan_split"])
            if v in (True, "true", "1") else qs),
        Filter("installment", "Installment purchases", "شراء بالتقسيط", "bool", field="is_installment"),
        Filter("minted", "Units issued on-chain", "الوحدات صادرة على البلوكشين", "bool", field="tokens_minted"),
        _prop_filter(),
    ]

    def base_queryset(self):
        return Investment.objects.select_related("user", "property", "installment_plan")


@register
class InstallmentPlans(Dataset):
    key, en, ar, module, entity = "installment_plans", "Installment plans", "خطط التقسيط", "M12", "plan"
    date_field = "created_at"
    party_field = "investor"
    test_field = "investor__is_test"
    default_sort = "-created_at"
    search_fields = ("investor__email", "property_name")
    columns = [
        ref_col("plan"),
        Col("investor", "Investor", "المستثمر", field="investor__email", category="personal",
            link=("investor", "investor_id")),
        Col("property", "Property", "العقار", field="property__name", link=("property", "property_id")),
        Col("total", "Plan total (USD)", "إجمالي الخطة (دولار)", type="money", field="total_amount", agg="sum"),
        Col("down", "Down payment (USD)", "الدفعة المقدمة (دولار)", type="money", field="down_payment_amount", agg="sum"),
        Col("count", "Installments", "عدد الأقساط", type="int", field="number_of_installments"),
        Col("frequency", "Frequency", "التكرار", type="status", field="frequency",
            choices=choices_of(InstallmentPlan, "frequency")),
        Col("paid", "Installments paid (USD)", "الأقساط المدفوعة (دولار)", type="money", agg="sum",
            annot=sub_sum(InstallmentPayment, "plan", "amount", status="paid")),
        Col("outstanding", "Outstanding (USD)", "المتبقي (دولار)", type="money", agg="sum",
            annot=sub_sum(InstallmentPayment, "plan", "amount", status__in=("pending", "missed"))),
        Col("overdue", "Overdue (USD)", "المتأخر (دولار)", type="money", agg="sum",
            annot=sub_sum(InstallmentPayment, "plan", "amount", status__in=("pending", "missed"), due_date__lt=Now())),
        Col("next_due", "Next due date", "تاريخ القسط القادم", type="date",
            annot=Min("payments__due_date", filter=Q(payments__status="pending"))),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(InstallmentPlan, "status")),
        Col("created", "Created", "تاريخ الإنشاء", type="datetime", field="created_at", default=False),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(InstallmentPlan, "status")),
               _prop_filter()]

    def base_queryset(self):
        return InstallmentPlan.objects.select_related("investor", "property")


@register
class Installments(Dataset):
    key, en, ar, module, entity = "installments", "Installments", "الأقساط", "M12", "installment"
    description_en = "Every scheduled installment with its due date, payment and delay."
    description_ar = "كل قسط مجدول مع تاريخ استحقاقه وسداده والتأخير."
    date_field = "due_date"
    party_field = "plan__investor"
    test_field = "plan__investor__is_test"
    default_sort = "due_date"
    search_fields = ("plan__investor__email", "plan__property_name")
    columns = [
        ref_col("installment"),
        Col("investor", "Investor", "المستثمر", field="plan__investor__email", category="personal",
            link=("investor", "plan__investor_id")),
        Col("property", "Property", "العقار", field="plan__property__name", link=("property", "plan__property_id")),
        Col("plan", "Plan", "الخطة", type="ref", value=lambda o: ref(o.plan),
            link=("plan", "plan_id")),
        Col("sequence", "No.", "رقم القسط", type="int", field="sequence"),
        Col("due", "Due date", "تاريخ الاستحقاق", type="date", field="due_date"),
        Col("amount", "Amount (USD)", "المبلغ (دولار)", type="money", field="amount", agg="sum"),
        Col("fee", "Fee (USD)", "الرسوم (دولار)", type="money", field="fee_amount", agg="sum", default=False),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(InstallmentPayment, "status")),
        Col("paid_at", "Paid on", "تاريخ السداد", type="datetime", field="paid_at"),
        Col("days_overdue", "Days overdue", "أيام التأخير", type="int", annot=Case(
            When(Q(status__in=("pending", "missed")) & Q(due_date__lt=Cast(Now(), DateField())),
                 then=Func(Cast(Now(), DateField()), F("due_date"), template="(%(expressions)s)", arg_joiner=" - ",
                           output_field=IntegerField())),
            default=Value(0), output_field=IntegerField())),
        Col("aging", "Arrears bucket", "شريحة التأخير", type="status", default=False, annot=Case(
            When(~Q(status__in=("pending", "missed")) | Q(due_date__gte=Cast(Now(), DateField())), then=Value("current")),
            When(due_date__gte=Cast(Now(), DateField()) - timedelta(days=30), then=Value("d1_30")),
            When(due_date__gte=Cast(Now(), DateField()) - timedelta(days=60), then=Value("d31_60")),
            When(due_date__gte=Cast(Now(), DateField()) - timedelta(days=90), then=Value("d61_90")),
            default=Value("d90_plus"), output_field=CharField()),
            choices={"current": ("Not overdue", "غير متأخر"), "d1_30": ("1–30 days", "1–30 يوماً"),
                     "d31_60": ("31–60 days", "31–60 يوماً"), "d61_90": ("61–90 days", "61–90 يوماً"),
                     "d90_plus": ("Over 90 days", "أكثر من 90 يوماً")}),
    ]
    filters = [
        Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(InstallmentPayment, "status")),
        Filter("overdue", "Overdue only", "المتأخرة فقط", "bool", apply=lambda qs, v: qs.filter(
            status__in=("pending", "missed"),
            due_date__lt=timezone.now().date()) if v in (True, "true", "1") else qs),
        Filter("due", "Due between", "الاستحقاق بين", "daterange", field="due_date"),
        Filter("paid_on", "Paid between", "السداد بين", "daterange", field="paid_at"),
        Filter("outstanding", "Not paid yet", "غير مسددة", "bool", apply=lambda qs, v: qs.filter(
            status__in=("pending", "missed")) if v in (True, "true", "1") else qs),
        _prop_filter("plan__property_id"),
    ]

    def base_queryset(self):
        return InstallmentPayment.objects.select_related("plan", "plan__investor", "plan__property")


@register
class Payments(Dataset):
    key, en, ar, module, entity = "payments", "Payments register", "سجل المدفوعات", "M09", "payment"
    date_field = "created_at"
    test_field = None
    default_sort = "-created_at"
    search_fields = ("stripe_payment_intent_id", "nowpayments_payment_id", "investment__user__email",
                     "deposit__user__email", "pay_address")
    columns = [
        ref_col("payment"),
        Col("date", "Date", "التاريخ", type="datetime", field="created_at"),
        Col("payer", "Payer", "الدافع", category="personal", annot=Coalesce(
            F("investment__user__email"), F("deposit__user__email"), F("installment_payment__plan__investor__email"),
            output_field=CharField())),
        Col("purpose", "Purpose", "الغرض", type="status", annot=Case(
            When(deposit__isnull=False, then=Value("deposit")), When(installment_payment__isnull=False, then=Value("installment")),
            When(investment__isnull=False, then=Value("purchase")), default=Value("other"), output_field=CharField()),
            choices={"deposit": ("Wallet top-up", "شحن المحفظة"), "installment": ("Installment", "قسط"),
                     "purchase": ("Purchase", "شراء"), "other": ("Other", "أخرى")}),
        Col("provider", "Gateway", "بوابة الدفع", type="status", field="provider", choices=choices_of(Payment, "provider")),
        Col("external", "Gateway reference", "مرجع البوابة", annot=Coalesce(
            F("stripe_payment_intent_id"), F("nowpayments_payment_id"), output_field=CharField())),
        Col("amount", "Amount (USD)", "المبلغ (دولار)", type="money", field="amount", agg="sum"),
        Col("received", "Received (USD)", "المستلم (دولار)", type="money", field="received_amount", default=False),
        Col("currency", "Paid in", "عملة الدفع", annot=Coalesce(
            Case(When(pay_currency="", then=None), default=F("pay_currency")), F("currency"), output_field=CharField())),
        Col("pay_amount", "Amount in paid currency", "المبلغ بعملة الدفع", type="number", field="pay_amount", default=False),
        Col("fx_rate", "Rate to USD", "سعر الصرف للدولار", type="number", field="fx_rate", default=False),
        Col("fx_date", "Rate date", "تاريخ السعر", type="date", field="fx_date", default=False),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(Payment, "status")),
        Col("events", "Gateway events", "أحداث البوابة", type="int",
            annot=sub_count(PaymentEvent, "payment")),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(Payment, "status")),
               Filter("provider", "Gateway", "بوابة الدفع", "multi", field="provider", choices=choices_of(Payment, "provider"))]

    def base_queryset(self):
        return Payment.objects.select_related("investment__user", "deposit__user", "installment_payment__plan__investor")


@register
class Deposits(Dataset):
    key, en, ar, module, entity = "deposits", "Deposits", "الإيداعات", "M09", "deposit"
    date_field = "created_at"
    party_field = "user"
    test_field = "user__is_test"
    default_sort = "-created_at"
    search_fields = ("user__email", "reference")
    columns = [
        ref_col("deposit"),
        Col("date", "Requested", "تاريخ الطلب", type="datetime", field="created_at"),
        Col("party", "Account", "الحساب", field="user__email", category="personal", link=("investor", "user_id")),
        Col("method", "Method", "الطريقة", type="status", field="payment_method"),
        Col("target", "Credited to", "يضاف إلى", type="status", field="target", choices=choices_of(Deposit, "target")),
        Col("amount", "Amount (USD)", "المبلغ (دولار)", type="money", field="amount", agg="sum"),
        Col("reference", "Payment reference", "مرجع الدفع", field="reference"),
        Col("account", "Platform account", "حساب المنصة", field="platform_account__label", category="bank"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(Deposit, "status")),
        Col("credited_at", "Credited", "تاريخ الإضافة", type="datetime", field="credited_at"),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(Deposit, "status")),
               Filter("method", "Method", "الطريقة", "multi", field="payment_method",
                      choices={"card": ("Card", "بطاقة"), "crypto": ("Crypto", "عملات رقمية"), "bank": ("Bank", "تحويل بنكي")})]

    def base_queryset(self):
        return Deposit.objects.select_related("user", "platform_account")


@register
class Withdrawals(Dataset):
    key, en, ar, module, entity = "withdrawals", "Withdrawals", "السحوبات", "M09", "withdrawal"
    date_field = "created_at"
    party_field = "user"
    test_field = "user__is_test"
    default_sort = "-created_at"
    search_fields = ("reference", "user__email", "payout_reference", "destination_label")
    columns = [
        ref_col("withdrawal"),
        Col("date", "Requested", "تاريخ الطلب", type="datetime", field="created_at"),
        Col("party", "Account", "الحساب", field="user__email", category="personal", link=("investor", "user_id")),
        Col("amount", "Amount", "المبلغ", type="money", field="amount", agg="sum"),
        Col("currency", "Currency", "العملة", field="currency"),
        Col("method", "Method", "الطريقة", type="status", field="method", choices=choices_of(Withdrawal, "method")),
        Col("destination", "Account used", "الحساب المستخدم", field="destination_label", category="bank"),
        Col("bank", "Bank", "البنك", field="bank_account__bank_name", category="bank", default=False),
        Col("speed", "Speed", "السرعة", type="status", field="speed", default=False),
        Col("fee", "Fee (USD)", "الرسوم (دولار)", type="money", field="fee_amount", default=False),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(Withdrawal, "status")),
        Col("processed", "Executed", "تاريخ التنفيذ", type="datetime", field="processed_at"),
        Col("payout_ref", "Bank / transfer reference", "مرجع التحويل", field="payout_reference"),
        Col("platform_account", "Paid from", "مدفوع من", field="platform_account__label", category="bank", default=False),
        Col("failure", "Failure reason", "سبب الفشل", field="failure_reason", default=False),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(Withdrawal, "status")),
               Filter("method", "Method", "الطريقة", "multi", field="method", choices=choices_of(Withdrawal, "method"))]

    def base_queryset(self):
        return Withdrawal.objects.select_related("user", "bank_account", "platform_account")


@register
class Wallets(Dataset):
    key, en, ar, module, entity = "wallets", "Client wallets", "محافظ العملاء", "M10", "wallet"
    date_field = "created_at"
    party_field = "user"
    test_field = "user__is_test"
    default_sort = "-current_balance"
    search_fields = ("user__email", "user__wallet__wallet_address")
    columns = [
        Col("party", "Owner", "المالك", field="user__email", category="personal", link=("investor", "user_id")),
        Col("role", "Account role", "نوع الحساب", type="status", field="user__profile__role"),
        Col("balance", "Available (USD)", "المتاح (دولار)", type="money", field="current_balance", agg="sum",
            description_en="Spendable balance (withdrawal requests are already deducted).",
            description_ar="الرصيد القابل للاستخدام (طلبات السحب مخصومة منه بالفعل)."),
        Col("reserved", "Reserved for withdrawals (USD)", "محجوز لطلبات السحب (دولار)", type="money", field="reserved",
            agg="sum", description_en="Requested withdrawals not yet paid out.",
            description_ar="طلبات سحب لم تُصرف بعد."),
        Col("available", "Total held (USD)", "إجمالي المحتفظ به (دولار)", type="money", agg="sum",
            annot=ExpressionWrapper(F("current_balance") + F("reserved"), output_field=MONEY),
            description_en="Client money on the platform: available + reserved.",
            description_ar="أموال العميل على المنصة: المتاح + المحجوز."),
        Col("entries", "Entries", "عدد القيود", type="int", annot=sub_count(BalanceTransaction, "balance")),
        Col("credits", "Total credits", "إجمالي الدائن", type="money", default=False,
            annot=sub_sum(BalanceTransaction, "balance", "amount", entry_type="credit")),
        Col("debits", "Total debits", "إجمالي المدين", type="money", default=False,
            annot=sub_sum(BalanceTransaction, "balance", "amount", entry_type="debit")),
        Col("address", "Blockchain wallet", "محفظة البلوكشين", type="address", field="user__wallet__wallet_address"),
        Col("network", "Network", "الشبكة", field="user__wallet__network", default=False),
    ]
    filters = [Filter("nonzero", "With a balance", "لديها رصيد", "bool",
                      apply=lambda qs, v: qs.filter(current_balance__gt=0) if v in (True, "true", "1") else qs)]

    def base_queryset(self):
        return UserBalance.objects.select_related("user", "user__profile", "user__wallet")


@register
class WalletEntries(Dataset):
    key, en, ar, module, entity = "wallet_entries", "Wallet entries", "قيود المحافظ", "M10", "entry"
    description_en = "Every credit and debit on a client wallet, linked to the transaction that created it."
    description_ar = "كل قيد دائن ومدين في محفظة عميل، مربوط بالعملية التي أنشأته."
    date_field = "created_at"
    party_field = "balance__user"
    test_field = "balance__user__is_test"
    default_sort = "-created_at"
    search_fields = ("reference", "memo", "balance__user__email", "source")
    columns = [
        ref_col("entry"),
        Col("date", "Date", "التاريخ", type="datetime", field="created_at"),
        Col("party", "Account", "الحساب", field="balance__user__email", category="personal",
            link=("investor", "balance__user_id")),
        Col("type", "Credit / debit", "دائن / مدين", type="status", field="entry_type",
            choices=choices_of(BalanceTransaction, "entry_type")),
        Col("source", "Operation", "نوع العملية", type="status", field="source"),
        Col("amount", "Amount", "المبلغ", type="money", field="amount"),
        Col("signed", "Signed amount", "المبلغ بالإشارة", type="money", agg="sum", annot=Case(
            When(entry_type="debit", then=-F("amount")), default=F("amount"), output_field=MONEY), default=False),
        Col("currency", "Currency", "العملة", field="currency", default=False),
        Col("balance_after", "Balance after", "الرصيد بعد القيد", type="money", field="balance_after"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(BalanceTransaction, "status")),
        Col("linked", "Created by", "أنشأتها العملية", type="ref", value=lambda o: _linked_ref(o),
            link=("record", "pk")),
        Col("memo", "Description", "الوصف", field="memo"),
    ]
    filters = [
        Filter("type", "Credit / debit", "دائن / مدين", "multi", field="entry_type",
               choices=choices_of(BalanceTransaction, "entry_type")),
        Filter("source", "Operation", "نوع العملية", "multi", field="source", choices=lambda: {
            s: (s.replace("_", " "), s.replace("_", " ")) for s in
            BalanceTransaction.objects.order_by().values_list("source", flat=True).distinct()}),
        Filter("unlinked", "Not linked to a record", "غير مربوطة بعملية", "bool",
               apply=lambda qs, v: qs.filter(source_type="") if v in (True, "true", "1") else qs),
    ]

    def base_queryset(self):
        return BalanceTransaction.objects.select_related("balance__user")


def _linked_ref(entry):
    from apps.control.refs import ref_for

    if not entry.source_type:
        return ""
    return ref_for(entry.source_type, entry.source_id)


@register
class Holdings(Dataset):
    key, en, ar, module, entity = "holdings", "Holdings", "الحيازات", "M11", "holding"
    description_en = "Units each account holds now, per property (internal ownership record)."
    description_ar = "الوحدات التي يملكها كل حساب حالياً لكل عقار (سجل الملكية الداخلي)."
    date_field = "acquisition_date"
    party_field = "wallet__user"
    test_field = "wallet__user__is_test"
    default_sort = "-token_amount"
    search_fields = ("wallet__user__email", "property_name", "property_id", "wallet__wallet_address")
    columns = [
        ref_col("holding"),
        Col("holder", "Holder", "الحائز", field="wallet__user__email", category="personal",
            link=("investor", "wallet__user_id")),
        Col("property", "Property", "العقار", field="property_name", link=("property_slug", "property_id")),
        Col("units", "Units", "الوحدات", type="int", field="token_amount", agg="sum"),
        Col("locked", "Locked units", "الوحدات المقفلة", type="int", field="locked_amount", agg="sum"),
        Col("value", "Value (USD)", "القيمة (دولار)", type="money", field="token_value_usd", agg="sum"),
        Col("pct", "Ownership %", "نسبة الملكية %", type="percent", field="ownership_percentage"),
        Col("distributions", "Distributions received (USD)", "التوزيعات المستلمة (دولار)", type="money",
            field="total_distributions", agg="sum", default=False),
        Col("acquired", "First acquired", "تاريخ التملك", type="datetime", field="acquisition_date"),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(OwnershipToken, "status")),
        Col("wallet", "Wallet address", "عنوان المحفظة", type="address", field="wallet__wallet_address", default=False),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(OwnershipToken, "status")),
               _prop_filter("property_id")]

    def base_queryset(self):
        return OwnershipToken.objects.select_related("wallet__user")


# The holdings "property" filter compares the slug.
Holdings.filters[1] = Filter("property", "Property", "العقار", "choice", field="property_id", choices=lambda: {
    p.slug: (p.name, p.name_ar or p.name) for p in Property.objects.only("slug", "name", "name_ar")})


@register
class ChainTransactions(Dataset):
    key, en, ar, module, entity = "chain_txs", "Blockchain transactions", "معاملات البلوكشين", "M11", "chain_tx"
    date_field = "created_at"
    party_field = "wallet__user"
    test_field = "wallet__user__is_test"
    default_sort = "-created_at"
    search_fields = ("tx_hash", "wallet__wallet_address", "wallet__user__email", "token_symbol")
    columns = [
        Col("date", "Date", "التاريخ", type="datetime", field="created_at"),
        Col("hash", "Transaction id", "معرف المعاملة", type="hash", field="tx_hash"),
        Col("type", "Operation", "العملية", type="status", field="tx_type"),
        Col("wallet", "Wallet", "المحفظة", type="address", field="wallet__wallet_address"),
        Col("party", "Account", "الحساب", field="wallet__user__email", category="personal",
            link=("investor", "wallet__user_id")),
        Col("symbol", "Token", "الرمز", field="token_symbol"),
        Col("amount", "Quantity / value", "الكمية / القيمة", type="number", field="amount"),
        Col("status", "Status", "الحالة", type="status", field="status"),
        Col("block", "Block", "الكتلة", type="int", field="block_number", default=False),
        Col("chain", "Chain", "الشبكة", type="int", field="chain_id", default=False),
    ]
    filters = [Filter("type", "Operation", "العملية", "multi", field="tx_type", choices=lambda: {
        s: (s, s) for s in WalletTransaction.objects.order_by().values_list("tx_type", flat=True).distinct()}),
        Filter("status", "Status", "الحالة", "multi", field="status", choices=lambda: {
            s: (s, s) for s in WalletTransaction.objects.order_by().values_list("status", flat=True).distinct()})]

    def base_queryset(self):
        return WalletTransaction.objects.select_related("wallet__user")


@register
class BankAccounts(Dataset):
    key, en, ar, module, entity = "bank_accounts", "Registered bank accounts", "الحسابات البنكية المسجلة", "M09", "bank_account"
    date_field = "created_at"
    party_field = "user"
    test_field = "user__is_test"
    default_sort = "-created_at"
    search_fields = ("user__email", "bank_name", "account_holder_name")
    columns = [
        Col("party", "Account owner", "صاحب الحساب", field="user__email", category="personal", link=("investor", "user_id")),
        Col("holder", "Account holder", "اسم صاحب الحساب", field="account_holder_name", category="bank"),
        Col("bank", "Bank", "البنك", field="bank_name", category="bank"),
        Col("number", "Account no.", "رقم الحساب", field="account_number_masked", category="bank"),
        Col("iban", "IBAN", "الآيبان", field="iban_masked", category="bank"),
        Col("swift", "SWIFT", "سويفت", field="swift_code", category="bank", default=False),
        Col("country", "Country", "الدولة", type="country", field="country"),
        Col("currency", "Currency", "العملة", field="currency"),
        Col("verified", "Verified", "موثق", type="bool", field="is_verified"),
        Col("default", "Default", "افتراضي", type="bool", field="is_default", default=False),
        Col("used", "Withdrawals using it", "سحوبات تمت عليه", type="int", annot=sub_count(Withdrawal, "bank_account")),
    ]
    filters = [Filter("verified", "Verified", "موثق", "bool", field="is_verified")]

    def base_queryset(self):
        return InvestorBankAccount.objects.select_related("user")


@register
class BlockchainWallets(Dataset):
    key, en, ar, module, entity = "chain_wallets", "Blockchain wallets", "محافظ البلوكشين", "M10", "chain_wallet"
    date_field = "created_at"
    party_field = "user"
    test_field = "user__is_test"
    default_sort = "-created_at"
    search_fields = ("wallet_address", "user__email")
    columns = [
        Col("party", "Owner", "المالك", field="user__email", category="personal", link=("investor", "user_id")),
        Col("address", "Address", "العنوان", type="address", field="wallet_address"),
        Col("network", "Network", "الشبكة", field="network"),
        Col("type", "Type", "النوع", field="wallet_type"),
        Col("holdings", "Properties held", "العقارات المملوكة", type="int",
            annot=sub_count(OwnershipToken, "wallet", status="active", token_amount__gt=0)),
        Col("units", "Units held", "الوحدات المملوكة", type="int", agg="sum", annot=sub_sum(
            OwnershipToken, "wallet", "token_amount", out=IntegerField(), status="active")),
        Col("txs", "Transactions", "المعاملات", type="int", annot=sub_count(WalletTransaction, "wallet")),
        Col("created", "Created", "تاريخ الإنشاء", type="datetime", field="created_at"),
    ]
    filters = []

    def base_queryset(self):
        return UserWallet.objects.select_related("user")
