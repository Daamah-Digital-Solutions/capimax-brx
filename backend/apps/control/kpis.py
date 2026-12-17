"""
The 36 KPIs of the proposal (§04), each defined ONCE on top of a dataset (P-02):

    KPI = a measure (count / distinct / sum / avg) of a dataset under fixed filters
          [÷ another such measure, for rates]

so the number on the dashboard, the list it opens (drill-down = the same dataset + the same
filters + the same period) and any export of that list always agree. Unique parties are
counted with COUNT(DISTINCT …) inside the KPI's scope (P-03). Test accounts are excluded
(DF-18). The staff member's grant applies — a figure the role may not see is not computed.

Period modes:
    flow      — what happened in the period (dates inside it)
    stock_to  — the position at the end of the period (everything dated up to its end)
    stock     — the position now (a balance, an open list) — the period does not apply
"""
from __future__ import annotations

import contextvars
import copy
import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.utils import timezone

from .datasets import base as ds_base

FINANCIAL_EXCEPTIONS = ["unlinked_payment", "unmatched_withdrawal", "amount_mismatch", "ledger_diff",
                        "duplicate_event", "reversed_payment", "bank_unmatched", "settlement_failed",
                        "bank_missing", "bank_no_account", "unhandled_event", "double_charge"]
# D19: an open exception the last check no longer finds is not counted as a live problem.
STILL_OPEN = {"open_only": True, "still_present": True}
STILL_OPEN_FIN = {**STILL_OPEN, "kind": FINANCIAL_EXCEPTIONS}


@dataclass(frozen=True)
class Spec:
    dataset: str
    fn: str = "count"              # count | distinct | sum | avg
    column: str | None = None
    params: dict = field(default_factory=dict)
    mode: str = "flow"             # flow | stock_to | stock
    period_filter: str | None = None  # a daterange filter that receives the period (else date_field)


@dataclass(frozen=True)
class Kpi:
    code: str
    group: str
    en: str
    ar: str
    def_en: str
    def_ar: str
    unit: str                      # count | money | percent | hours | days
    num: Spec
    den: Spec | None = None        # rate = num / den × 100
    breakdown: str | None = None   # group the numerator by this column (e.g. fees by source)
    extra: Spec | None = None      # a second figure shown under the KPI (e.g. the value of the count)
    extra_unit: str = "money"
    extra_label: tuple = ("", "")  # (en, ar) what the second figure is, shown beside it
    plus: tuple = ()               # ((en, ar, Spec), …) further parts added to the numerator (shown as parts)
    num_part: tuple = ("", "")     # (en, ar) name of the numerator itself when it is shown as a part
    source_text: tuple = ()        # (en, ar) the source in words when it is more than the list counted

    @property
    def source(self):
        return self.num.dataset


GROUPS = {
    "growth": ("Growth", "النمو"),
    "sales": ("Sales", "المبيعات"),
    "collection": ("Collection", "التحصيل"),
    "trading": ("Trading & liquidity", "التداول والسيولة"),
    "finance": ("Revenue & finance", "الإيرادات والمالية"),
    "quality": ("Quality & operations", "الجودة والعمليات"),
    "costs": ("Costs & commitments", "التكاليف والالتزامات"),
}

DONE = {"status": ["completed"]}
PRIMARY_DONE = {"filters": {"status": ["completed"], "primary": True}}

