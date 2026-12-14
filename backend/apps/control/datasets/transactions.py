"""Money & ownership movements: purchases, installments, payments, deposits, withdrawals,
wallets, ledger entries, holdings, blockchain transactions, bank accounts (M02, M09, M10, M11, M12)."""
from __future__ import annotations

from datetime import timedelta

from django.db.models import (Case, CharField, UUIDField, DateField, DecimalField, Exists, ExpressionWrapper, F, FloatField,
                              Func, IntegerField, Min, OuterRef, Q, Subquery, Value, When)
from django.db.models.functions import Cast, Coalesce, Greatest, Now, NullIf, Upper
from django.utils import timezone

from apps.control.models import PaymentEvent
from apps.core.models import Profile
from apps.control.refs import ref
from apps.properties.models import Property

from apps.installments.models import InstallmentPayment, InstallmentPlan
from apps.investments.models import PLAN_SPLIT_METHOD, Investment
from apps.payments.models import Payment
from apps.wallets.models import (
    BalanceTransaction, Deposit, InvestorBankAccount, OwnershipToken, UserBalance, UserWallet,
    WalletTransaction, Withdrawal,
)

from .base import Col, Dataset, Filter, register
from .helpers import (AR, NETWORKS, PURCHASE_CHANNELS, WALLET_TYPES, ZERO, choices_of, hours_between, property_names,
                      ref_col, sub_count, sub_sum, value_en)
from .parties import party_sold_hook, sold_at_expr

MONEY = DecimalField(max_digits=20, decimal_places=2)


def _ref_of(label, pk):
    from apps.control.refs import ref_for

    return ref_for(label, pk) if pk else ""


def _on_chain():
    """C2: a real, confirmed chain mint recorded for the purchase (apps/wallets/chain_log.py)."""
    from django.db.models import Exists, OuterRef
    from django.db.models.functions import Cast
    from django.db.models import CharField

    return Exists(WalletTransaction.objects.filter(
        source_type="investments.investment", source_id=Cast(OuterRef("pk"), CharField()), tx_type="mint",
        status="confirmed").exclude(tx_hash__startswith="offchain:"))


def _bought_on_contract(qs):
    from django.conf import settings

    # a contract with no recorded deployment date cannot show a purchase predates it: listed, not hidden
    return (qs.filter(property__token_metadata__isnull=False,
                      property__token_metadata__deployment_chain_id=getattr(settings, "CHAIN_ID", 97))
            .filter(Q(property__token_metadata__deployed_at__isnull=True)
                    | Q(created_at__gte=F("property__token_metadata__deployed_at")))
            .exclude(property__token_metadata__deployed_contract_address=""))


def _prop_filter(field="property_id"):
    return Filter("property", "Property", "العقار", "choice", field=field,
                  choices=lambda: {(str(p.pk) if field.endswith("_id") and "slug" not in field else p.slug):
                                   (p.name, p.name_ar or p.name) for p in Property.objects.only("id", "slug", "name", "name_ar")})


_UNPAID = ("pending", "missed")
# A purchase handed over whole (its plan passed to someone else) keeps the figures it had then
# (Investment.closed_*): the plan's rows keep changing after that. An open one is the current holding.
_CLOSED = Q(closed_at__isnull=False)
# The whole plan this purchase took over: its holder owes its unpaid installments while it is running.
_TAKEN_OWED = sub_sum(InstallmentPayment, "plan", "amount", on="assumed_plan_id", status__in=_UNPAID,
                      plan__status="active", q=Q(plan__investor_id=OuterRef("user_id")))
# What the taker paid the seller: the position's value less every installment not paid before the
# takeover (whatever became of it since — paid, missed or forfeited), never below zero …
_TAKEN_CASH = Greatest(
    F("amount_invested") - sub_sum(InstallmentPayment, "plan", "amount", on="assumed_plan_id",
                                   q=~Q(status="paid", paid_at__lt=OuterRef("created_at"))),
    ZERO, output_field=MONEY,
)
# … + the installments paid since (an open takeover is the current holding: no later handover).
_TAKEN_PAID = _TAKEN_CASH + sub_sum(InstallmentPayment, "plan", "amount", on="assumed_plan_id", status="paid",
                                    q=Q(paid_at__gte=OuterRef("created_at")))
_DOWN = Coalesce(F("down_payment_amount"), ZERO)


def _dev_name(pk):
    from .control import _party_name
    return _party_name("developer", pk)


def _owner_name(pk):
    from .control import _party_name
    return _party_name("owner", pk)


