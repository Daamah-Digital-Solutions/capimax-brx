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

import copy
import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.utils import timezone

from .datasets import base as ds_base

FINANCIAL_EXCEPTIONS = ["unlinked_payment", "unmatched_withdrawal", "amount_mismatch", "ledger_diff",
                        "duplicate_event", "reversed_payment", "bank_unmatched", "settlement_failed"]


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
        "Investors with at least one completed purchase (primary or market), up to the end of the period.",
        "المستثمرون الذين أتموا عملية شراء واحدة على الأقل (أولية أو من السوق) حتى نهاية الفترة.", "count",
        Spec("investors", params={"filters": {"buyer": True}}, mode="stock_to")),
    Kpi("K-04", "growth", "Current unit holders", "حملة الوحدات حالياً",
        "Investors holding at least one unit right now.", "المستثمرون الذين يملكون وحدة واحدة على الأقل الآن.",
        "count", Spec("investors", params={"filters": {"holder": True}}, mode="stock")),
    Kpi("K-05", "growth", "Active investors in period", "المستثمرون النشطون في الفترة",
        "Distinct investors with a completed purchase in the period (their purchases are listed when opened).",
        "عدد المستثمرين المختلفين الذين أتموا عملية شراء خلال الفترة (تظهر عملياتهم عند الفتح).", "count",
        Spec("purchases", "distinct", "investor", {"filters": DONE})),
    Kpi("K-06", "growth", "Repeat purchase rate", "معدل تكرار الشراء",
        "Investors who bought more than once ÷ investors who bought at least once.",
        "المستثمرون الذين اشتروا أكثر من مرة ÷ المستثمرون الذين اشتروا مرة على الأقل.", "percent",
        Spec("investors", params={"filters": {"repeat": True}}, mode="stock_to"),
        den=Spec("investors", params={"filters": {"buyer": True}}, mode="stock_to")),
    # ---------------------------------------------------------------- sales
    Kpi("K-07", "sales", "Primary sales", "المبيعات الأولية",
        "Value of units sold by the platform in completed primary purchases in the period (fees excluded).",
        "قيمة الوحدات المباعة من المنصة في عمليات الشراء الأولية المكتملة خلال الفترة (بدون الرسوم).", "money",
        Spec("purchases", "sum", "value", PRIMARY_DONE)),
    Kpi("K-08", "sales", "Units sold", "الوحدات المباعة",
        "Units sold in completed primary purchases in the period.",
        "الوحدات المباعة في عمليات الشراء الأولية المكتملة خلال الفترة.", "count",
        Spec("purchases", "sum", "units", PRIMARY_DONE)),
    Kpi("K-09", "sales", "Average investment value", "متوسط قيمة الاستثمار",
        "Average value of a completed primary purchase in the period.",
        "متوسط قيمة عملية الشراء الأولية المكتملة خلال الفترة.", "money",
        Spec("purchases", "avg", "value", PRIMARY_DONE)),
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
    Kpi("K-13", "collection", "Collection in period", "التحصيل خلال الفترة",
        "Installments paid in the period.", "الأقساط المسددة خلال الفترة.", "money",
        Spec("installments", "sum", "amount", {"filters": {"status": ["paid"]}}, period_filter="paid_on")),
    Kpi("K-14", "collection", "Outstanding installments", "الأقساط القائمة",
        "Installments not paid yet (due later or overdue), now.", "الأقساط غير المسددة (المستحقة لاحقاً أو المتأخرة) الآن.",
        "money", Spec("installments", "sum", "amount", {"filters": {"outstanding": True}}, mode="stock")),
    Kpi("K-15", "collection", "Overdue installments", "الأقساط المتأخرة",
        "Installments past their due date and not paid, now.", "الأقساط التي تجاوزت تاريخ استحقاقها ولم تسدد، الآن.",
        "money", Spec("installments", "sum", "amount", {"filters": {"overdue": True}}, mode="stock"),
        extra=Spec("installments", params={"filters": {"overdue": True}}, mode="stock"), extra_unit="count"),
    Kpi("K-16", "collection", "Default rate", "معدل التعثر",
        "Overdue installments ÷ outstanding installments (value).", "الأقساط المتأخرة ÷ الأقساط القائمة (بالقيمة).",
        "percent", Spec("installments", "sum", "amount", {"filters": {"overdue": True}}, mode="stock"),
        den=Spec("installments", "sum", "amount", {"filters": {"outstanding": True}}, mode="stock")),
    Kpi("K-17", "collection", "Expected collection", "التحصيل المتوقع",
        "Installments falling due in the period (paid or not).", "الأقساط المستحقة خلال الفترة (مسددة أو لا).", "money",
        Spec("installments", "sum", "amount")),
    Kpi("K-18", "collection", "Average days overdue", "متوسط أيام التأخير",
        "Average days past due of the overdue installments, now.", "متوسط أيام التأخير للأقساط المتأخرة الآن.", "days",
        Spec("installments", "avg", "days_overdue", {"filters": {"overdue": True}}, mode="stock")),
    # ---------------------------------------------------------------- trading & liquidity
    Kpi("K-19", "trading", "Secondary trade value", "قيمة التداول الثانوي",
        "Value of secondary-market deals completed in the period.", "قيمة صفقات السوق الثانوي المكتملة خلال الفترة.",
        "money", Spec("secondary_deals", "sum", "value", {"filters": DONE}, period_filter="completed")),
    Kpi("K-20", "trading", "Units traded", "الوحدات المتداولة",
        "Units changing hands in secondary deals completed in the period.",
        "الوحدات المنتقلة في صفقات السوق الثانوي المكتملة خلال الفترة.", "count",
        Spec("secondary_deals", "sum", "units", {"filters": DONE}, period_filter="completed")),
    Kpi("K-21", "trading", "Offer execution time", "زمن تنفيذ العرض",
        "Average hours from listing to completion of secondary deals completed in the period.",
        "متوسط الساعات من عرض الوحدات حتى إتمام الصفقة في السوق الثانوي خلال الفترة.", "hours",
        Spec("secondary_deals", "avg", "time_to_deal", {"filters": DONE}, period_filter="completed")),
    Kpi("K-22", "trading", "Executed liquidity requests", "طلبات السيولة المنفذة",
        "Sales to liquidity providers completed in the period.", "عمليات البيع لمزودي السيولة المكتملة خلال الفترة.",
        "count", Spec("lp_deals", params={"filters": DONE}, period_filter="completed"),
        extra=Spec("lp_deals", "sum", "value", {"filters": DONE}, period_filter="completed")),
    Kpi("K-23", "trading", "Available liquidity", "السيولة المتاحة",
        "Balances liquidity providers hold available to buy units, now.",
        "الأرصدة المتاحة لدى مزودي السيولة لشراء الوحدات الآن.", "money",
        Spec("lps", "sum", "balance", mode="stock")),
    Kpi("K-24", "trading", "Settlement time", "زمن التسوية",
        "Average hours from a completed purchase to its units being issued on-chain, in the period.",
        "متوسط الساعات من عملية الشراء المكتملة حتى إصدار وحداتها على البلوكشين خلال الفترة.", "hours",
        Spec("purchases", "avg", "settlement_hours", {"filters": DONE})),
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
        "Everything clients hold in their wallets now (available + reserved for withdrawals).",
        "كل ما يملكه العملاء في محافظهم الآن (المتاح + المحجوز لطلبات السحب).", "money",
        Spec("wallets", "sum", "available", mode="stock")),
    Kpi("K-28", "finance", "Pending withdrawals", "طلبات السحب المعلقة",
        "Withdrawals requested and not paid yet, now.", "طلبات السحب المقدمة ولم تُدفع بعد، الآن.", "money",
        Spec("withdrawals", "sum", "amount", {"filters": {"status": ["pending", "processing"]}}, mode="stock"),
        extra=Spec("withdrawals", params={"filters": {"status": ["pending", "processing"]}}, mode="stock"),
        extra_unit="count"),
    Kpi("K-29", "finance", "Unreconciled differences", "فروقات غير مطابقة",
        "Open financial reconciliation exceptions, now.", "استثناءات المطابقة المالية المفتوحة الآن.", "count",
        Spec("exceptions", params={"filters": {"open_only": True, "kind": FINANCIAL_EXCEPTIONS}}, mode="stock"),
        extra=Spec("exceptions", "sum", "amount", {"filters": {"open_only": True, "kind": FINANCIAL_EXCEPTIONS}},
                   mode="stock")),
    Kpi("K-30", "finance", "Distributed returns", "العوائد الموزعة",
        "Returns credited to investors' wallets in the period.", "العوائد المضافة إلى محافظ المستثمرين خلال الفترة.",
        "money", Spec("distribution_payouts", "sum", "amount", {"filters": {"credited": True}})),
    # ---------------------------------------------------------------- quality & operations
    Kpi("K-31", "quality", "Open exceptions", "الاستثناءات المفتوحة",
        "Reconciliation exceptions not resolved yet, now.", "استثناءات المطابقة التي لم تُعالج بعد، الآن.", "count",
        Spec("exceptions", params={"filters": {"open_only": True}}, mode="stock")),
    Kpi("K-32", "quality", "Average handling time", "متوسط زمن المعالجة",
        "Average hours from a support request to its close, for requests opened in the period.",
        "متوسط الساعات من طلب الدعم حتى إغلاقه للطلبات المقدمة خلال الفترة.", "hours",
        Spec("tickets", "avg", "handling_hours", {"filters": {"status": ["resolved"]}})),
    Kpi("K-33", "quality", "Open support requests", "طلبات الدعم المفتوحة",
        "Support requests not closed yet, now.", "طلبات الدعم غير المغلقة الآن.", "count",
        Spec("tickets", params={"filters": {"open": True}}, mode="stock")),
    Kpi("K-34", "quality", "Expired documents", "المستندات المنتهية",
        "Archived identity / company documents past their expiry date, now.",
        "المستندات التعريفية المؤرشفة التي تجاوزت تاريخ انتهائها الآن.", "count",
        Spec("documents", params={"filters": {"expired": True}}, mode="stock")),
    Kpi("K-35", "quality", "Pending certificates", "الشهادات المعلقة",
        "Completed purchases still without an ownership certificate, now.",
        "عمليات شراء مكتملة لم تصدر لها شهادة ملكية بعد، الآن.", "count",
        Spec("pending_certificates", mode="stock")),
    Kpi("K-36", "quality", "Ownership differences", "فروقات الملكية",
        "Open differences between the platform's ownership record and the blockchain, now.",
        "الفروقات المفتوحة بين سجل الملكية في المنصة والبلوكتشين، الآن.", "count",
        Spec("exceptions", params={"filters": {"open_only": True, "kind": ["ownership_diff"]}}, mode="stock")),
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