KPIS: list[Kpi] = [
    # ---------------------------------------------------------------- growth
    Kpi("K-01", "growth", "Registered investors", "المستثمرون المسجلون",
        "Investor accounts registered up to the end of the period (each person once).",
        "حسابات المستثمرين المسجلة حتى نهاية الفترة (كل شخص مرة واحدة).", "count",
        Spec("investors", mode="stock_to")),
    Kpi("K-02", "growth", "Completed verification", "أكملوا التحقق",
        "Investors whose identity verification is approved, up to the end of the period.",
        "المستثمرون المعتمد تحققهم من الهوية حتى نهاية الفترة.", "count",
        Spec("investors", params={"filters": {"kyc": ["approved"]}}, mode="stock_to", period_filter="verified_on")),
    Kpi("K-03", "growth", "Completed first purchase", "أتموا أول شراء",
        "Investors with at least one completed purchase (primary or secondary market), up to the end of the period.",
        "المستثمرون الذين أتموا عملية شراء واحدة على الأقل (أولية أو من السوق) حتى نهاية الفترة.", "count",
        Spec("investors", params={"filters": {"buyer": True}}, mode="stock_to")),
    Kpi("K-04", "growth", "Current unit holders", "حملة الوحدات حالياً",
        "Investors holding at least one unit right now.", "المستثمرون الذين يملكون وحدة واحدة على الأقل الآن.",
        "count", Spec("investors", params={"filters": {"holder": True}}, mode="stock")),
    Kpi("K-05", "growth", "Active investors in period", "المستثمرون النشطون في الفترة",
        "Verified investors holding at least one unit at the end of the period, or who bought or sold "
        "(primary, secondary or liquidity market) during it. Each investor is counted once. For a period that "
        "has ended, the units held are read from the closing snapshot of its last day; without one the figure "
        "is unavailable.",
        "المستثمرون الذين أكملوا التحقق ويملكون حصة واحدة على الأقل في نهاية الفترة، أو نفذوا عملية شراء أو "
        "بيع (أولية أو في السوق الثانوي أو سوق السيولة) خلالها. يُحسب كل مستثمر مرة واحدة. لفترة انتهت تُقرأ "
        "الحيازات من لقطة إقفال يومها الأخير، ودونها يكون الرقم غير متاح.", "count",
        Spec("investors", mode="flow", period_filter="active"),
        # K-DEF: the proposal's own example — source "holdings & transactions"
        source_text=("Holdings and transactions — each investor's holdings (the closing snapshot for an ended "
                     "period) and purchases and sales (primary, secondary, liquidity market); counted on "
                     "Investors (M02)",
                     "الحيازات والمعاملات — حيازات كل مستثمر (لقطة الإقفال لفترة انتهت) وعمليات شرائه وبيعه "
                     "(أولية وثانوية وسوق السيولة)؛ ويُعدّ على قائمة المستثمرين (M02)")),
    Kpi("K-06", "growth", "Repeat purchase rate", "معدل تكرار الشراء",
        "Investors who bought more than once ÷ investors who bought at least once.",
        "المستثمرون الذين اشتروا أكثر من مرة ÷ المستثمرون الذين اشتروا مرة على الأقل.", "percent",
        Spec("investors", params={"filters": {"repeat": True}}, mode="stock_to"),
        den=Spec("investors", params={"filters": {"buyer": True}}, mode="stock_to")),
    # ---------------------------------------------------------------- sales
    Kpi("K-07", "sales", "Primary sales", "المبيعات الأولية",
        "Value of units sold by the platform in completed primary purchases in the period (fees excluded).",
        "قيمة الوحدات المباعة من المنصة في عمليات الشراء الأولية المكتملة خلال الفترة (بدون الرسوم).", "money",
        Spec("purchases", "sum", "value", PRIMARY_DONE, period_filter="sold_on")),
    Kpi("K-08", "sales", "Units sold", "الوحدات المباعة",
        "Units sold in completed primary purchases in the period.",
        "الوحدات المباعة في عمليات الشراء الأولية المكتملة خلال الفترة.", "count",
        Spec("purchases", "sum", "units", PRIMARY_DONE, period_filter="sold_on")),
    Kpi("K-09", "sales", "Average investment value", "متوسط قيمة الاستثمار",
        "Average value of a completed primary purchase in the period.",
        "متوسط قيمة عملية الشراء الأولية المكتملة خلال الفترة.", "money",
        Spec("purchases", "avg", "value", PRIMARY_DONE, period_filter="sold_on")),
    Kpi("K-10", "sales", "Offering completion rate", "نسبة اكتمال الطرح",
        "Units sold ÷ units offered, across published properties.",
        "الوحدات المباعة ÷ الوحدات المطروحة في العقارات المنشورة.", "percent",
        Spec("properties", "sum", "sold", {"filters": {"published": True}}, mode="stock"),
        den=Spec("properties", "sum", "supply", {"filters": {"published": True}}, mode="stock")),
    Kpi("K-11", "sales", "Value of contracted properties", "قيمة العقارات المتعاقد عليها",
        "Approved value of every property on the platform (USD).", "القيمة المعتمدة لكل العقارات على المنصة (دولار).",
        "money", Spec("properties", "sum", "value", mode="stock")),
    Kpi("K-12", "sales", "Offering value", "قيمة الطرح",
        "Units offered × unit price, for published properties.", "الوحدات المطروحة × سعر الوحدة للعقارات المنشورة.",
        "money", Spec("properties", "sum", "offering_value", {"filters": {"published": True}}, mode="stock")),
    # ---------------------------------------------------------------- collection
    # A14 (client definition): total collection = every amount received from investors for their
    # units — full purchases and down payments when the purchase completes, installments when paid —
    # with installments alone shown beside it. Unit value, fees excluded (they are K-25 revenue).
    Kpi("K-13", "collection", "Collection in period", "التحصيل خلال الفترة",
        "Everything investors paid for units in the period: full purchases and down payments, plus installments "
        "paid (fees excluded). Installments alone are shown beside it.",
        "كل ما دفعه المستثمرون مقابل الوحدات خلال الفترة: المشتريات الكاملة والدفعات المقدمة، مع الأقساط المسددة "
        "(دون الرسوم). وتظهر الأقساط وحدها بجانبه.", "money",
        Spec("purchases", "sum", "upfront", {"filters": {**DONE, "issued_here": True}}, period_filter="sold_on"),
        num_part=("Paid at purchase", "المدفوع عند الشراء"),
        plus=(("Installments paid", "الأقساط المسددة",
               Spec("installments", "sum", "amount", {"filters": {"status": ["paid"]}}, period_filter="paid_on")),),
        extra=Spec("installments", "sum", "amount", {"filters": {"status": ["paid"]}}, period_filter="paid_on"),
        extra_label=("installments only", "الأقساط وحدها")),
    Kpi("K-14", "collection", "Outstanding installments", "الأقساط القائمة",
        "Installments not paid yet (due later or overdue), now.", "الأقساط غير المسددة (المستحقة لاحقاً أو المتأخرة) الآن.",
        "money", Spec("installments", "sum", "amount", {"filters": {"outstanding": True}}, mode="stock")),
    Kpi("K-15", "collection", "Overdue installments", "الأقساط المتأخرة",
        "Installments past their due date and not paid, now.", "الأقساط التي تجاوزت تاريخ استحقاقها ولم تسدد، الآن.",
        "money", Spec("installments", "sum", "amount", {"filters": {"overdue": True}}, mode="stock"),
        extra=Spec("installments", params={"filters": {"overdue": True}}, mode="stock"), extra_unit="count",
        extra_label=("overdue installments", "قسط متأخر")),
    Kpi("K-16", "collection", "Default rate", "معدل التعثر",
        "Overdue installments ÷ outstanding installments (value).", "الأقساط المتأخرة ÷ الأقساط القائمة (بالقيمة).",
        "percent", Spec("installments", "sum", "amount", {"filters": {"overdue": True}}, mode="stock"),
        den=Spec("installments", "sum", "amount", {"filters": {"outstanding": True}}, mode="stock")),
    Kpi("K-17", "collection", "Expected collection", "التحصيل المتوقع",
        "Installments falling due in the period (paid or not; cancelled ones excluded).",
        "الأقساط المستحقة خلال الفترة (مسددة أو لا، دون الملغاة).", "money",
        Spec("installments", "sum", "amount", {"filters": {"status": ["pending", "paid", "missed"]}})),
    Kpi("K-18", "collection", "Average days overdue", "متوسط أيام التأخير",
        "Average days past due of the overdue installments, now.", "متوسط أيام التأخير للأقساط المتأخرة الآن.", "days",
        Spec("installments", "avg", "days_overdue", {"filters": {"overdue": True}}, mode="stock")),
    # ---------------------------------------------------------------- trading & liquidity
    Kpi("K-19", "trading", "Secondary trade value", "قيمة التداول الثانوي",
        "Full value of the units (units × price) in secondary-market deals completed in the period — installment "
        "positions included at their full value.",
        "القيمة الكاملة للوحدات (الوحدات × السعر) في صفقات السوق الثانوي المكتملة خلال الفترة — مراكز التقسيط بقيمتها الكاملة.",
        "money", Spec("secondary_deals", "sum", "value", {"filters": DONE}, period_filter="completed")),
    Kpi("K-20", "trading", "Units traded", "الوحدات المتداولة",
        "Units changing hands in secondary deals completed in the period.",
        "الوحدات المنتقلة في صفقات السوق الثانوي المكتملة خلال الفترة.", "count",
        Spec("secondary_deals", "sum", "units", {"filters": DONE}, period_filter="completed")),
    Kpi("K-21", "trading", "Offer execution time", "زمن تنفيذ العرض",
        "Average hours from listing to completion of secondary deals completed in the period.",
        "متوسط الساعات من عرض الوحدات حتى إتمام الصفقة في السوق الثانوي خلال الفترة.", "hours",
        Spec("secondary_deals", "avg", "time_to_deal", {"filters": DONE}, period_filter="completed")),
    # M07-C1: the completed deals and the fees they earned, as figures of their own
    Kpi("K-37", "trading", "Completed secondary deals", "صفقات السوق الثانوي المكتملة",
        "Secondary-market deals between investors completed in the period.",
        "صفقات السوق الثانوي بين المستثمرين المكتملة خلال الفترة.", "count",
        Spec("secondary_deals", params={"filters": DONE}, period_filter="completed")),
    Kpi("K-38", "trading", "Secondary trading fees", "رسوم التداول الثانوي",
        "Fees charged on secondary-market deals completed in the period: the buyers' fees and the sellers' fees.",
        "الرسوم المحصلة على صفقات السوق الثانوي المكتملة خلال الفترة: رسوم المشترين ورسوم البائعين.", "money",
        Spec("secondary_deals", "sum", "buyer_fee", {"filters": DONE}, period_filter="completed"),
        plus=(("Sellers' fees", "رسوم البائعين",
               Spec("secondary_deals", "sum", "seller_fee", {"filters": DONE}, period_filter="completed")),),
        num_part=("Buyers' fees", "رسوم المشترين")),
    Kpi("K-22", "trading", "Executed liquidity requests", "طلبات السيولة المنفذة",
        "Sales to liquidity providers completed in the period.", "عمليات البيع لمزودي السيولة المكتملة خلال الفترة.",
        "count", Spec("lp_deals", params={"filters": DONE}, period_filter="completed"),
        extra=Spec("lp_deals", "sum", "value", {"filters": DONE}, period_filter="completed"),
        extra_label=("total value", "القيمة الإجمالية")),
    Kpi("K-23", "trading", "Available liquidity", "السيولة المتاحة",
        "Balances approved liquidity providers hold available to buy units, now.",
        "الأرصدة المتاحة لدى مزودي السيولة المعتمدين لشراء الوحدات الآن.", "money",
        Spec("lps", "sum", "balance", {"filters": {"status": ["approved"]}}, mode="stock")),
    # M08-C5: the liquidity market on its own — requests waiting now, and the fees of those executed
    Kpi("K-39", "trading", "Pending liquidity requests", "طلبات السيولة المعلقة",
        "Exit requests listed and still valid, waiting for a liquidity provider to buy, now.",
        "طلبات التخارج المعروضة والسارية التي تنتظر شراء مزود سيولة الآن.", "count",
        Spec("lp_deals", params={"filters": {"open": True}}, mode="stock"),
        extra=Spec("lp_deals", "sum", "value", {"filters": {"open": True}}, mode="stock"),
        extra_label=("total value", "القيمة الإجمالية")),
    Kpi("K-40", "trading", "Liquidity market fees", "رسوم سوق السيولة",
        "Sellers' fees on exit requests executed by liquidity providers in the period; the providers' share of "
        "them is shown beside.",
        "رسوم البائعين على طلبات التخارج التي نفذها مزودو السيولة خلال الفترة، وتظهر بجانبها حصة المزودين منها.",
        "money", Spec("lp_deals", "sum", "fee", {"filters": DONE}, period_filter="completed"),
        extra=Spec("lp_deals", "sum", "lp_share", {"filters": DONE}, period_filter="completed"),
        extra_label=("to the providers", "للمزودين")),
    Kpi("K-24", "trading", "Settlement time", "زمن التسوية",
        "Average hours from a completed primary purchase to its units being issued, in the period. Resales and "
        "partial plan sales keep the original issue time and are left out; purchases not issued yet are not averaged.",
        "متوسط الساعات من عملية الشراء الأولية المكتملة حتى إصدار وحداتها خلال الفترة. إعادة البيع والبيع الجزئي "
        "للخطط تحتفظ بوقت الإصدار الأصلي فلا تُحتسب؛ والعمليات التي لم تصدر وحداتها بعد لا تدخل في المتوسط.", "hours",
        Spec("purchases", "avg", "settlement_hours", {"filters": {**DONE, "issued_here": True, "minted": True}})),
    # ---------------------------------------------------------------- revenue & finance
    Kpi("K-25", "finance", "Platform revenue", "إيرادات المنصة",
        "Fees and income earned by the platform in the period (its own ledger, separate from client money).",
        "الرسوم والإيرادات التي حققتها المنصة خلال الفترة (دفترها الخاص منفصلاً عن أموال العملاء).", "money",
        Spec("platform_ledger", "sum", "amount", {"filters": {"book": ["revenue"]}})),
    Kpi("K-26", "finance", "Fees by source", "الرسوم حسب المصدر",
        "Platform revenue in the period, split by the operation that earned it.",
        "إيرادات المنصة خلال الفترة موزعة حسب العملية التي حققتها.", "money",
        Spec("platform_ledger", "sum", "amount", {"filters": {"book": ["revenue"]}}), breakdown="category"),
    Kpi("K-27", "finance", "Client money balances", "أرصدة أموال العملاء",
        "Everything clients hold now: investor wallets (available + reserved for withdrawals) and liquidity "
        "providers' balances with their withdrawals not paid yet.",
        "كل ما يملكه العملاء الآن: محافظ المستثمرين (المتاح + المحجوز لطلبات السحب) وأرصدة مزودي السيولة مع "
        "طلبات سحبهم التي لم تُدفع بعد.", "money",
        Spec("wallets", "sum", "available", mode="stock"),
        num_part=("Investor wallets", "محافظ المستثمرين"),
        plus=(("Liquidity providers' balances", "أرصدة مزودي السيولة", Spec("lps", "sum", "balance", mode="stock")),
              ("Liquidity providers' withdrawals not paid yet", "سحوبات مزودي السيولة غير المدفوعة",
               Spec("lp_transactions", "sum", "amount", {"filters": {"held": True}}, mode="stock")))),
    Kpi("K-28", "finance", "Pending withdrawals", "طلبات السحب المعلقة",
        "Withdrawals requested and not paid yet, now — clients' and liquidity providers'.",
        "طلبات السحب المقدمة ولم تُدفع بعد، الآن — للعملاء ولمزودي السيولة.", "money",
        Spec("withdrawals", "sum", "amount", {"filters": {"status": ["pending", "processing"]}}, mode="stock"),
        num_part=("Clients", "العملاء"),
        plus=(("Liquidity providers", "مزودو السيولة",
               Spec("lp_transactions", "sum", "amount", {"filters": {"type": ["withdrawal"],
                                                                    "status": ["pending", "processing"]}}, mode="stock")),),
        extra=Spec("withdrawals", params={"filters": {"status": ["pending", "processing"]}}, mode="stock"),
        extra_unit="count", extra_label=("client requests", "طلب عميل")),
    Kpi("K-29", "finance", "Unreconciled differences", "فروقات غير مطابقة",
        "Open financial reconciliation exceptions still found by the last check, now.",
        "استثناءات المطابقة المالية المفتوحة التي ما زال آخر فحص يجدها، الآن.", "count",
        Spec("exceptions", params={"filters": STILL_OPEN_FIN}, mode="stock"),
        extra=Spec("exceptions", "sum", "amount", {"filters": STILL_OPEN_FIN}, mode="stock"),
        extra_label=("amount involved", "المبلغ المعني")),
    Kpi("K-30", "finance", "Distributed returns", "العوائد الموزعة",
        "Returns credited to investors' wallets in the period.", "العوائد المضافة إلى محافظ المستثمرين خلال الفترة.",
        "money", Spec("distribution_payouts", "sum", "amount", {"filters": {"credited": True}})),
    # ---------------------------------------------------------------- quality & operations
    Kpi("K-31", "quality", "Open exceptions", "الاستثناءات المفتوحة",
        "Reconciliation exceptions not resolved yet and still found by the last check, now.",
        "استثناءات المطابقة التي لم تُعالج بعد وما زال آخر فحص يجدها، الآن.", "count",
        Spec("exceptions", params={"filters": STILL_OPEN}, mode="stock")),
    Kpi("K-32", "quality", "Average handling time", "متوسط زمن المعالجة",
        "Average hours from a support request to its close, for requests opened in the period.",
        "متوسط الساعات من طلب الدعم حتى إغلاقه للطلبات المقدمة خلال الفترة.", "hours",
        Spec("tickets", "avg", "handling_hours", {"filters": {"status": ["resolved"]}})),
    Kpi("K-33", "quality", "Open support requests", "طلبات الدعم المفتوحة",
        "Support requests not closed yet, now.", "طلبات الدعم غير المغلقة الآن.", "count",
        Spec("tickets", params={"filters": {"open": True}}, mode="stock")),
    Kpi("K-34", "quality", "Expired documents", "المستندات المنتهية",
        "Current archived identity / company documents past their expiry date, now (a document already "
        "replaced by a newer one is not counted).",
        "المستندات التعريفية المؤرشفة الحالية التي تجاوزت تاريخ انتهائها الآن (لا يُحسب مستند استُبدل بأحدث منه).",
        "count", Spec("documents", params={"filters": {"expired": True, "current": True}}, mode="stock")),
    Kpi("K-35", "quality", "Pending certificates", "الشهادات المعلقة",
        "Completed purchases still without an ownership certificate, now.",
        "عمليات شراء مكتملة لم تصدر لها شهادة ملكية بعد، الآن.", "count",
        Spec("pending_certificates", mode="stock")),
    Kpi("K-36", "quality", "Ownership differences", "فروقات الملكية",
        "Open differences between the platform's ownership record and the blockchain, now — per wallet and per "
        "contract (one cause, such as units minted outside the record, can show on both).",
        "الفروقات المفتوحة بين سجل الملكية في المنصة والبلوكشين، الآن — لكل محفظة ولكل عقد (سبب واحد، مثل وحدات "
        "صادرة خارج السجل، قد يظهر في الاثنين).", "count",
        Spec("exceptions", params={"filters": {"open_only": True, "kind": ["ownership_diff"]}}, mode="stock")),
    # ---------------------------------------------------------------- costs & commitments (the registers)
    Kpi("K-41", "costs", "Approved expenses", "المصروفات المعتمدة",
        "Expenses approved (including partly and fully paid) dated in the period, in USD at each expense's rate. "
        "A provider fee booked as an expense is counted here once.",
        "المصروفات المعتمدة (ومنها المدفوعة جزئياً وكلياً) المؤرخة في الفترة، بالدولار بسعر صرف كل مصروف. رسم "
        "المزود المسجل كمصروف يُحتسب هنا مرة واحدة.", "money",
        Spec("expenses", "sum", "total_usd", {"filters": {"counted": True}}), breakdown="category"),
    Kpi("K-42", "costs", "Expenses paid", "المصروفات المدفوعة",
        "Payments made against expenses in the period (by the date each was paid), in USD.",
        "الدفعات المسددة عن المصروفات خلال الفترة (بتاريخ سداد كل منها)، بالدولار.", "money",
        Spec("expense_payments", "sum", "amount_usd")),
    Kpi("K-43", "costs", "Expenses due, not paid", "المصروفات المستحقة غير المسددة",
        "What remains to be paid on approved expenses now, in USD; the number already overdue is shown beside.",
        "المتبقي للسداد من المصروفات المعتمدة الآن، بالدولار؛ ويظهر بجانبه عدد المتأخر منها.", "money",
        Spec("expenses", "sum", "remaining_usd", {"filters": {"outstanding": True}}, mode="stock"),
        extra=Spec("expenses", params={"filters": {"overdue": True}}, mode="stock"), extra_unit="count",
        extra_label=("overdue", "متأخرة")),
    Kpi("K-44", "costs", "Provider costs", "تكاليف مزودي الخدمات",
        "Fees charged by service providers in the period (refunds and reversals subtract) that are not booked as "
        "an expense, in USD — so no fee is counted twice.",
        "الرسوم التي فرضها مزودو الخدمات خلال الفترة (الاستردادات والعكوس تُطرح) غير المسجلة كمصروف، بالدولار — "
        "فلا يُحتسب أي رسم مرتين.", "money",
        Spec("provider_fees", "sum", "total_usd", {"filters": {"counted": True}}), breakdown="provider"),
    Kpi("K-45", "costs", "Monthly technical commitments", "الالتزامات التقنية الشهرية",
        "The monthly cost of the technical subscriptions in force now (annual and multi-year spread per month), "
        "in USD; one-time, usage-based and cancelled ones are not commitments.",
        "التكلفة الشهرية للاشتراكات التقنية السارية الآن (السنوية ومتعددة السنوات موزعة شهرياً)، بالدولار؛ "
        "والتكاليف لمرة واحدة أو حسب الاستخدام والملغاة ليست التزامات.", "money",
        Spec("tech_assets", "sum", "monthly_usd", mode="stock")),
    Kpi("K-46", "costs", "Renewals due within 30 days", "التجديدات المستحقة خلال 30 يوماً",
        "Technical assets whose renewal or end date falls in the next 30 days, now; those already overdue are "
        "shown beside.",
        "الأصول التقنية التي يحل تاريخ تجديدها أو انتهائها خلال الـ 30 يوماً القادمة، الآن؛ ويظهر بجانبها "
        "المتأخر منها.", "count",
        Spec("tech_assets", params={"filters": {"due_soon": True}}, mode="stock"),
        extra=Spec("tech_assets", params={"filters": {"overdue": True}}, mode="stock"), extra_unit="count",
        extra_label=("overdue", "متأخرة")),
]