@register
class Purchases(Dataset):
    key, en, ar, module, entity = "purchases", "Purchases", "عمليات الشراء", "M02", "investment"
    # M05-T: what a developer's / owner's "units sold" and "sales" add up
    pin_hooks = {"sold_of_developer": party_sold_hook("developer_account"),
                 "sold_of_owner": party_sold_hook("owner_links__owner")}
    pin_labels = {"sold_of_developer": ("Sold from the properties of", "المباع من عقارات", lambda v: _dev_name(v)),
                  "sold_of_owner": ("Sold from the properties of", "المباع من عقارات", lambda v: _owner_name(v))}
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
        Col("sold_at", "Units sold on", "تاريخ بيع الوحدات", type="datetime", annot=sold_at_expr(), default=False,
            description_en="The purchase date; for a partial plan sale, the date of the original purchase.",
            description_ar="تاريخ الشراء؛ ولجزء مبيع من خطة تقسيط: تاريخ الشراء الأصلي."),
        Col("investor", "Investor", "المستثمر", field="user__email", category="personal", link=("investor", "user_id")),
        # A10: the buyer's residence country (KYC country, else the profile country — the investors list's rule).
        Col("residence", "Investor residence", "دولة إقامة المستثمر", type="country", default=False,
            annot=Coalesce(NullIf(F("user__kyc__country"), Value("")), NullIf(F("user__profile__country"), Value("")),
                           Value(""))),
        Col("property", "Property", "العقار", field="property__name", link=("property", "property_id")),
        Col("property_country", "Property country", "دولة العقار", type="country", field="property__country",
            default=False),
        Col("developer", "Developer", "المطور", annot=Coalesce(NullIf(F("property__developer_account__company_name"), Value("")), F("property__developer_account__contact_name"), output_field=CharField()),
            link=("developer", "property__developer_account_id"), default=False),
        Col("channel", "Channel", "القناة", type="status", field="payment_method"),
        Col("units", "Units", "الوحدات", type="int", agg="sum",
            annot=Coalesce(F("closed_units"), F("token_amount"), output_field=IntegerField()),
            description_en="Units bought (for a plan handed over whole: the units it had then, including any "
                           "forfeited at a later default).",
            description_ar="الوحدات المشتراة (ولخطة انتقلت كاملة: وحداتها وقت الانتقال، بما فيها ما سقط "
                           "لاحقاً عند التعثر)."),
        Col("unit_price", "Unit price (USD)", "سعر الوحدة (دولار)", type="money", field="price_per_token"),
        # M04-C4: what the buyer still owns of that property (all their purchases of it together)
        Col("owned", "Owned now", "المملوك حالياً", type="int", default=False,
            annot=sub_sum(OwnershipToken, "wallet__user", "token_amount", on="user_id", out=IntegerField(),
                          q=Q(property_id=OuterRef("property__slug")), status="active"),
            description_en="Units of this property the buyer holds now — across all their purchases of it, so "
                           "it is not added up.",
            description_ar="وحدات هذا العقار التي يملكها المشتري الآن — عن كل مشترياته منه معاً، لذا لا تُجمع."),
        Col("value", "Value (USD)", "القيمة (دولار)", type="money", agg="sum",
            annot=Coalesce(F("closed_value"), F("amount_invested"), output_field=MONEY)),
        Col("fees", "Fees (USD)", "الرسوم (دولار)", type="money", field="fee_amount", agg="sum"),
        Col("discount", "Discount (USD)", "الخصم (دولار)", type="money", field="discount_amount", default=False),
        Col("installment", "Installment plan", "خطة تقسيط", type="bool", field="is_installment"),
        Col("paid", "Paid (USD)", "المدفوع (دولار)", type="money", agg="sum", annot=Case(
            When(_CLOSED, then=F("closed_paid")),
            When(is_installment=True, payment_status="completed",
                 then=_DOWN + sub_sum(InstallmentPayment, "plan", "amount", on="installment_plan_id", status="paid")),
            When(assumed_plan__isnull=False, payment_status="completed", then=_TAKEN_PAID),
            When(payment_status="completed", then=F("amount_invested")),
            default=ZERO, output_field=MONEY),
            description_en="Unit value paid on this purchase so far: the down payment + the installments paid; for "
                           "a plan taken over whole, the cash paid to the seller + the installments paid since; for "
                           "part of a plan bought from its holder, the part already paid when bought + the "
                           "installments paid since. Once the whole plan passes to someone else, the figure it had "
                           "then.",
            description_ar="قيمة الوحدات المدفوعة على هذه العملية حتى الآن: الدفعة المقدمة + الأقساط المسددة؛ ولخطة "
                           "تم الاستحواذ عليها كاملة: المبلغ المدفوع للبائع + الأقساط المسددة بعدها؛ ولجزء من خطة "
                           "اشتُري من صاحبها: الجزء المدفوع وقت الشراء + الأقساط المسددة بعدها. وبعد انتقال الخطة "
                           "كاملة لغيره: الرقم الذي كان عليه وقتها."),
        Col("upfront", "Paid at purchase (USD)", "المدفوع عند الشراء (دولار)", type="money", agg="sum", default=False,
            annot=Case(When(_CLOSED, then=F("closed_upfront")),
                       When(is_installment=True, payment_method=PLAN_SPLIT_METHOD, payment_status="completed",
                            then=_DOWN + sub_sum(InstallmentPayment, "plan", "amount", on="installment_plan_id",
                                                 status="paid", q=Q(paid_at__lt=OuterRef("created_at")))),
                       When(is_installment=True, payment_status="completed", then=_DOWN),
                       When(assumed_plan__isnull=False, payment_status="completed", then=_TAKEN_CASH),
                       When(payment_status="completed", then=F("amount_invested")), default=ZERO, output_field=MONEY),
            description_en="Unit value paid when the purchase completed: the full price; the down payment of an "
                           "installment plan (later installments are counted when paid); for a plan taken over "
                           "whole, the cash paid to the seller; for part of a plan, the part already paid then.",
            description_ar="قيمة الوحدات المدفوعة عند اكتمال العملية: كامل السعر؛ أو الدفعة المقدمة لخطة التقسيط "
                           "(تُحسب الأقساط اللاحقة عند سدادها)؛ ولخطة تم الاستحواذ عليها كاملة: المبلغ المدفوع "
                           "للبائع؛ ولجزء من خطة: الجزء المدفوع وقتها."),
        Col("remaining", "Remaining (USD)", "المتبقي (دولار)", type="money", agg="sum", annot=Case(
            # only a running plan is owed: a draft never started and a cancelled one was refunded — and
            # only by its holder: a buyer who sold the whole plan owes nothing more (its new holder does)
            When(_CLOSED, then=ZERO),
            When(is_installment=True, then=sub_sum(InstallmentPayment, "plan", "amount", on="installment_plan_id",
                                                   status__in=_UNPAID, plan__status="active",
                                                   q=Q(plan__investor_id=OuterRef("user_id")))),
            When(assumed_plan__isnull=False, then=_TAKEN_OWED),
            default=ZERO, output_field=MONEY),
            description_en="Installments still to pay on this buyer's running plan — their own or one they took "
                           "over (none once the plan passes to someone else).",
            description_ar="الأقساط المتبقية على خطة هذا المشتري السارية — خطته أو خطة استحوذ عليها "
                           "(لا شيء بعد انتقال الخطة لغيره)."),
        Col("status", "Payment status", "حالة الدفع", type="status", field="payment_status",
            choices=choices_of(Investment, "payment_status")),
        Col("minted", "Units issued", "الوحدات صادرة", type="bool", field="tokens_minted", default=False,
            description_en="The units were credited to the buyer's holdings (on-chain or in the platform ledger).",
            description_ar="أضيفت الوحدات إلى ممتلكات المشتري (على البلوكشين أو في سجل المنصة)."),
        Col("on_chain", "Issued on-chain", "صادرة على البلوكشين", type="bool", default=False, annot=_on_chain(),
            description_en="A confirmed blockchain mint is recorded for this purchase (C2) — not the ledger-only "
                           "settlement of a property without a contract.",
            description_ar="توجد عملية إصدار مؤكدة على البلوكشين مسجلة لهذه العملية — وليست تسوية في سجل المنصة "
                           "فقط لعقار بدون عقد."),
        Col("refunded", "Refunded", "تم الاسترداد", type="datetime", field="refunded_at", default=False),
        Col("settlement_hours", "Settlement time (hours)", "مدة التسوية (ساعة)", type="number", default=False,
            annot=hours_between("created_at", "minted_at"),
            description_en="From the purchase to its units being issued (credited to the buyer).",
            description_ar="من عملية الشراء حتى إصدار وحداتها (إضافتها للمشتري)."),
    ]
    filters = [
        Filter("status", "Payment status", "حالة الدفع", "multi", field="payment_status",
               choices=choices_of(Investment, "payment_status")),
        Filter("channel", "Channel", "القناة", "multi", field="payment_method", choices=PURCHASE_CHANNELS),
        # Units sold from the offering (C5): a partial plan sale keeps its share of the primary sale.
        Filter("primary", "Primary sales only", "المبيعات الأولية فقط", "bool", apply=lambda qs, v: qs.exclude(
            payment_method__in=["secondary_market", "lp_market", "gift", "family_transfer", "estate"]).exclude(
            _resold_part()) if v in (True, "true", "1") else qs),
        Filter("sold_on", "Units sold between", "تاريخ بيع الوحدات بين", "daterange", field="_a_sold_at"),
        # A7: purchases whose units were issued BY them (not a resale / gift / partial plan sale,
        # which carry the issue time of the original purchase)
        Filter("issued_here", "Units issued by this purchase", "الوحدات صدرت بهذه العملية", "bool",
               apply=lambda qs, v: qs.exclude(payment_method__in=["secondary_market", "lp_market", "gift",
                                                                  "family_transfer", "estate", "plan_split"])
               if v in (True, "true", "1") else qs),
        Filter("installment", "Installment purchases", "شراء بالتقسيط", "bool", field="is_installment"),
        Filter("minted", "Units issued", "الوحدات صادرة", "bool", field="tokens_minted"),
        Filter("on_chain", "Issued on-chain", "صادرة على البلوكشين", "bool", field="_a_on_chain"),
        # M11-C4: bought after the property's contract was deployed on the platform's network — so its units
        # should have been minted on it (earlier purchases, or a contract on another network, settle in the
        # ledger by design; their units reach the chain by the holdings sync, checked per wallet and contract)
        Filter("has_contract", "Bought after the property's contract was deployed", "تم الشراء بعد نشر عقد العقار",
               "bool", apply=lambda qs, v: _bought_on_contract(qs) if v in (True, "true", "1") else qs),
        Filter("refunded", "Refunded", "تم الاسترداد", "bool",
               apply=lambda qs, v: qs.filter(refunded_at__isnull=v not in (True, "true", "1"))),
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
        # Owed / overdue only while the plan runs (same rule as the installments list, reconciliation and
        # snapshots): a draft never started, a cancelled plan was refunded, a defaulted one is voided.
        # Overdue = due before today (an installment due today is not late yet).
        Col("outstanding", "Outstanding (USD)", "المتبقي (دولار)", type="money", agg="sum",
            annot=sub_sum(InstallmentPayment, "plan", "amount", status__in=("pending", "missed"),
                          plan__status="active")),
        Col("overdue", "Overdue (USD)", "المتأخر (دولار)", type="money", agg="sum",
            annot=sub_sum(InstallmentPayment, "plan", "amount", status__in=("pending", "missed"),
                          plan__status="active", due_date__lt=Cast(Now(), DateField()))),
        Col("next_due", "Next due date", "تاريخ القسط القادم", type="date",
            annot=Min("payments__due_date", filter=Q(payments__status__in=("pending", "missed"), status="active")),
            description_en="The due date of the earliest installment not paid yet — a missed one still counts, "
                           "so a date in the past means the plan is behind.",
            description_ar="تاريخ استحقاق أقدم قسط لم يُسدد بعد — والقسط الفائت يُحسب أيضًا، "
                           "فالتاريخ الماضي يعني أن الخطة متأخرة."),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(InstallmentPlan, "status")),
        Col("created", "Created", "تاريخ الإنشاء", type="datetime", field="created_at", default=False),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(InstallmentPlan, "status")),
               _prop_filter()]

    def base_queryset(self):
        return InstallmentPlan.objects.select_related("investor", "property")