def previous_period(period: dict) -> dict:
    """The period of the same length just before (for 'compare with previous')."""
    start, end = _d(period["from"]), _d(period["to"])
    length = (end - start).days + 1
    return {"from": (start - dt.timedelta(days=length)).isoformat(),
            "to": (start - dt.timedelta(days=1)).isoformat()}


# --------------------------------------------------------------------------- #
# Evaluation
# --------------------------------------------------------------------------- #
def spec_params(spec: Spec, period: dict | None, extra_filters: dict | None = None) -> dict:
    """The dataset query (filters + period) that the KPI counts — also its drill-down."""
    params = copy.deepcopy(spec.params)
    if extra_filters:
        params.setdefault("filters", {}).update(extra_filters)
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
        return Decimal("0")
    return (num / den * 100).quantize(Decimal("0.01"))


def _fmt(v: Decimal | None, unit: str):
    if v is None:
        return None
    if unit in ("count",):
        return str(v.quantize(Decimal("1")))
    if unit in ("money", "percent"):
        return str(v.quantize(Decimal("0.01")))
    return str(v.quantize(Decimal("0.1")))


def compute(kpi: Kpi, grant, period=None, compare=None, extra_filters=None):
    period = resolve_period(period)
    value, params, restricted, raw = eval_spec(kpi.num, grant, period, extra_filters)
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
    if kpi.den is not None and not restricted:
        out["numerator"] = _fmt(_num(raw["totals"].get("v")), "count" if kpi.num.fn in ("count", "distinct") else "money")
        out["denominator"] = _fmt(den_value, "count" if kpi.den.fn in ("count", "distinct") else "money")
    if kpi.extra is not None:
        ev, ep, er, _ = eval_spec(kpi.extra, grant, period, extra_filters)
        out["extra"] = {"value": None if er else _fmt(ev, kpi.extra_unit), "unit": kpi.extra_unit}
    if kpi.breakdown and not restricted:
        _v, _p, _r, res = eval_spec(kpi.num, grant, period, extra_filters, group_by=kpi.breakdown)
        out["breakdown"] = [{"key": g.get(kpi.breakdown), "value": _fmt(_num(g.get("v")), kpi.unit)}
                            for g in sorted(res["groups"], key=lambda g: -(_num(g.get("v")) or 0))]
    if compare and kpi.num.mode != "stock" and not restricted:
        cmp_period = previous_period(period) if compare == "previous" else resolve_period(compare)
        prev = compute(kpi, grant, cmp_period, None, extra_filters)
        out["compare"] = {"period": cmp_period, "value": prev["value"]}
        pv, cv = _num(prev["value"]), _num(out["value"])
        if pv not in (None, Decimal("0")) and cv is not None:
            out["compare"]["change_pct"] = str(((cv - pv) / abs(pv) * 100).quantize(Decimal("0.1")))
    return out