BY_CODE = {k.code: k for k in KPIS}

MODE_TEXT = {
    "flow": ("Counts what happened inside the period.", "يحسب ما حدث داخل الفترة."),
    "stock_to": ("Position at the end of the period.", "الموقف في نهاية الفترة."),
    "stock": ("Position now (the period does not apply).", "الموقف الآن (لا تنطبق الفترة)."),
}
FN_TEXT = {"count": ("Count of records", "عدد السجلات"), "distinct": ("Count of distinct", "عدد المختلفين من"),
           "sum": ("Sum of", "مجموع"), "avg": ("Average of", "متوسط")}


# --------------------------------------------------------------------------- #
# Periods
# --------------------------------------------------------------------------- #
def _d(v) -> dt.date | None:
    if not v:
        return None
    if isinstance(v, dt.date):
        return v
    return dt.date.fromisoformat(str(v)[:10])


def resolve_period(period: dict | None) -> dict:
    """{'from', 'to'} as ISO dates; default = month to date."""
    today = timezone.localdate()
    p = period or {}
    start, end = _d(p.get("from")), _d(p.get("to"))
    if not start and not end:
        start, end = today.replace(day=1), today
    end = end or today
    start = start or end.replace(day=1)
    if start > end:
        start, end = end, start
    return {"from": start.isoformat(), "to": end.isoformat()}