def _resold_part():
    """A part split off a plan someone had already taken over whole: its units are still in the first
    buyer's purchase (frozen when they handed the plan over), so it is not a sale from the offering."""
    from django.db.models import Exists

    # at any level up the chain: the plan it came from (or that one's, …) was taken over before the split
    q = Q(pk__in=[])
    path = "installment_plan"
    for _level in range(_SPLIT_DEPTH):
        q |= Q(Exists(Investment.objects.filter(assumed_plan_id=OuterRef(f"{path}__split_from"),
                                                created_at__lt=OuterRef(f"{path}__created_at"))))
        path += "__split_from"
    return Q(payment_method=PLAN_SPLIT_METHOD) & q


_SPLIT_DEPTH = 6   # parts of parts of … a plan — far deeper than any chain on record


def held_installments(qs, user_id):
    """The installments one investor paid or owes — not simply those of the plans they hold now. A plan
    can change hands whole (a market sale, the liquidity market, a transfer) or in part (its own new
    plan, whose paid rows were copied from the old one): each holder's paid installments are those paid
    while they held the plan, and only its current holder owes the unpaid ones."""
    from apps.investments.models import PLAN_SPLIT_METHOD

    from apps.installments.models import InstallmentPlan

    kids = {}
    for pk, parent, made in InstallmentPlan.objects.filter(split_from__isnull=False).values_list(
            "pk", "split_from_id", "created_at"):
        kids.setdefault(parent, []).append((pk, made))

    def tree(plan_id):
        out = [plan_id]
        for pk, _m in kids.get(plan_id, ()):
            out += tree(pk)
        return out

    q = Q(pk__in=[])
    held = (Investment.objects.filter(user_id=user_id)
            .filter(Q(is_installment=True, installment_plan__isnull=False) | Q(assumed_plan__isnull=False))
            .values_list("is_installment", "installment_plan_id", "assumed_plan_id", "payment_method", "created_at"))
    for is_inst, own_plan, taken_plan, method, created in held:
        plan_id = own_plan if is_inst else taken_plan
        # The original buyer held it from the start; a taker or a part buyer from their own row.
        start = None if (is_inst and method != PLAN_SPLIT_METHOD) else created
        later = Investment.objects.filter(assumed_plan_id=plan_id)
        if start is not None:
            later = later.filter(created_at__gt=start)
        end = later.order_by("created_at").values_list("created_at", flat=True).first()
        paid = Q(plan_id=plan_id, status="paid")
        if start is not None:
            paid &= Q(paid_at__gte=start)
        if end is not None:
            paid &= Q(paid_at__lt=end)
        q |= paid | (Q(plan_id=plan_id, plan__investor_id=user_id) & ~Q(status="paid"))
        # A part sold off later took its share of every row, the paid ones included (same paid date):
        # what this holder paid before that sale is in the new plan's rows too.
        for child, made in kids.get(plan_id, ()):
            copied = Q(plan_id__in=tree(child), status="paid", paid_at__lt=made)
            if start is not None:
                copied &= Q(paid_at__gte=start)
            if end is not None:
                copied &= Q(paid_at__lt=end)
            q |= copied
    return qs.filter(q)


def _sold_whole_after(plan_ref: str, when: str):
    """A whole plan sold on the secondary market after `when`: the sale hands the plan to its buyer without
    dating the hand-over (`acquired_at` is set only by a part sale), so its holder now did not pay what was
    charged before it."""
    from apps.secondary_market.models import SecondaryMarketListing

    return Exists(SecondaryMarketListing.objects.filter(
        plan_id=OuterRef(plan_ref), plan_part=False, status=SecondaryMarketListing.Status.COMPLETED,
        completed_at__gt=OuterRef(when)))


def _installment_payer():
    """Who paid an installment: the wallet it was debited from; else the plan's holder, but only when they
    already held the plan when it was paid — a whole plan handed over later names its new holder, who did
    not pay it, and the records keep no earlier holder, so then it is left blank rather than guessed."""
    debit = (BalanceTransaction.objects
             .filter(source_type="installments.installmentpayment", source_id=Cast(OuterRef("pk"), CharField()),
                     source__in=("installment", "installment_autodebit"), entry_type="debit")
             .order_by("created_at").values("balance__user__email")[:1])
    held = ((Q(plan__acquired_at__isnull=True) | Q(paid_at__isnull=False, plan__acquired_at__lte=F("paid_at")))
            & ~Q(_sold_whole_after("plan_id", "paid_at")))
    return Coalesce(Subquery(debit), Case(When(held, then=F("plan__investor__email")), default=Value(None),
                                          output_field=CharField()), output_field=CharField())


