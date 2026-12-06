"""
M01 — the 8 executive dashboard screens. Every figure on them is a KPI from the registry or a
chart built with the same dataset engine; every chart bar/slice carries the drill-down query
(dataset + filters + `where` bucket) that lists exactly the records it adds up (P-01, P-02).
"""
from __future__ import annotations

import copy
from decimal import Decimal

from . import kpis
from .datasets import base as ds_base

SCREENS = {
    "summary": ("M01-S1", "Executive summary", "الملخص التنفيذي",
                ["K-01", "K-04", "K-05", "K-07", "K-13", "K-19", "K-25", "K-27", "K-28", "K-15", "K-31", "K-35"]),
    "sales": ("M01-S2", "Sales & collection", "المبيعات والتحصيل",
              ["K-07", "K-08", "K-09", "K-10", "K-11", "K-12", "K-13", "K-17"]),
    "installments": ("M01-S3", "Installments & arrears", "الأقساط والمتأخرات",
                     ["K-14", "K-15", "K-16", "K-17", "K-18", "K-13"]),
    "liquidity": ("M01-S4", "Liquidity & trading", "السيولة والتداول",
                  ["K-19", "K-20", "K-21", "K-22", "K-23", "K-24"]),
    "revenue": ("M01-S5", "Platform revenue", "إيرادات المنصة",
                ["K-25", "K-26", "K-27", "K-28", "K-29", "K-30"]),
    "journey": ("M01-S6", "Investor journey", "رحلة المستثمر",
                ["K-01", "K-02", "K-03", "K-05", "K-06", "K-04"]),
    "geography": ("M01-S7", "Geographic distribution", "التوزيع الجغرافي", ["K-07", "K-01"]),
    "concentration": ("M01-S8", "Concentration indicators", "مؤشرات التركز", ["K-07", "K-04"]),
    # Market screens (M07 / M08) use the same KPI + chart engine.
    "secondary": ("M07-S1", "Secondary market dashboard", "لوحة السوق الثانوي", ["K-19", "K-20", "K-21", "K-24"]),
    "secondary_analytics": ("M07-S4", "Trading analytics", "تحليلات التداول", ["K-19", "K-20", "K-21"]),
    "lp_market": ("M08-S1", "Liquidity market dashboard", "لوحة سوق السيولة", ["K-22", "K-23", "K-24", "K-19"]),
}


def _n(v):
    try:
        return Decimal(str(v)) if v is not None else None
    except Exception:  # noqa: BLE001
        return None