def _month_end(d: dt.date) -> dt.date:
    return (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)


def _shift_months(d: dt.date, n: int) -> dt.date:
    y, m = divmod(d.month - 1 + n, 12)
    first = dt.date(d.year + y, m + 1, 1)
    return first.replace(day=min(d.day, _month_end(first).day))


def previous_period(period: dict) -> dict:
    """The period just before, for 'compare with previous' (A6):
    * whole calendar months (1 Nov – 30 Nov, Q3, a year) → the same number of whole months before
      (1 Oct – 31 Oct), never "the same number of days";
    * part of a month from the 1st (month to date, 1–15 Nov) → the same days of the month before
      (1–15 Oct; a day the month does not have is its last day);
    * any other range → the same number of days just before it."""
    start, end = _d(period["from"]), _d(period["to"])
    if start.day == 1:
        months = (end.year - start.year) * 12 + end.month - start.month + 1
        if end == _month_end(end):
            p_start = _shift_months(start, -months)
            return {"from": p_start.isoformat(), "to": (start - dt.timedelta(days=1)).isoformat()}
        if months == 1:
            p_start = _shift_months(start, -1)
            return {"from": p_start.isoformat(), "to": _shift_months(end, -1).isoformat()}
    length = (end - start).days + 1
    return {"from": (start - dt.timedelta(days=length)).isoformat(),
            "to": (start - dt.timedelta(days=1)).isoformat()}