@register
class Installments(Dataset):
    key, en, ar, module, entity = "installments", "Installments", "الأقساط", "M12", "installment"
    description_en = "Every scheduled installment with its due date, payment and delay."
    description_ar = "كل قسط مجدول مع تاريخ استحقاقه وسداده والتأخير."
    date_field = "due_date"
    party_field = "plan__investor"
    test_field = "plan__investor__is_test"
    default_sort = "due_date"
    pin_hooks = {"held_by_id": held_installments}
    search_fields = ("plan__investor__email", "plan__property_name")
    columns = [
        ref_col("installment"),
        Col("investor", "Investor", "المستثمر", field="plan__investor__email", category="personal",
            link=("investor", "plan__investor_id"),
            description_en="Who holds the plan now.", description_ar="من يحمل الخطة الآن."),
        # M12-S1: a plan handed over later names its new holder, who did not pay the earlier rows
        Col("paid_by", "Paid by", "سدّده", category="personal",
            annot=Case(When(paid_at__isnull=False, then=_installment_payer()), default=Value(None),
                       output_field=CharField()),
            description_en="The wallet it was paid from, else the plan's holder when it was paid (blank when the "
                           "records cannot tell).",
            description_ar="المحفظة التي سُدّد منها، وإلا حامل الخطة وقت السداد (فارغ حين لا تبيّن السجلات ذلك)."),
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
            When(Q(status__in=("pending", "missed")) & Q(plan__status="active") & Q(due_date__lt=Cast(Now(), DateField())),
                 then=Func(Cast(Now(), DateField()), F("due_date"), template="(%(expressions)s)", arg_joiner=" - ",
                           output_field=IntegerField())),
            default=Value(0), output_field=IntegerField())),
        Col("aging", "Arrears bucket", "شريحة التأخير", type="status", default=False, annot=Case(
            When(~Q(status__in=("pending", "missed")) | ~Q(plan__status="active")
                 | Q(due_date__gte=Cast(Now(), DateField())), then=Value("current")),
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
        # owed only under a plan that started (an abandoned checkout's draft plan owes nothing)
        Filter("overdue", "Overdue only", "المتأخرة فقط", "bool", apply=lambda qs, v: qs.filter(
            status__in=("pending", "missed"), plan__status="active",
            due_date__lt=timezone.now().date()) if v in (True, "true", "1") else qs),
        Filter("due", "Due between", "الاستحقاق بين", "daterange", field="due_date"),
        Filter("paid_on", "Paid between", "السداد بين", "daterange", field="paid_at"),
        Filter("outstanding", "Not paid yet", "غير مسددة", "bool", apply=lambda qs, v: qs.filter(
            status__in=("pending", "missed"), plan__status="active") if v in (True, "true", "1") else qs),
        _prop_filter("plan__property_id"),
    ]

    def base_queryset(self):
        return InstallmentPayment.objects.select_related("plan", "plan__investor", "plan__property")


RECON_STATES = {"difference": ("Difference", "فرق"), "matched": ("Matched to the bank statement", "مطابق مع كشف البنك"),
                "resolved": ("Difference resolved", "فرق تمت معالجته"),
                "unchecked": ("Not reconciled yet", "لم تتم مطابقته بعد"),
                "void": ("Nothing moved (failed)", "لم تتحرك أموال (فشل)"), "clear": ("No difference", "بلا فرق")}
RECON_DESC = (
    "Difference: an open exception on it (or on a gateway notification for it). Matched: found on an imported bank "
    "statement. Difference resolved: an exception on it was resolved. Not reconciled yet: a bank transfer not found "
    "on any imported statement so far, or a request not executed yet. Nothing moved: it failed, so there is nothing "
    "to reconcile. No difference: checked, nothing found.",
    "فرق: استثناء مفتوح عليه (أو على إشعار بوابة يخصه). مطابق: موجود في كشف بنكي مستورد. فرق تمت معالجته: استثناء "
    "عليه تمت معالجته. لم تتم مطابقته بعد: تحويل بنكي لم يظهر في أي كشف مستورد حتى الآن، أو طلب لم يُنفذ بعد. "
    "لم تتحرك أموال: فشلت العملية فلا شيء للمطابقة. بلا فرق: تم فحصه ولم يظهر شيء.")


def _payment_void():
    """A failed payment moved nothing — unless crypto paid short of it was returned to the wallet."""
    from django.db.models import Exists
    from django.db.models.functions import Cast

    from apps.wallets.models import BalanceTransaction

    returned = BalanceTransaction.objects.filter(source="crypto_underpaid_refund",
                                                 reference__startswith=Cast(OuterRef("pk"), CharField()))
    return Q(status="failed") & ~Exists(returned)


def _recon_state(label, *, by_payment=False, bank_method=None, done=None, void=None):
    """D17: the reconciliation result of a record — an open exception on it, a match on a bank statement, a
    resolved exception, not checked yet, or checked with nothing found.
    by_payment: also the exceptions raised on a gateway notification of this payment (details.payment).
    bank_method: the record's method field — a bank transfer is "not reconciled yet" until a statement line
    matches it. done: a Q for the records that were executed (others are "not reconciled yet").
    void: a Q for the records that failed — nothing moved, so nothing to reconcile.
    A difference is one the last check still finds (as K-29 counts them)."""
    from django.db.models import Exists
    from django.db.models.fields.json import KT
    from django.db.models.functions import Cast

    from apps.control.models import BankStatementLine, ReconException

    pk = Cast(OuterRef("pk"), CharField())
    on = ReconException.objects.filter(subject_type=label, subject_id=pk)
    if by_payment:
        on = ReconException.objects.annotate(_p=KT("details__payment")).filter(
            Q(subject_type=label, subject_id=pk) | Q(_p=pk))
    whens = [When(Exists(on.filter(status__in=["open", "in_progress"], still_present=True)),
                  then=Value("difference"))]
    if bank_method:
        whens.append(When(Exists(BankStatementLine.objects.filter(matched_type=label, matched_id=pk)),
                          then=Value("matched")))
    whens.append(When(Exists(on.exclude(status__in=["open", "in_progress"])), then=Value("resolved")))
    if void is not None:
        whens.append(When(void, then=Value("void")))
    if done is not None:
        whens.append(When(~done, then=Value("unchecked")))
    if bank_method:
        whens.append(When(**{bank_method: "bank"}, then=Value("unchecked")))
    return Case(*whens, default=Value("clear"), output_field=CharField())


def _wallet_entry_property_q(props):
    """A16: wallet movements of a property — those whose source record (purchase, installment,
    return, secondary or liquidity deal, transfer, broker commission) belongs to it. Top-ups,
    withdrawals and adjustments belong to no property."""
    from django.db.models.functions import Cast

    from apps.broker.models import BrokerCommission
    from apps.distributions.models import DistributionPayout
    from apps.lp.models import LPMarketListing
    from apps.secondary_market.models import SecondaryMarketListing
    from apps.transfers.models import UnitTransfer

    slugs = props.values("slug")

    def ids(model, **flt):
        return model.objects.filter(**flt).annotate(_s=Cast("pk", CharField())).values("_s")

    q = Q()
    for label, model, flt in (
            ("investments.investment", Investment, {"property__in": props}),
            ("installments.installmentpayment", InstallmentPayment, {"plan__property__in": props}),
            ("distributions.distributionpayout", DistributionPayout, {"distribution__property_id__in": slugs}),
            ("secondary_market.secondarymarketlisting", SecondaryMarketListing, {"property_id__in": slugs}),
            ("lp.lpmarketlisting", LPMarketListing, {"property_id__in": slugs}),
            ("transfers.unittransfer", UnitTransfer, {"property_slug__in": slugs}),
            ("broker.brokercommission", BrokerCommission, {"property_slug__in": slugs})):
        q |= Q(source_type=label, source_id__in=ids(model, **flt))
    return q


def _payment_payer(attr):
    """Who made a payment: the buyer of a purchase, the owner of a wallet top-up; for an installment charge the
    plan's holder, but only when they already held the plan when it was charged — a plan handed over later
    names its new holder, who did not pay it, and the records keep no earlier holder (blank, never guessed).
    `attr` is "email" (shown) or "id" (the profile it opens)."""
    out = CharField() if attr == "email" else UUIDField()
    path = {"email": ("installment_payment__plan__investor__email", "investment__user__email", "deposit__user__email"),
            "id": ("installment_payment__plan__investor_id", "investment__user_id", "deposit__user_id")}[attr]
    held = ((Q(installment_payment__plan__acquired_at__isnull=True)
             | Q(installment_payment__plan__acquired_at__lte=F("created_at")))
            & ~Q(_sold_whole_after("installment_payment__plan_id", "created_at")))
    return Case(When(installment_payment__isnull=False,
                     then=Case(When(held, then=F(path[0])), default=Value(None), output_field=out)),
                default=Coalesce(F(path[1]), F(path[2]), output_field=out), output_field=out)


@register
class Payments(Dataset):
    key, en, ar, module, entity = "payments", "Payments register", "سجل المدفوعات", "M09", "payment"
    date_field = "created_at"
    # E1: a payment belongs to a purchase, an installment or a top-up — any of them scopes it.
    property_field = ("investment__property", "installment_payment__plan__property")
    party_field = ("investment__user", "deposit__user", "installment_payment__plan__investor")
    # B6: a test account's payment (or one for a test property) is test data like its purchase
    test_field = ("investment__user__is_test", "deposit__user__is_test",
                  "installment_payment__plan__investor__is_test", "investment__property__is_test",
                  "installment_payment__plan__property__is_test")
    default_sort = "-created_at"
    search_fields = ("stripe_payment_intent_id", "nowpayments_payment_id", "investment__user__email",
                     "deposit__user__email", "pay_address")
    columns = [
        ref_col("payment"),
        Col("date", "Date", "التاريخ", type="datetime", field="created_at"),
        Col("payer", "Payer", "الدافع", category="personal", annot=_payment_payer("email"), link=("investor", "_payer_id"),
            description_en="Who made the payment: the buyer, the owner of the wallet topped up, or — for an installment "
                           "— the plan's holder when it was charged (blank when the plan changed hands after it).",
            description_ar="من سدّد الدفعة: المشتري، أو صاحب المحفظة المشحونة، أو — للقسط — حامل الخطة وقت تحصيله "
                           "(فارغ إذا انتقلت الخطة بعده)."),
        # A4: the record each payment paid for — the purchase, the installment plan or the top-up.
        Col("purchase", "Purchase", "عملية الشراء", type="ref", link=("investment", "investment_id"),
            value=lambda o: _ref_of("investments.investment", o.investment_id)),
        Col("plan", "Installment plan", "خطة التقسيط", type="ref", default=False,
            link=("plan", "installment_payment__plan_id"),
            value=lambda o: _ref_of("installments.installmentplan",
                                    o.installment_payment.plan_id if o.installment_payment_id else None)),
        Col("deposit", "Wallet top-up", "شحن المحفظة", type="ref", default=False, link=("deposit", "deposit_id"),
            value=lambda o: _ref_of("wallets.deposit", o.deposit_id)),
        Col("purpose", "Purpose", "الغرض", type="status", annot=Case(
            When(deposit__isnull=False, then=Value("deposit")), When(installment_payment__isnull=False, then=Value("installment")),
            When(investment__isnull=False, then=Value("purchase")), default=Value("other"), output_field=CharField()),
            choices={"deposit": ("Wallet top-up", "شحن المحفظة"), "installment": ("Installment", "قسط"),
                     "purchase": ("Purchase", "شراء"), "other": ("Other", "أخرى")}),
        Col("provider", "Gateway", "بوابة الدفع", type="status", field="provider", choices=choices_of(Payment, "provider")),
        Col("external", "Gateway reference", "مرجع البوابة", annot=Coalesce(
            F("stripe_payment_intent_id"), F("nowpayments_payment_id"), output_field=CharField())),
        Col("amount", "Amount due (USD)", "المبلغ المطلوب (دولار)", type="money", field="amount", agg="sum"),
        Col("received", "Received (USD)", "المستلم (دولار)", type="money", agg="sum",
            annot=Case(When(status="succeeded", then=Coalesce(F("amount_usd"), F("received_amount"), F("amount"))),
                       default=F("received_amount"), output_field=MONEY),
            description_en="What actually arrived, in USD (a crypto payment can arrive short or over).",
            description_ar="ما وصل فعلياً بالدولار (قد تصل دفعة الكريبتو ناقصة أو زائدة)."),
        Col("currency", "Paid in", "عملة الدفع", annot=Upper(Coalesce(
            Case(When(pay_currency="", then=None), default=F("pay_currency")), F("currency"), output_field=CharField()))),
        Col("pay_amount", "Amount in paid currency", "المبلغ بعملة الدفع", type="number", field="pay_amount", default=False),
        Col("fx_rate", "Rate to USD", "سعر الصرف للدولار", type="number", field="fx_rate", default=False),
        Col("fx_date", "Rate date", "تاريخ السعر", type="date", field="fx_date", default=False),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(Payment, "status")),
        # D17: when the money actually arrived, and what the reconciliation says about it
        Col("executed", "Executed", "تاريخ التنفيذ", type="datetime", field="succeeded_at"),
        Col("recon", "Reconciliation", "المطابقة", type="status",
            annot=_recon_state("payments.payment", by_payment=True, done=~Q(status="pending"), void=_payment_void()),
            choices=RECON_STATES, description_en=RECON_DESC[0], description_ar=RECON_DESC[1]),
        Col("events", "Gateway events", "أحداث البوابة", type="int",
            annot=sub_count(PaymentEvent, "payment")),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(Payment, "status")),
               Filter("provider", "Gateway", "بوابة الدفع", "multi", field="provider", choices=choices_of(Payment, "provider")),
               Filter("executed", "Executed between", "تاريخ التنفيذ بين", "daterange", field="succeeded_at"),
               Filter("recon", "Reconciliation", "المطابقة", "multi", field="_a_recon", choices=RECON_STATES)]

    def base_queryset(self):
        return (Payment.objects.select_related("investment__user", "deposit__user", "installment_payment__plan__investor")
                .annotate(_payer_id=_payment_payer("id")))