def _fill_months(rows, by, window, names):
    """Monthly series with every month of the window, oldest first. `names` maps each measure to
    the value an empty month gets: 0 for counts and sums, None for averages / min / max (a month
    without trades has no average — showing 0 would be a false figure)."""
    import datetime as dt

    have = {str(r.get(by))[:7]: r for r in rows if r.get(by)}
    start = dt.date.fromisoformat(window["from"]).replace(day=1)
    end = dt.date.fromisoformat(window["to"]).replace(day=1)
    out, cur = [], start
    while cur <= end:
        k = cur.isoformat()[:7]
        out.append(have.get(k) or {by: f"{k}-01T00:00:00", **dict(names)})
        cur = (cur.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return out


def chart(grant, key, en, ar, kind, dataset, by, measures, params=None, period=None, top=None, unit="money",
          sort_desc=True, fill=None):
    """measures: [(as, fn, column, unit, en, ar)]. Returns rows with a drill query per row."""
    ds = ds_base.get(dataset)
    q = copy.deepcopy(params or {})
    if period is not None:
        q["period"] = period
    q["group_by"] = [by] if isinstance(by, str) else by
    q["measures"] = [{"fn": fn, "column": col, "as": name} if col else {"fn": fn, "as": name}
                     for name, fn, col, *_ in measures]
    res = ds_base.group(ds, q, grant)
    restricted = not res["by"] and bool(q["group_by"])
    rows = res["groups"]
    first = measures[0][0]
    if not str(q["group_by"][0]).startswith("period:") and sort_desc:
        rows.sort(key=lambda r: -(_n(r.get(first)) or 0))
    total = _n(res["totals"].get(first))
    if top and len(rows) > top:
        rows = rows[:top]
    if fill and len(q["group_by"]) == 1 and str(q["group_by"][0]).startswith("period:month"):
        rows = _fill_months(rows, q["group_by"][0], fill,
                            [(m[0], 0 if m[1] in ("count", "sum", "distinct") else None) for m in measures])
    col = ds.col(q["group_by"][0]) if not str(q["group_by"][0]).startswith("period:") else None
    labels = col.choices if col is not None and col.choices else {}
    base_drill = {k: v for k, v in q.items() if k not in ("group_by", "measures")}
    out_rows = []
    for r in rows:
        bucket = r.get(q["group_by"][0])
        lab = labels.get(str(bucket)) if bucket is not None else None
        if lab is None and col is not None and col.type == "country" and bucket:
            from .country_names import country_label
            lab = (country_label(bucket, "en"), country_label(bucket, "ar"))
        if lab is None and col is not None and col.localize is not None and isinstance(bucket, str) and bucket:
            lab = (col.localize(bucket, "en"), col.localize(bucket, "ar"))
        share = None
        if total and total != 0 and _n(r.get(first)) is not None:
            share = str((_n(r.get(first)) / total * 100).quantize(Decimal("0.1")))
        out_rows.append({"key": bucket, "label_en": lab[0] if lab else bucket, "label_ar": lab[1] if lab else bucket,
                         "values": {m[0]: r.get(m[0]) for m in measures}, "share_pct": share,
                         "drill": {"dataset": dataset,
                                   "params": dict(base_drill, where={q["group_by"][0]: bucket})}})
    return {"key": key, "en": en, "ar": ar, "kind": kind, "dataset": dataset, "by": q["group_by"][0],
            "series": [{"key": m[0], "fn": m[1], "column": m[2], "unit": m[3], "en": m[4], "ar": m[5]}
                       for m in measures],
            "rows": out_rows, "totals": res["totals"], "restricted": restricted,
            "drill": {"dataset": dataset, "params": base_drill}}


def _months(period):
    """A trend shows at least the last 12 months, ending with the selected period."""
    import datetime as dt

    end = dt.date.fromisoformat(period["to"])
    start = dt.date.fromisoformat(period["from"])
    floor = (end.replace(day=1) - dt.timedelta(days=330)).replace(day=1)
    return {"from": min(start, floor).isoformat(), "to": period["to"]}


def counts(grant):
    """M01-C1: counts of properties and parties (now), each opening its list."""
    items = [
        ("properties", "Properties", "العقارات", {}),
        ("properties", "Published properties", "العقارات المنشورة", {"filters": {"published": True}}),
        ("projects", "Projects", "المشروعات", {}),
        ("investors", "Investors", "المستثمرون", {}),
        ("developers", "Developers", "المطورون", {}),
        ("owners", "Owners", "الملاك", {}),
        ("brokers", "Brokers", "الوسطاء", {}),
        ("lps", "Liquidity providers", "مزودو السيولة", {}),
        ("partners", "Partners", "الشركاء", {}),
    ]
    out = []
    for dataset, en, ar, params in items:
        res = ds_base.group(ds_base.get(dataset), dict(params), grant)
        out.append({"en": en, "ar": ar, "value": res["totals"].get("m0"),
                    "drill": {"dataset": dataset, "params": params}})
    return out


def funnel(grant, period):
    """M01-C4: of the investors registered in the period, how many reached each stage — a strict
    funnel: a stage counts only investors who also passed every earlier stage, so each step's
    conversion rate is meaningful."""
    stages = [
        ("registered", "Registered", "التسجيل", {}),
        ("verified", "Verification complete", "إكمال التحقق", {"kyc": ["approved"]}),
        ("funded", "First deposit / payment", "أول إيداع أو دفع", {"funded": True}),
        ("bought", "First purchase", "أول شراء", {"buyer": True}),
        ("repeat", "Repeat purchase", "تكرار الشراء", {"repeat": True}),
    ]
    out, prev, first = [], None, None
    ds = ds_base.get("investors")
    acc = {}
    for key, en, ar, flt in stages:
        acc = {**acc, **flt}
        params = {"period": period, "filters": dict(acc)} if acc else {"period": period}
        v = ds_base.group(ds, dict(params), grant)["totals"].get("m0") or 0
        conv = None if prev in (None, 0) else str((Decimal(v) / Decimal(prev) * 100).quantize(Decimal("0.1")))
        overall = None if first in (None, 0) else str((Decimal(v) / Decimal(first) * 100).quantize(Decimal("0.1")))
        out.append({"key": key, "en": en, "ar": ar, "value": v, "conversion_pct": conv, "of_registered_pct": overall,
                    "drill": {"dataset": "investors", "params": params}})
        prev = v
        first = v if first is None else first
    return out


def _owner_concentration(grant, period):
    """M01-C5 by owner: primary sales of each owner's properties (an owner may have several)."""
    from .models import PropertyOwnerLink

    sales = chart(grant, "_", "", "", "bar", "purchases", "property", [("v", "sum", "value", "money", "", "")],
                  kpis.spec_params(kpis.BY_CODE["K-07"].num, period))
    if sales["restricted"]:
        return None
    by_name = {}
    from apps.properties.models import Property
    names = {p.name: p.pk for p in Property.objects.filter(name__in=[r["key"] for r in sales["rows"]])}
    links = PropertyOwnerLink.objects.select_related("owner").filter(property_id__in=names.values())
    owners_of = {}
    for link in links:
        owners_of.setdefault(link.property_id, []).append(link)
    total = sum((_n(r["values"]["v"]) or Decimal(0)) for r in sales["rows"])
    for r in sales["rows"]:
        pid = names.get(r["key"])
        for link in owners_of.get(pid, []):
            share = (_n(r["values"]["v"]) or Decimal(0)) * (link.share_percent or Decimal(100)) / Decimal(100)
            o = by_name.setdefault(link.owner_id, {"key": link.owner.company_name or link.owner.contact_name,
                                                   "owner_id": str(link.owner_id), "v": Decimal(0)})
            o["v"] += share
    rows = sorted(by_name.values(), key=lambda o: -o["v"])[:10]
    masked = grant.column_mode("personal") != "raw"
    return {"key": "owners", "en": "Primary sales by owner", "ar": "المبيعات الأولية حسب المالك", "kind": "bar",
            "series": [{"key": "v", "fn": "sum", "unit": "money", "en": "Sales (USD)", "ar": "المبيعات (دولار)"}],
            "rows": [{"key": None if masked else o["key"], "label_en": "•••" if masked else o["key"],
                      "label_ar": "•••" if masked else o["key"], "values": {"v": str(o["v"].quantize(Decimal("0.01")))},
                      "share_pct": str((o["v"] / total * 100).quantize(Decimal("0.1"))) if total else None,
                      "drill": None if masked else {"entity": "owner", "id": o["owner_id"]}} for o in rows],
            "restricted": False, "note_en": "An owner's share of a property's sales follows their ownership share.",
            "note_ar": "حصة المالك من مبيعات العقار تتبع نسبة ملكيته."}


def build(screen: str, grant, period=None, compare=None):
    code, en, ar, codes = SCREENS[screen]
    period = kpis.resolve_period(period)
    out = {"screen": screen, "code": code, "en": en, "ar": ar, "period": period,
           "kpis": [kpis.compute(kpis.BY_CODE[c], grant, period, compare) for c in codes], "charts": []}
    trend = _months(period)
    C = out["charts"]
    K07 = kpis.spec_params(kpis.BY_CODE["K-07"].num, None)
    if screen == "summary":
        out["counts"] = counts(grant)
        C.append(chart(grant, "sales_trend", "Primary sales by month", "المبيعات الأولية شهرياً", "line", "purchases",
                       "period:month", [("v", "sum", "value", "money", "Sales (USD)", "المبيعات (دولار)"),
                                        ("n", "count", None, "count", "Purchases", "عمليات الشراء")], K07, trend, fill=trend))
        C.append(chart(grant, "revenue_trend", "Platform revenue by month", "إيرادات المنصة شهرياً", "bar",
                       "platform_ledger", "period:month",
                       [("v", "sum", "amount", "money", "Revenue (USD)", "الإيرادات (دولار)")],
                       {"filters": {"book": ["revenue"]}}, trend, fill=trend))
    elif screen == "sales":
        C.append(chart(grant, "sales_trend", "Primary sales by month", "المبيعات الأولية شهرياً", "line", "purchases",
                       "period:month", [("v", "sum", "value", "money", "Sales (USD)", "المبيعات (دولار)"),
                                        ("u", "sum", "units", "count", "Units", "الوحدات")], K07, trend, fill=trend))
        C.append(chart(grant, "sales_by_property", "Primary sales by property", "المبيعات الأولية حسب العقار", "bar",
                       "purchases", "property", [("v", "sum", "value", "money", "Sales (USD)", "المبيعات (دولار)"),
                                                 ("n", "distinct", "investor", "count", "Investors", "المستثمرون")],
                       K07, period, top=12))
        C.append(chart(grant, "sales_by_channel", "Sales by payment channel", "المبيعات حسب قناة الدفع", "donut",
                       "purchases", "channel", [("v", "sum", "value", "money", "Sales (USD)", "المبيعات (دولار)")],
                       K07, period))
        C.append(chart(grant, "collection_trend", "Collection by month", "التحصيل شهرياً", "bar", "installments",
                       "period:month@paid_at", [("v", "sum", "amount", "money", "Collected (USD)", "المحصّل (دولار)")],
                       {"filters": {"status": ["paid"], "paid_on": trend}}, fill=trend))
        C.append(chart(grant, "offering_progress", "Offering progress by property", "تقدم الطرح حسب العقار", "bar",
                       "properties", "name", [("sold", "sum", "sold", "count", "Units sold", "الوحدات المباعة"),
                                              ("supply", "sum", "supply", "count", "Units offered", "الوحدات المطروحة")],
                       {"filters": {"published": True}}, top=12))
    elif screen == "installments":
        C.append(chart(grant, "aging", "Arrears by age", "المتأخرات حسب مدة التأخير", "bar", "installments", "aging",
                       [("v", "sum", "amount", "money", "Amount (USD)", "المبلغ (دولار)"),
                        ("n", "count", None, "count", "Installments", "الأقساط")],
                       {"filters": {"outstanding": True}}, sort_desc=False))
        C.append(chart(grant, "due_vs_paid", "Due by month", "المستحق شهرياً", "bar", "installments", "period:month",
                       [("v", "sum", "amount", "money", "Due (USD)", "المستحق (دولار)")], {}, trend, fill=trend))
        C.append(chart(grant, "plans_by_status", "Installment plans by status", "خطط التقسيط حسب الحالة", "donut",
                       "installment_plans", "status", [("n", "count", None, "count", "Plans", "الخطط"),
                                                       ("o", "sum", "outstanding", "money", "Outstanding (USD)",
                                                        "القائم (دولار)")]))
        C.append(chart(grant, "overdue_by_property", "Overdue by property", "المتأخرات حسب العقار", "bar",
                       "installments", "property", [("v", "sum", "amount", "money", "Overdue (USD)", "المتأخر (دولار)")],
                       {"filters": {"overdue": True}}, top=10))
    elif screen == "liquidity":
        done = {"filters": {"status": ["completed"], "completed": trend}}
        C.append(chart(grant, "secondary_trend", "Secondary trades by month", "تداولات السوق الثانوي شهرياً", "line",
                       "secondary_deals", "period:month@completed",
                       [("v", "sum", "value", "money", "Value (USD)", "القيمة (دولار)"),
                        ("u", "sum", "units", "count", "Units", "الوحدات")], done, fill=trend))
        C.append(chart(grant, "lp_trend", "Sales to liquidity providers by month", "البيع لمزودي السيولة شهرياً", "bar",
                       "lp_deals", "period:month@completed",
                       [("v", "sum", "value", "money", "Value (USD)", "القيمة (دولار)"),
                        ("n", "count", None, "count", "Deals", "الصفقات")], done, fill=trend))
        C.append(chart(grant, "lp_balances", "Available liquidity by provider", "السيولة المتاحة حسب المزود", "bar",
                       "lps", "company", [("v", "sum", "balance", "money", "Available (USD)", "المتاح (دولار)")],
                       {}, top=10))
        C.append(chart(grant, "secondary_by_property", "Secondary trades by property", "التداول الثانوي حسب العقار",
                       "bar", "secondary_deals", "property", [("v", "sum", "value", "money", "Value (USD)",
                                                              "القيمة (دولار)")],
                       {"filters": {"status": ["completed"], "completed": period}}, top=10))
    elif screen == "secondary":
        done = {"filters": {"status": ["completed"], "completed": trend}}
        C.append(chart(grant, "secondary_trend", "Completed trades by month", "الصفقات المكتملة شهرياً", "line",
                       "secondary_deals", "period:month@completed",
                       [("v", "sum", "value", "money", "Value (USD)", "القيمة (دولار)"),
                        ("u", "sum", "units", "count", "Units", "الوحدات")], done, fill=trend))
        C.append(chart(grant, "offers_by_status", "Offers listed in the period by status", "العروض المدرجة في الفترة حسب الحالة",
                       "donut", "secondary_deals", "status",
                       [("n", "count", None, "count", "Offers", "العروض"),
                        ("v", "sum", "value", "money", "Value (USD)", "القيمة (دولار)")], {}, period))
        C.append(chart(grant, "secondary_by_property", "Completed trades by property", "الصفقات المكتملة حسب العقار",
                       "bar", "secondary_deals", "property",
                       [("v", "sum", "value", "money", "Value (USD)", "القيمة (دولار)"),
                        ("n", "count", None, "count", "Deals", "الصفقات")],
                       {"filters": {"status": ["completed"], "completed": period}}, top=10))
        C.append(chart(grant, "fees_trend", "Trading fees by month", "رسوم التداول شهرياً", "bar",
                       "secondary_deals", "period:month@completed",
                       [("b", "sum", "buyer_fee", "money", "Buyer fees (USD)", "رسوم المشترين (دولار)"),
                        ("s", "sum", "seller_fee", "money", "Seller fees (USD)", "رسوم البائعين (دولار)")],
                       done, fill=trend))
    elif screen == "secondary_analytics":
        done = {"filters": {"status": ["completed"], "completed": period}}
        C.append(chart(grant, "execution_time", "Average time to execution by month (hours)",
                       "متوسط زمن التنفيذ شهرياً (ساعات)", "line", "secondary_deals", "period:month@completed",
                       [("h", "avg", "time_to_deal", "hours", "Hours", "ساعات")],
                       {"filters": {"status": ["completed"], "completed": trend}}, fill=trend))
        C.append(chart(grant, "avg_price_by_property", "Average traded unit price by property",
                       "متوسط سعر الوحدة المتداولة حسب العقار", "bar", "secondary_deals", "property",
                       [("p", "avg", "unit_price", "money", "Average unit price (USD)", "متوسط سعر الوحدة (دولار)")],
                       done, top=12))
        C.append(chart(grant, "units_by_property", "Units traded by property", "الوحدات المتداولة حسب العقار", "bar",
                       "secondary_deals", "property", [("u", "sum", "units", "count", "Units", "الوحدات")],
                       done, top=12))
        C.append(chart(grant, "plan_positions", "Installment positions vs fully paid", "مراكز التقسيط مقابل المدفوعة بالكامل",
                       "donut", "secondary_deals", "plan",
                       [("n", "count", None, "count", "Deals", "الصفقات"),
                        ("v", "sum", "value", "money", "Value (USD)", "القيمة (دولار)")], done))
    elif screen == "lp_market":
        done = {"filters": {"status": ["completed"], "completed": trend}}
        C.append(chart(grant, "lp_trend", "Sales to liquidity providers by month", "البيع لمزودي السيولة شهرياً", "bar",
                       "lp_deals", "period:month@completed",
                       [("v", "sum", "value", "money", "Value (USD)", "القيمة (دولار)"),
                        ("n", "count", None, "count", "Deals", "الصفقات")], done, fill=trend))
        C.append(chart(grant, "lp_balances", "Available liquidity by provider", "السيولة المتاحة حسب المزود", "bar",
                       "lps", "company", [("v", "sum", "balance", "money", "Available (USD)", "المتاح (دولار)")],
                       {}, top=10))
        C.append(chart(grant, "lp_requests_by_status", "Requests listed in the period by status",
                       "الطلبات المدرجة في الفترة حسب الحالة", "donut", "lp_deals", "status",
                       [("n", "count", None, "count", "Requests", "الطلبات"),
                        ("v", "sum", "value", "money", "Value (USD)", "القيمة (دولار)")], {}, period))
        C.append(chart(grant, "lp_by_provider", "Purchases by provider in the period", "المشتريات حسب المزود خلال الفترة",
                       "bar", "lp_deals", "lp",
                       [("v", "sum", "value", "money", "Value (USD)", "القيمة (دولار)"),
                        ("n", "count", None, "count", "Deals", "الصفقات")],
                       {"filters": {"status": ["completed"], "completed": period}}, top=10))
        C.append(chart(grant, "lp_positions", "Provider positions by status (now)", "مراكز المزودين حسب الحالة (الآن)",
                       "donut", "lp_positions", "status",
                       [("v", "sum", "value", "money", "Current value (USD)", "القيمة الحالية (دولار)"),
                        ("u", "sum", "units", "count", "Units", "الوحدات")]))
    elif screen == "revenue":
        rev = {"filters": {"book": ["revenue"]}}
        C.append(chart(grant, "revenue_by_source", "Revenue by source", "الإيرادات حسب المصدر", "donut",
                       "platform_ledger", "category", [("v", "sum", "amount", "money", "Revenue (USD)",
                                                        "الإيرادات (دولار)")], rev, period))
        C.append(chart(grant, "revenue_trend", "Revenue by month", "الإيرادات شهرياً", "bar", "platform_ledger",
                       ["period:month", "category"], [("v", "sum", "amount", "money", "Revenue (USD)",
                                                       "الإيرادات (دولار)")], rev, trend))
        C.append(chart(grant, "books", "Money by book in the period", "الأموال حسب الدفتر خلال الفترة", "bar",
                       "platform_ledger", "book", [("v", "sum", "amount", "money", "Net (USD)", "الصافي (دولار)")],
                       {}, period))
        C.append(chart(grant, "revenue_by_property", "Revenue by property", "الإيرادات حسب العقار", "bar",
                       "platform_ledger", "property", [("v", "sum", "amount", "money", "Revenue (USD)",
                                                       "الإيرادات (دولار)")], rev, period, top=10))
    elif screen == "journey":
        out["funnel"] = funnel(grant, period)
        C.append(chart(grant, "referrals", "Registration source performance", "أداء مصادر التسجيل", "bar",
                       "investors", "source", [("n", "count", None, "count", "Investors", "المستثمرون"),
                                               ("v", "sum", "invested", "money", "Invested (USD)",
                                                "المستثمر (دولار)")], {}, period))
        C.append(chart(grant, "registrations", "Registrations by month", "التسجيلات شهرياً", "line", "investors",
                       "period:month", [("n", "count", None, "count", "Investors", "المستثمرون")], {}, trend, fill=trend))
        C.append(chart(grant, "kyc_status", "Verification status", "حالة التحقق", "donut", "investors", "kyc",
                       [("n", "count", None, "count", "Investors", "المستثمرون")], {}, period))
    elif screen == "geography":
        C.append(chart(grant, "sales_by_property_country", "Primary sales by property country",
                       "المبيعات الأولية حسب دولة العقار", "bar", "purchases", "property_country",
                       [("v", "sum", "value", "money", "Sales (USD)", "المبيعات (دولار)"),
                        ("n", "distinct", "investor", "count", "Investors", "المستثمرون")], K07, period))
        C.append(chart(grant, "properties_by_country", "Properties by country", "العقارات حسب الدولة", "bar",
                       "properties", "country", [("n", "count", None, "count", "Properties", "العقارات"),
                                                 ("v", "sum", "value", "money", "Approved value (USD)",
                                                  "القيمة المعتمدة (دولار)")]))
        C.append(chart(grant, "investors_by_residence", "Investors by residence country",
                       "المستثمرون حسب دولة الإقامة", "bar", "investors", "residence",
                       [("n", "count", None, "count", "Investors", "المستثمرون"),
                        ("v", "sum", "invested", "money", "Invested (USD)", "المستثمر (دولار)")]))
        C.append(chart(grant, "investors_by_nationality", "Investors by nationality", "المستثمرون حسب الجنسية",
                       "bar", "investors", "nationality", [("n", "count", None, "count", "Investors", "المستثمرون")]))
    elif screen == "concentration":
        C.append(chart(grant, "by_property", "Primary sales by property", "المبيعات الأولية حسب العقار", "bar",
                       "purchases", "property", [("v", "sum", "value", "money", "Sales (USD)", "المبيعات (دولار)")],
                       K07, period, top=10))
        C.append(chart(grant, "by_developer", "Primary sales by developer", "المبيعات الأولية حسب المطور", "bar",
                       "purchases", "developer", [("v", "sum", "value", "money", "Sales (USD)", "المبيعات (دولار)")],
                       K07, period, top=10))
        own = _owner_concentration(grant, period)
        if own:
            C.append(own)
        C.append(chart(grant, "holdings_by_property", "Units held by property", "الوحدات المملوكة حسب العقار", "bar",
                       "holdings", "property", [("v", "sum", "value", "money", "Value (USD)", "القيمة (دولار)"),
                                                ("u", "sum", "units", "count", "Units", "الوحدات")],
                       {"filters": {"status": ["active"]}}, top=10))
        C.append(chart(grant, "top_investors", "Largest investors (share of primary sales)",
                       "أكبر المستثمرين (حصة من المبيعات الأولية)", "bar", "purchases", "investor",
                       [("v", "sum", "value", "money", "Sales (USD)", "المبيعات (دولار)")], K07, period, top=10))
    return out