# --------------------------------------------------------------------------- #
# Evaluation
# --------------------------------------------------------------------------- #
# A10: the scope (one property, a property country, one party, a residence country) the KPIs and
# dashboard figures are computed in — set by `scoped()` for one request.
SCOPE: contextvars.ContextVar = contextvars.ContextVar("control_kpi_scope", default=None)


def clean_scope(scope) -> dict:
    if not isinstance(scope, dict):
        return {}
    return {k: str(v) for k, v in scope.items() if k in ds_base.SCOPE_KEYS and v not in (None, "", [])}


class scoped:
    """`with kpis.scoped(scope): …` — every KPI / chart inside is computed within that scope."""

    def __init__(self, scope):
        self.scope = clean_scope(scope)

    def __enter__(self):
        self.token = SCOPE.set(self.scope or None)
        return self.scope

    def __exit__(self, *exc):
        SCOPE.reset(self.token)


def scope_missing(datasets) -> list:
    """Scope keys at least one of these datasets cannot be filtered by."""
    sc = SCOPE.get() or {}
    out = set()
    for d in datasets:
        sup = ds_base.scope_supported(ds_base.get(d))
        out |= {k for k in sc if not sup.get(k)}
    return sorted(out)


def is_position(kpi) -> bool:
    """E18: the KPI is the position NOW (a balance, an open list) — the period does not apply, so the
    same figure read on another day is a different position, not a correction of the period."""
    return kpi.num.mode == "stock"