DEPOSIT_METHODS = {"card": ("Card", "بطاقة"), "crypto": ("Crypto", "عملات رقمية"), "bank": ("Bank transfer", "تحويل بنكي")}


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
        Col("method", "Method", "الطريقة", type="status", field="payment_method", choices=DEPOSIT_METHODS),
        Col("target", "Credited to", "يضاف إلى", type="status", field="target", choices=choices_of(Deposit, "target")),
        Col("amount", "Amount (USD)", "المبلغ (دولار)", type="money", field="amount", agg="sum",
            description_en="What is (or was) credited to the wallet — for crypto, what actually arrived.",
            description_ar="ما يُضاف (أو أُضيف) إلى المحفظة — للكريبتو: ما وصل فعلياً."),
        Col("currency", "Paid in", "عملة الدفع", annot=Upper(Coalesce(
            Subquery(Payment.objects.filter(deposit=OuterRef("pk")).exclude(pay_currency="")
                     .order_by("-created_at").values("pay_currency")[:1]), Value("USD"), output_field=CharField())),
            description_en="The currency the client paid in (the coin, for crypto); the wallet is credited in USD.",
            description_ar="العملة التي دفع بها العميل (العملة الرقمية في حالة الكريبتو)؛ وتُضاف إلى المحفظة بالدولار."),
        Col("reference", "Payment reference", "مرجع الدفع", annot=Coalesce(
            NullIf(F("reference"), Value("")),
            Subquery(Payment.objects.filter(deposit=OuterRef("pk")).order_by("-created_at").annotate(
                _r=Coalesce(NullIf(F("stripe_payment_intent_id"), Value("")), NullIf(F("nowpayments_payment_id"), Value("")),
                            output_field=CharField())).values("_r")[:1]), output_field=CharField()),
            description_en="The bank transfer reference, or the card / crypto gateway's reference.",
            description_ar="مرجع التحويل البنكي، أو مرجع بوابة البطاقة أو الكريبتو."),
        Col("payment", "Gateway payment", "دفعة البوابة", type="ref", default=False, link=("payment", "_pay_id"),
            value=lambda o: _ref_of("payments.payment", o._pay_id)),
        Col("account", "Platform account", "حساب المنصة", field="platform_account__label", category="bank",
            link=("platform_account", "platform_account_id")),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(Deposit, "status")),
        Col("credited_at", "Credited", "تاريخ الإضافة", type="datetime", field="credited_at"),
        Col("recon", "Reconciliation", "المطابقة", type="status", choices=RECON_STATES,
            annot=_recon_state("wallets.deposit", bank_method="payment_method", done=Q(credited=True),
                               void=Q(status="failed", credited=False)),
            description_en=RECON_DESC[0], description_ar=RECON_DESC[1]),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(Deposit, "status")),
               Filter("method", "Method", "الطريقة", "multi", field="payment_method", choices=DEPOSIT_METHODS),
               Filter("credited_on", "Credited between", "تاريخ الإضافة بين", "daterange", field="credited_at"),
               Filter("recon", "Reconciliation", "المطابقة", "multi", field="_a_recon", choices=RECON_STATES)]

    def base_queryset(self):
        return Deposit.objects.select_related("user", "platform_account").annotate(_pay_id=Subquery(
            Payment.objects.filter(deposit=OuterRef("pk")).order_by("-created_at").values("pk")[:1]))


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
        Col("amount", "Amount", "المبلغ", type="money", field="amount", agg="sum", total_within="currency",
            currency_field="currency"),
        Col("currency", "Currency", "العملة", field="currency"),
        Col("method", "Method", "الطريقة", type="status", field="method", choices=choices_of(Withdrawal, "method")),
        Col("destination", "Account used", "الحساب المستخدم", field="destination_label", category="bank",
            link=("bank_account", "bank_account_id"),
            description_en="The client's account the money was sent to (opens the registered account).",
            description_ar="حساب العميل الذي أُرسلت إليه الأموال (يفتح الحساب المسجل)."),
        Col("bank", "Bank", "البنك", field="bank_account__bank_name", category="bank", default=False),
        Col("speed", "Speed", "السرعة", type="status", field="speed", default=False,
            choices={"standard": ("Standard", "عادي"), "instant": ("Instant (to a debit card)", "فوري (إلى بطاقة خصم)")}),
        Col("fee", "Fee (USD)", "الرسوم (دولار)", type="money", field="fee_amount", default=False),
        Col("status", "Status", "الحالة", type="status", field="status", choices=choices_of(Withdrawal, "status")),
        Col("processed", "Executed", "تاريخ التنفيذ", type="datetime", field="processed_at"),
        Col("payout_ref", "Bank / transfer reference", "مرجع التحويل", field="payout_reference", category="bank"),
        Col("platform_account", "Paid from", "مدفوع من", field="platform_account__label", category="bank",
            link=("platform_account", "platform_account_id"),
            description_en="The platform bank account the transfer left from (bank transfers only).",
            description_ar="حساب المنصة البنكي الذي خرج منه التحويل (للتحويلات البنكية فقط)."),
        Col("failure", "Failure reason", "سبب الفشل", field="failure_reason", default=False),
        Col("recon", "Reconciliation", "المطابقة", type="status",
            annot=_recon_state("wallets.withdrawal", bank_method="method", done=Q(status="completed"),
                               void=Q(status="failed")),
            choices=RECON_STATES, description_en=RECON_DESC[0], description_ar=RECON_DESC[1]),
    ]
    filters = [Filter("status", "Status", "الحالة", "multi", field="status", choices=choices_of(Withdrawal, "status")),
               Filter("method", "Method", "الطريقة", "multi", field="method", choices=choices_of(Withdrawal, "method")),
               # D17: paid-out money is dated by when it was executed, not requested
               Filter("executed", "Executed between", "تاريخ التنفيذ بين", "daterange", field="processed_at"),
               Filter("recon", "Reconciliation", "المطابقة", "multi", field="_a_recon", choices=RECON_STATES)]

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
        Col("role", "Account role", "نوع الحساب", type="status", field="user__profile__role",
            choices=choices_of(Profile, "role")),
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
        Col("currency", "Currency", "العملة", field="currency"),
        Col("address", "Blockchain wallet", "محفظة البلوكشين", type="address", field="user__wallet__wallet_address",
            link=("chain_wallet", "user__wallet__id")),
        Col("network", "Network", "الشبكة", type="status", field="user__wallet__network", choices=NETWORKS,
            default=False),
    ]
    filters = [Filter("currency", "Currency", "العملة", "multi", field="currency", choices=lambda: {
                   c: (c, c) for c in UserBalance.objects.order_by().values_list("currency", flat=True).distinct()}),
               Filter("nonzero", "With a balance", "لديها رصيد", "bool",
                      # money held for a pending withdrawal is still the client's: count it too
                      apply=lambda qs, v: qs.filter(Q(current_balance__gt=0) | Q(reserved__gt=0))
                      if v in (True, "true", "1") else qs)]

    def base_queryset(self):
        return UserBalance.objects.select_related("user", "user__profile", "user__wallet")