def definition(kpi: Kpi):
    """The data-dictionary entry of a KPI (DF-20 / G-04): definition, source, method."""
    ds = ds_base.get(kpi.num.dataset)

    def describe(spec: Spec, lang):
        d = ds_base.get(spec.dataset)
        col = d.col(spec.column) if spec.column else None
        fn_en, fn_ar = FN_TEXT[spec.fn]
        what = (f" {col.en}" if lang == "en" else f" {col.ar}") if col else ""
        name = d.en if lang == "en" else d.ar
        filters = spec.params.get("filters") or {}
        flt = ""
        if filters:
            labels = []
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
            flt = (" — where " if lang == "en" else " — بشرط ") + "; ".join(labels)
        return f"{fn_en if lang == 'en' else fn_ar}{what} ({name}){flt}"

    method_en = describe(kpi.num, "en")
    method_ar = describe(kpi.num, "ar")
    if kpi.den is not None:
        method_en += " ÷ " + describe(kpi.den, "en") + " × 100"
        method_ar += " ÷ " + describe(kpi.den, "ar") + " × 100"
    mode_en, mode_ar = MODE_TEXT[kpi.num.mode]
    return {"code": kpi.code, "group": kpi.group, "group_en": GROUPS[kpi.group][0], "group_ar": GROUPS[kpi.group][1],
            "en": kpi.en, "ar": kpi.ar, "definition_en": kpi.def_en, "definition_ar": kpi.def_ar, "unit": kpi.unit,
            "source_en": f"{ds.en} ({ds.module})", "source_ar": f"{ds.ar} ({ds.module})", "dataset": ds.key,
            "method_en": f"{method_en}. {mode_en}", "method_ar": f"{method_ar}. {mode_ar}",
            "refresh_en": "Live — computed from the records each time it is shown.",
            "refresh_ar": "مباشر — يُحسب من السجلات في كل مرة يُعرض فيها.",
            "mode": kpi.num.mode}