def spec_params(spec: Spec, period: dict | None, extra_filters: dict | None = None) -> dict:
    """The dataset query (filters + period) that the KPI counts — also its drill-down."""
    params = copy.deepcopy(spec.params)
    if SCOPE.get():
        params["scope"] = dict(SCOPE.get())
    if extra_filters:
        params.setdefault("filters", {}).update(extra_filters)
    if period and spec.mode == "stock_to":
        # "bought" / "bought more than once" at the END of the period: purchases made after it
        # must not count (A5) — the filter takes the cut-off date instead of a plain yes.
        flt = params.get("filters") or {}
        for k in ("buyer", "repeat"):
            if flt.get(k) is True:
                flt[k] = {"to": period["to"]}
    if period and spec.mode != "stock":
        window = dict(period) if spec.mode == "flow" else {"to": period["to"]}
        if spec.period_filter:
            params.setdefault("filters", {})[spec.period_filter] = window
        else:
            params["period"] = window
    return params


def _measure(spec: Spec):
    m = {"fn": spec.fn, "as": "v"}
    if spec.column:
        m["column"] = spec.column
    return m


def _num(v):
    if v is None:
        return None
    try:
        return Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None


def eval_spec(spec: Spec, grant, period, extra_filters=None, group_by=None):
    ds = ds_base.get(spec.dataset)
    params = spec_params(spec, period, extra_filters)
    q = dict(params, measures=[_measure(spec)])
    if group_by:
        q["group_by"] = [group_by]
    res = ds_base.group(ds, q, grant)
    value = _num(res["totals"].get("v")) if "v" in res["totals"] else None
    if value is None and "v" in res["totals"] and spec.fn in ("count", "distinct", "sum"):
        value = Decimal("0")
    restricted = "v" not in res["totals"]
    if spec.fn in ("count", "distinct") and value is not None:
        value = value.quantize(Decimal("1"))
    return value, params, restricted, res