def _source_words(sources) -> dict:
    from apps.reports.labels import SOURCE_LABELS, SOURCE_LABELS_AR

    from .helpers import AR, value_en

    return {s: (SOURCE_LABELS.get(s) or value_en(s), SOURCE_LABELS_AR.get(s) or AR.get(s) or value_en(s))
            for s in sorted(sources) if s}


def _known_sources():
    from apps.reports.labels import SOURCE_LABELS

    return set(SOURCE_LABELS) | {"balance_adjustment", "manual_settlement", "family_allocation", "dev_fund", "test"}


# M10-C2: every wallet operation in words — the names the client sees on their own receipts
ENTRY_SOURCES = _source_words(_known_sources())


def entry_source_choices() -> dict:
    return _source_words(_known_sources() | set(
        BalanceTransaction.objects.order_by().values_list("source", flat=True).distinct()))


def _by_source(label, qs, value):
    """The value `value` of the record an entry links to — when it links to a `label` record."""
    if isinstance(qs, type):
        qs = qs.objects.all()
    # every linked record has a UUID key and ledger.attach writes str(pk): cast the entry's side, so the
    # lookup uses the linked table's primary key index
    sub = qs.filter(pk=Cast(OuterRef("source_id"), UUIDField())).values(value)[:1]
    return When(source_type=label, then=Subquery(sub))


def _entry_record_status():
    """M10-C3: the status of the operation that created the entry (a withdrawal still pending, a transfer
    delivered…) — the entry itself is posted once written."""
    from apps.control.models import ApprovalRequest
    from apps.distributions.models import Distribution, DistributionPayout
    from apps.lp.models import LPMarketListing
    from apps.secondary_market.models import SecondaryMarketListing
    from apps.transfers.models import UnitTransfer

    return Case(
        _by_source("wallets.withdrawal", Withdrawal, "status"),
        _by_source("wallets.deposit", Deposit, "status"),
        _by_source("payments.payment", Payment, "status"),
        _by_source("investments.investment", Investment, "payment_status"),
        _by_source("installments.installmentpayment", InstallmentPayment, "status"),
        _by_source("secondary_market.secondarymarketlisting", SecondaryMarketListing, "status"),
        _by_source("lp.lpmarketlisting", LPMarketListing, "status"),
        _by_source("transfers.unittransfer", UnitTransfer, "status"),
        _by_source("distributions.distribution", Distribution, "status"),
        _by_source("distributions.distributionpayout", DistributionPayout, "distribution__status"),
        _by_source("control.approvalrequest", ApprovalRequest, "status"),
        default=Value(None), output_field=CharField())


class _LazyStatuses(dict):
    """The statuses an entry's operation can have — every model `_entry_record_status` reads — named in both
    languages; read on first use (the models' choices are loaded by then)."""

    def _fill(self):
        if not dict.__len__(self):
            from apps.control.models import ApprovalRequest
            from apps.distributions.models import Distribution
            from apps.lp.models import LPMarketListing
            from apps.secondary_market.models import SecondaryMarketListing
            from apps.transfers.models import UnitTransfer

            for model, f in ((Withdrawal, "status"), (Deposit, "status"), (Payment, "status"),
                             (Investment, "payment_status"), (InstallmentPayment, "status"),
                             (SecondaryMarketListing, "status"), (LPMarketListing, "status"), (UnitTransfer, "status"),
                             (Distribution, "status"), (ApprovalRequest, "status")):
                for k, v in choices_of(model, f).items():
                    self.setdefault(k, v)
        return self

    def get(self, k, default=None):
        return dict.get(self._fill(), k, default)

    def __getitem__(self, k):
        return dict.__getitem__(self._fill(), k)

    def __contains__(self, k):
        return dict.__contains__(self._fill(), k)

    def __iter__(self):
        return dict.__iter__(self._fill())

    def __len__(self):
        return dict.__len__(self._fill())

    def items(self):
        return dict.items(self._fill())

    def keys(self):
        return dict.keys(self._fill())

    def values(self):
        return dict.values(self._fill())


def _entry_property():
    """M10-T: the property the entry's operation was about (none for top-ups and withdrawals)."""
    from apps.distributions.models import Distribution, DistributionPayout
    from apps.lp.models import LPMarketListing
    from apps.secondary_market.models import SecondaryMarketListing
    from apps.transfers.models import UnitTransfer

    return Case(
        _by_source("investments.investment", Investment, "property__name"),
        _by_source("installments.installmentpayment", InstallmentPayment, "plan__property__name"),
        _by_source("payments.payment", Payment.objects.annotate(
            _pn=Coalesce("installment_payment__plan__property__name", "investment__property__name")), "_pn"),
        _by_source("secondary_market.secondarymarketlisting", SecondaryMarketListing, "property_name"),
        _by_source("lp.lpmarketlisting", LPMarketListing, "property_name"),
        _by_source("transfers.unittransfer", UnitTransfer.objects.annotate(_pn=Coalesce(
            NullIf("property_name", Value("")),
            Subquery(Property.objects.filter(slug=OuterRef("property_slug")).values("name")[:1]))), "_pn"),
        _by_source("distributions.distributionpayout", DistributionPayout, "distribution__property_name"),
        _by_source("distributions.distribution", Distribution, "property_name"),
        default=Value(None), output_field=CharField())


def _other(a, b):
    """The party on the other side of a two-party record: `b` when the wallet's owner is `a`, else `a`."""
    return Case(When(**{f"{a}_id": OuterRef("balance__user_id")}, then=F(f"{b}__email")),
                default=F(f"{a}__email"), output_field=CharField())


def _entry_counterparty():
    """M10-T: who was on the other side — the buyer of a sale, the seller of a purchase, the recipient of a
    gift, the provider who bought a request, the investor whose purchase paid an owner or a broker."""
    from apps.lp.models import LPMarketListing
    from apps.secondary_market.models import SecondaryMarketListing
    from apps.transfers.models import UnitTransfer

    return NullIf(Case(
        _by_source("investments.investment", Investment, "user__email"),
        _by_source("installments.installmentpayment", InstallmentPayment.objects.annotate(_o=_installment_payer()),
                   "_o"),
        _by_source("secondary_market.secondarymarketlisting",
                   SecondaryMarketListing.objects.annotate(_o=_other("seller", "buyer")), "_o"),
        _by_source("lp.lpmarketlisting", LPMarketListing.objects.annotate(_o=_other("seller", "lp__user")), "_o"),
        _by_source("transfers.unittransfer", UnitTransfer.objects.annotate(_o=_other("sender", "recipient")), "_o"),
        default=Value(None), output_field=CharField()), F("balance__user__email"), output_field=CharField())


@register
class WalletEntries(Dataset):
    key, en, ar, module, entity = "wallet_entries", "Wallet entries", "قيود المحافظ", "M10", "entry"
    description_en = "Every credit and debit on a client wallet, linked to the transaction that created it."
    description_ar = "كل قيد دائن ومدين في محفظة عميل، مربوط بالعملية التي أنشأته."
    date_field = "created_at"
    party_field = "balance__user"
    test_field = "balance__user__is_test"
    property_q = staticmethod(lambda props: _wallet_entry_property_q(props))
    default_sort = "-created_at"
    search_fields = ("reference", "memo", "balance__user__email", "source")
    columns = [
        ref_col("entry"),
        Col("date", "Date", "التاريخ", type="datetime", field="created_at"),
        Col("party", "Account", "الحساب", field="balance__user__email", category="personal",
            link=("investor", "balance__user_id")),
        Col("type", "Credit / debit", "دائن / مدين", type="status", field="entry_type",
            choices=choices_of(BalanceTransaction, "entry_type")),
        Col("source", "Operation", "نوع العملية", type="status", field="source", choices=ENTRY_SOURCES),
        Col("amount", "Amount", "المبلغ", type="money", field="amount", currency_field="currency"),
        Col("signed", "Signed amount", "المبلغ بالإشارة", type="money", agg="sum", annot=Case(
            When(entry_type="debit", then=-F("amount")), default=F("amount"), output_field=MONEY), default=False,
            total_within="currency", currency_field="currency"),
        Col("currency", "Currency", "العملة", field="currency", default=False),
        Col("balance_after", "Balance after", "الرصيد بعد القيد", type="money", field="balance_after",
            currency_field="currency"),
        Col("status", "Entry status", "حالة القيد", type="status", field="status",
            choices=choices_of(BalanceTransaction, "status"), default=False,
            description_en="Posted once written; an entry is never edited — a correction is a new entry.",
            description_ar="يُرحّل القيد عند كتابته ولا يُعدّل — التصحيح يكون بقيد جديد."),
        Col("linked", "Created by", "أنشأتها العملية", type="ref", value=lambda o: _linked_ref(o),
            link=("record", "pk")),
        Col("record_status", "Operation status", "حالة العملية", type="status", annot=_entry_record_status(),
            choices=_LazyStatuses(),
            description_en="The status of the operation that created the entry (e.g. a withdrawal still pending).",
            description_ar="حالة العملية التي أنشأت القيد (مثل طلب سحب ما زال قيد الانتظار)."),
        Col("property", "Property", "العقار", annot=_entry_property()),
        Col("counterparty", "Counterparty", "الطرف المقابل", category="personal", annot=_entry_counterparty(),
            description_en="The other side of the operation: the buyer of a sale, the seller of a purchase, the "
                           "recipient of a gift, the investor whose purchase paid a commission or an owner.",
            description_ar="الطرف الآخر في العملية: المشتري في البيع، والبائع في الشراء، والمستلم في الهدية، "
                           "والمستثمر الذي دفعت عملية شرائه عمولة أو مستحقات مالك."),
        Col("memo", "Description", "الوصف", field="memo", category="personal"),
    ]
    filters = [
        Filter("type", "Credit / debit", "دائن / مدين", "multi", field="entry_type",
               choices=choices_of(BalanceTransaction, "entry_type")),
        Filter("source", "Operation", "نوع العملية", "multi", field="source", choices=entry_source_choices),
        Filter("currency", "Currency", "العملة", "multi", field="currency", choices=lambda: {
            c: (c, c) for c in BalanceTransaction.objects.order_by().values_list("currency", flat=True).distinct()}),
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


def _held_units_of(qs, slug):
    """The holdings a property's "current holders" counts: units of it in a wallet now."""
    return qs.filter(property_id=slug, status="active", token_amount__gt=0)


@register
class Holdings(Dataset):
    key, en, ar, module, entity = "holdings", "Holdings", "الحيازات", "M11", "holding"
    pin_hooks = {"held_units_of": _held_units_of}
    pin_labels = {"held_units_of": ("Units held now in", "الوحدات المملوكة حالياً في", lambda v: property_names(slug=v))}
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
        # an investor, or a liquidity provider holding units bought on the LP market
        Col("holder_role", "Account role", "نوع الحساب", type="status", field="wallet__user__profile__role",
            choices=choices_of(Profile, "role")),
        Col("property", "Property", "العقار", field="property_name", link=("property_slug", "property_id")),
        Col("units", "Units", "الوحدات", type="int", field="token_amount", agg="sum"),
        Col("locked", "Locked units", "الوحدات المقفلة", type="int", field="locked_amount", agg="sum"),
        # A9: valued at today's unit price (the stored token_value_usd is refreshed only on some
        # events and is 0 for most units)
        Col("value", "Value at current price (USD)", "القيمة بالسعر الحالي (دولار)", type="money", agg="sum",
            annot=ExpressionWrapper(F("token_amount") * Coalesce(Subquery(
                Property.objects.filter(slug=OuterRef("property_id")).values("token_price")[:1]), Value(0),
                output_field=DecimalField(max_digits=12, decimal_places=2)),
                output_field=DecimalField(max_digits=24, decimal_places=2)),
            description_en="Units × the property's current unit price.",
            description_ar="الوحدات × سعر الوحدة الحالي للعقار."),
        Col("developer", "Developer", "المطور", annot=Subquery(
            Property.objects.filter(slug=OuterRef("property_id")).values(
                _dev=Coalesce(NullIf(F("developer_account__company_name"), Value("")), F("developer_account__contact_name"), output_field=CharField()))[:1]),
            default=False),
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
    description_en = ("Movements recorded on the blockchain (mints and transfers), each with the purchase, deal "
                      "or transfer it belongs to. Settlements made in the platform ledger only (no contract yet) "
                      "are not chain transactions and are not listed here.")
    description_ar = ("الحركات المسجلة على البلوكشين (إصدار ونقل)، كل منها مع عملية الشراء أو الصفقة أو التحويل "
                      "التابعة لها. التسويات التي تمت في سجل المنصة فقط (بدون عقد بعد) ليست معاملات بلوكشين ولا تظهر هنا.")
    search_fields = ("tx_hash", "wallet__wallet_address", "wallet__user__email", "token_symbol", "counterparty",
                     "contract_address", "property_slug")
    columns = [
        Col("date", "Date", "التاريخ", type="datetime", field="created_at"),
        Col("hash", "Transaction id", "معرف المعاملة", type="hash", field="tx_hash"),
        Col("type", "Operation", "العملية", type="status", field="tx_type",
            choices={"mint": ("Issue", "إصدار"), "transfer": ("Transfer", "نقل")}),
        Col("direction", "Direction", "الاتجاه", type="status", field="direction",
            choices={"in": ("Received", "وارد"), "out": ("Sent", "صادر")}),
        Col("wallet", "Wallet", "المحفظة", type="address", field="wallet__wallet_address"),
        Col("party", "Account", "الحساب", field="wallet__user__email", category="personal",
            link=("investor", "wallet__user_id")),
        Col("counterparty", "Other wallet", "المحفظة الأخرى", type="address", field="counterparty"),
        # the property's name (its internal key — "1" for an early property — said nothing to a reader); the
        # key itself when no property has it any more
        Col("property", "Property", "العقار", annot=Coalesce(Subquery(
            Property.objects.filter(slug=OuterRef("property_slug")).values("name")[:1]),
            NullIf(F("property_slug"), Value(""))),
            link=("property_slug", "property_slug")),
        Col("symbol", "Token", "الرمز", field="token_symbol"),
        Col("units", "Units", "الوحدات", type="int", field="units", agg="sum"),
        Col("amount", "Value (USD)", "القيمة (دولار)", type="money", field="amount"),
        Col("linked", "Belongs to", "تابعة لـ", type="ref", value=lambda o: _linked_ref(o),
            link=("chain_record", "pk")),
        Col("contract", "Contract", "العقد", type="address", field="contract_address", default=False),
        Col("status", "Status", "الحالة", type="status", field="status",
            choices={"confirmed": ("Confirmed", "مؤكدة"), "pending": ("Pending", "قيد الانتظار"),
                     "failed": ("Failed", "فشلت")}),
        Col("block", "Block", "الكتلة", type="int", field="block_number", default=False),
        Col("chain", "Chain", "الشبكة", type="int", field="chain_id", default=False),
    ]
    filters = [Filter("type", "Operation", "العملية", "multi", field="tx_type", choices=lambda: {
        s: (value_en(s), AR.get(s) or value_en(s))
        for s in WalletTransaction.objects.order_by().values_list("tx_type", flat=True).distinct()}),
        Filter("status", "Status", "الحالة", "multi", field="status", choices=lambda: {
            s: (value_en(s), AR.get(s) or value_en(s))
            for s in WalletTransaction.objects.order_by().values_list("status", flat=True).distinct()}),
        Filter("property", "Property", "العقار", "choice", field="property_slug", choices=lambda: {
            p.slug: (p.name, p.name_ar or p.name) for p in Property.objects.only("slug", "name", "name_ar")}),
        Filter("unlinked", "Not linked to a record", "غير مربوطة بعملية", "bool",
               apply=lambda qs, v: qs.filter(source_type="") if v in (True, "true", "1") else qs)]

    chain_field = "chain_id"

    def base_queryset(self):
        # Only real chain transactions: an off-chain settlement carries the "offchain:<id>" marker.
        return WalletTransaction.objects.select_related("wallet__user").exclude(tx_hash__startswith="offchain:")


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
        Col("network", "Network", "الشبكة", type="status", field="network", choices=NETWORKS),
        Col("type", "Type", "النوع", type="status", field="wallet_type", choices=WALLET_TYPES),
        Col("holdings", "Properties held", "العقارات المملوكة", type="int",
            annot=sub_count(OwnershipToken, "wallet", status="active", token_amount__gt=0)),
        Col("units", "Units held", "الوحدات المملوكة", type="int", agg="sum", annot=sub_sum(
            OwnershipToken, "wallet", "token_amount", out=IntegerField(), status="active")),
        Col("txs", "Transactions", "المعاملات", type="int", annot=sub_count(
            WalletTransaction, "wallet", q=~Q(tx_hash__startswith="offchain:"))),
        Col("created", "Created", "تاريخ الإنشاء", type="datetime", field="created_at"),
    ]
    filters = []

    def base_queryset(self):
        return UserWallet.objects.select_related("user")