def _rate(num, den):
    if num is None or den is None:
        return None
    if den == 0:
        return None   # M14-C3: nothing to divide by is "unavailable", never a real 0 %
    return _pct(num / den * 100)


def _pct(v: Decimal) -> Decimal:
    """Two decimals — but a real, tiny share (24 of 6.5 million units) keeps its digits instead of
    rounding to a flat 0 % that reads as "nothing happened"."""
    if v != 0 and abs(v) < Decimal("0.01"):
        return v.quantize(Decimal("0.000001"))
    return v.quantize(Decimal("0.01"))


def _spec_unit(spec: Spec) -> str:
    """What a numerator / denominator counts: money only when the summed column is money."""
    if spec.fn in ("count", "distinct"):
        return "count"
    c = ds_base.get(spec.dataset).col(spec.column) if spec.column else None
    return "money" if c is not None and c.type in ("money", "credit", "debit") else "count"


def _fmt(v: Decimal | None, unit: str):
    if v is None:
        return None
    if unit in ("count",):
        return str(v.quantize(Decimal("1")))
    if unit == "percent":
        return str(_pct(v))
    if unit == "money":
        return str(v.quantize(Decimal("0.01")))
    return str(v.quantize(Decimal("0.1")))


def compute(kpi: Kpi, grant, period=None, compare=None, extra_filters=None):
    period = resolve_period(period)
    value, params, restricted, raw = eval_spec(kpi.num, grant, period, extra_filters)
    parts = []
    if kpi.plus:
        parts.append({"en": kpi.num_part[0], "ar": kpi.num_part[1], "value": value,
                      "drill": {"dataset": kpi.num.dataset, "params": params}})
        for en, ar, sp in kpi.plus:
            pv, pp, pr, _r = eval_spec(sp, grant, period, extra_filters)
            restricted = restricted or pr
            parts.append({"en": en, "ar": ar, "value": pv, "drill": {"dataset": sp.dataset, "params": pp}})
            value = None if (value is None or pv is None) else value + pv
    unavailable = None
    if kpi.num.period_filter == "active" and period and period.get("to"):
        from .datasets.base import _parse_dt
        from .datasets.parties import holders_known

        if not holders_known(_parse_dt(period["to"], end=True)):
            # M14-C3: the units held at the period's end were never recorded — unavailable, not a
            # smaller figure counting the traders alone
            value = None
            unavailable = (f"No closing snapshot holds the units held at the end of {period['to']} — the figure "
                           "is unavailable, not the traders alone.",
                           f"لا توجد لقطة إقفال تحفظ الحيازات في نهاية {period['to']} — الرقم غير متاح، وليس "
                           "المتداولين وحدهم.")
    den_value = None
    if kpi.den is not None:
        den_value, _p, r2, _raw = eval_spec(kpi.den, grant, period, extra_filters)
        restricted = restricted or r2
        value = _rate(value, den_value)
    out = {
        "code": kpi.code, "group": kpi.group, "en": kpi.en, "ar": kpi.ar, "unit": kpi.unit,
        "value": None if restricted else _fmt(value, kpi.unit), "restricted": restricted,
        "period": period, "mode": kpi.num.mode,
        "drill": {"dataset": kpi.num.dataset, "params": params},
        "computed_at": timezone.now().isoformat(),
    }
    if unavailable and not restricted:
        out["unavailable_en"], out["unavailable_ar"] = unavailable
    if kpi.den is not None and not restricted:
        nu, du = _spec_unit(kpi.num), _spec_unit(kpi.den)
        # Sums keep two decimals (units can be fractional); counts are whole.
        out["numerator"] = _fmt(_num(raw["totals"].get("v")), "count" if kpi.num.fn in ("count", "distinct") else "money")
        out["denominator"] = _fmt(den_value, "count" if kpi.den.fn in ("count", "distinct") else "money")
        out["numerator_unit"], out["denominator_unit"] = nu, du
    if parts and not restricted:
        out["parts"] = [dict(p_, value=_fmt(p_["value"], kpi.unit)) for p_ in parts]
    if kpi.extra is not None:
        ev, ep, er, _ = eval_spec(kpi.extra, grant, period, extra_filters)
        out["extra"] = {"value": None if er else _fmt(ev, kpi.extra_unit), "unit": kpi.extra_unit,
                        "en": kpi.extra_label[0], "ar": kpi.extra_label[1]}
    if kpi.breakdown and not restricted:
        _v, _p, _r, res = eval_spec(kpi.num, grant, period, extra_filters, group_by=kpi.breakdown)
        out["breakdown"] = [{"key": g.get(kpi.breakdown), "value": _fmt(_num(g.get("v")), kpi.unit)}
                            for g in sorted(res["groups"], key=lambda g: -(_num(g.get("v")) or 0))]
    if compare and kpi.num.mode != "stock" and not restricted:
        cmp_period = previous_period(period) if compare == "previous" else resolve_period(compare)
        prev = compute(kpi, grant, cmp_period, None, extra_filters)
        out["compare"] = {"period": cmp_period, "value": prev["value"],
                          # the compared figure may itself be unavailable (no closing snapshot then)
                          **({"unavailable_en": prev["unavailable_en"], "unavailable_ar": prev.get("unavailable_ar")}
                             if prev.get("unavailable_en") and prev["value"] is None else {})}
        pv, cv = _num(prev["value"]), _num(out["value"])
        if pv not in (None, Decimal("0")) and cv is not None:
            out["compare"]["change_pct"] = str(((cv - pv) / abs(pv) * 100).quantize(Decimal("0.1")))
    sc = SCOPE.get()
    if sc:
        out["scope"] = dict(sc)
        used = [kpi.num.dataset] + [sp.dataset for *_x, sp in kpi.plus]
        used += [s.dataset for s in (kpi.den, kpi.extra) if s is not None]
        missing = scope_missing(used)
        if missing:
            # Never an unscoped figure presented as a scoped one: unavailable in this scope.
            out["scope_not_applied"] = missing
            out["value"] = None
            for k in ("parts", "breakdown", "compare", "numerator", "denominator"):
                out.pop(k, None)
            if "extra" in out:
                out["extra"]["value"] = None
    return out