@register
class ChainReads(Dataset):
    """M10-C5 / S4: the units each client wallet holds on a property's contract, as the last on-chain check
    read them, against the platform's internal record — the digital side, kept apart from the money."""
    key, en, ar, module, entity = "chain_reads", "Units: record vs blockchain", "الوحدات: السجل مقابل البلوكشين",         "M10", "chain_read"
    description_en = ("Per wallet and property: the units in the platform's record and the units the last on-chain "
                      "check read on the property's contract. Listed units may sit in escrow, so either the full or "
                      "the unlocked number matches.")
    description_ar = ("لكل محفظة وعقار: الوحدات في سجل المنصة والوحدات التي قرأها آخر فحص على العقد الذكي للعقار. "
                      "الوحدات المعروضة للبيع قد تكون محجوزة في الضمان، لذا يُعد مطابقاً العدد الكامل أو غير المقفل.")
    date_field = "read_at"
    party_field = "wallet__user"
    test_field = "wallet__user__is_test"
    default_sort = "matches"
    search_fields = ("wallet__user__email", "wallet__wallet_address", "property_slug")
    columns = [
        Col("party", "Owner", "المالك", field="wallet__user__email", category="personal",
            link=("investor", "wallet__user_id")),
        Col("wallet", "Blockchain wallet", "محفظة البلوكشين", type="address", field="wallet__wallet_address",
            category="personal", link=("chain_wallet", "wallet_id")),
        Col("property", "Property", "العقار", annot=Subquery(
            Property.objects.filter(slug=OuterRef("property_slug")).values("name")[:1]),
            link=("property_slug", "property_slug")),
        Col("record", "Units in the record", "الوحدات في السجل", type="int", field="units_record", agg="sum"),
        Col("free", "Of which unlocked", "منها غير المقفلة", type="int", field="units_free", default=False),
        Col("onchain", "Units on the blockchain", "الوحدات على البلوكشين", type="int", field="units_onchain",
            agg="sum"),
        Col("difference", "Difference", "الفرق", type="int", agg="sum", annot=ExpressionWrapper(
            F("units_onchain") - F("units_record"), output_field=IntegerField())),
        Col("matches", "Matches", "مطابق", type="bool", field="matches"),
        Col("contract", "Contract", "العقد", type="address", field="contract", default=False),
        Col("read_at", "Read on", "تاريخ القراءة", type="datetime", field="read_at"),
    ]
    filters = [Filter("matches", "Matches", "مطابق", "bool", field="matches"),
               Filter("property", "Property", "العقار", "choice", field="property_slug", choices=lambda: {
                   p.slug: (p.name, p.name_ar or p.name) for p in Property.objects.only("slug", "name", "name_ar")})]

    def base_queryset(self):
        from apps.control.models import ChainBalanceRead

        return ChainBalanceRead.objects.select_related("wallet__user")