def edited_texts() -> dict:
    """{KPI code: (English, Arabic)} of the definitions staff rewrote in the data dictionary and approved —
    screens and files print these in place of the system's wording (DF-20: one approved meaning). A rewrite
    still awaiting approval is not shown; the system's wording stays until it is approved."""
    from .models import DataDictionaryEntry

    rows = (DataDictionaryEntry.objects.filter(kind="kpi", definition_edited=True, approved=True)
            .values_list("key", "definition_en", "definition_ar"))
    return {key.split(".", 1)[1].upper(): (en, ar) for key, en, ar in rows}


def shown(kpi: Kpi, texts: dict | None = None) -> dict:
    """`definition()` as screens and files show it: the approved staff wording when there is one. `texts` is
    `edited_texts()` read once for a list of KPIs."""
    d = definition(kpi)
    t = (edited_texts() if texts is None else texts).get(kpi.code)
    if t:
        d["definition_en"], d["definition_ar"] = t[0] or d["definition_en"], t[1] or d["definition_ar"]
        d["definition_edited"] = True
    return d


def definition(kpi: Kpi):
    """The data-dictionary entry of a KPI (DF-20 / G-04): definition, source, method — the system's wording
    (what the dictionary is seeded from; screens use `shown()`)."""
    ds = ds_base.get(kpi.num.dataset)

    def describe(spec: Spec, lang):
        d = ds_base.get(spec.dataset)
        col = d.col(spec.column) if spec.column else None
        fn_en, fn_ar = FN_TEXT[spec.fn]
        what = (f" {col.en}" if lang == "en" else f" {col.ar}") if col else ""
        name = d.en if lang == "en" else d.ar
        filters = spec.params.get("filters") or {}
        flt = ""
        labels = []

        def between(label):
            """The date-range filter that receives the KPI's period: say which part of it instead of a bare
            "… between" — the whole period for a flow, up to its end for a position."""
            flow = spec.mode == "flow"
            for tail, whole, upto in ((" between", " the start and end of the period", " up to the end of the period"),
                                      (" بين", " بداية الفترة ونهايتها", " حتى نهاية الفترة")):
                if label.endswith(tail):
                    return (label + whole) if flow else (label[: -len(tail)] + upto)
            return label
        if filters:
            for k, v in filters.items():
                f = next((x for x in d.filters if x.key == k), None)
                lab = (f.en if lang == "en" else f.ar) if f else k
                ch = (f.choices() if callable(f.choices) else f.choices) if f else None
                ch = ch or {}

                def name_of(x):
                    c = ch.get(x)
                    if isinstance(c, (list, tuple)) and len(c) == 2:
                        return c[0] if lang == "en" else c[1]
                    return str(x).replace("_", " ")
                labels.append(lab if v is True else f"{lab}: {', '.join(name_of(x) for x in v) if isinstance(v, list) else name_of(v)}")
        pf = next((x for x in d.filters if x.key == spec.period_filter), None) if spec.period_filter else None
        if pf is not None:   # the period is applied through this filter (e.g. "Active in the period")
            labels.append(between(pf.en if lang == "en" else pf.ar))
        if labels:
            flt = (" — where " if lang == "en" else " — بشرط ") + ("; " if lang == "en" else "؛ ").join(labels)
        return f"{fn_en if lang == 'en' else fn_ar}{what} ({name}){flt}"

    method_en = describe(kpi.num, "en")
    method_ar = describe(kpi.num, "ar")
    if kpi.den is not None:
        method_en += " ÷ " + describe(kpi.den, "en") + " × 100"
        method_ar += " ÷ " + describe(kpi.den, "ar") + " × 100"
    mode_en, mode_ar = MODE_TEXT[kpi.num.mode]
    return {"code": kpi.code, "group": kpi.group, "group_en": GROUPS[kpi.group][0], "group_ar": GROUPS[kpi.group][1],
            "en": kpi.en, "ar": kpi.ar, "definition_en": kpi.def_en, "definition_ar": kpi.def_ar, "unit": kpi.unit,
            "source_en": kpi.source_text[0] if kpi.source_text else f"{ds.en} ({ds.module})",
            "source_ar": kpi.source_text[1] if kpi.source_text else f"{ds.ar} ({ds.module})", "dataset": ds.key,
            "method_en": f"{method_en}. {mode_en}", "method_ar": f"{method_ar}. {mode_ar}",
            "refresh_en": "Live — computed from the records each time it is shown.",
            "refresh_ar": "مباشر — يُحسب من السجلات في كل مرة يُعرض فيها.",
            "mode": kpi.num.mode}
