"""
M16 — funding & acquisition pack.

One pack = a period + the platform's figures for a funder or an acquirer, built from the same
records and definitions as every other screen (P-02):

* growth, sales, collection & arrears, secondary market & liquidity, revenue (KPIs with the
  previous period), property portfolio, investor journey, brokerage (M16-C1/C2);
* the latest financial and digital-ownership reconciliation results (M16-C3);
* every KPI's definition and source, the statement of data still being completed, and the index
  of supporting operating documents (M16-C4).

Three files are built in the background: the detailed INTERNAL PDF, the aggregated EXTERNAL PDF
(built with a masked grant, so identities, personal documents and bank data never enter it —
M16-C5) and the Excel supporting tables. Approval freezes the pack with its preparation date
(M16-C6); an approved pack is never rebuilt.
"""
from __future__ import annotations

import io
from dataclasses import replace
from decimal import Decimal

from django.core.files.base import ContentFile
from django.utils import timezone

from . import dashboard, kpis, quality, reports
from .exports import PLATFORM, export_grant, period_text
from .jobs import handler, progress
from .models import Access, ArchivedDocument, DataDictionaryEntry, FundingPack, ReconciliationRun, ReconException
from .permissions import file_modes, grant_for
from .reports import COUNT, MONEY, Section

KPI_SECTIONS = (
    ("growth", "Growth & investor activity", "النمو ونشاط المستثمرين", ("K-01", "K-02", "K-03", "K-04", "K-05", "K-06")),
    ("sales", "Sales & offering", "المبيعات والطرح", ("K-07", "K-08", "K-09", "K-10", "K-11", "K-12")),
    ("collection", "Collection, installments & arrears", "التحصيل والأقساط والمتأخرات",
     ("K-13", "K-14", "K-15", "K-16", "K-17", "K-18")),
    ("markets", "Secondary market & liquidity", "السوق الثانوي والسيولة", ("K-19", "K-20", "K-21", "K-22", "K-23", "K-24")),
    ("revenue", "Revenue & finance", "الإيرادات والمالية", ("K-25", "K-26", "K-27", "K-28", "K-29", "K-30")),
    ("quality", "Operations & data quality", "العمليات وجودة البيانات", ("K-31", "K-32", "K-33", "K-34", "K-35", "K-36")),
)

# Supporting tables — aggregated ones go in both versions, identity tables only internally.
TABLES = (
    ("portfolio", Section("properties", "Property portfolio by country & offering", "محفظة العقارات حسب الدولة والطرح",
                          group_by=("country", "offering"), use_period=False,
                          measures=(("n", "count", None, COUNT, "Properties", "العقارات"),
                                    ("v", "sum", "value", MONEY, "Approved value (USD)", "القيمة المعتمدة (دولار)"),
                                    ("o", "sum", "offering_value", MONEY, "Offering value (USD)", "قيمة الطرح (دولار)"))),
     True),
    ("sales_by_property", Section("purchases", "Primary sales by property", "المبيعات الأولية حسب العقار",
                                  group_by=("property",), params={"filters": {"status": ["completed"], "primary": True}}, period_filter="sold_on",
                                  measures=(("v", "sum", "value", MONEY, "Sales (USD)", "المبيعات (دولار)"),
                                            ("u", "sum", "units", COUNT, "Units", "الوحدات"),
                                            ("b", "distinct", "investor", COUNT, "Buyers", "المشترون"))), True),
    ("sales_by_month", Section("purchases", "Primary sales by month", "المبيعات الأولية حسب الشهر",
                               group_by=("period:month@sold_at",), params={"filters": {"status": ["completed"], "primary": True}}, period_filter="sold_on",
                               measures=(("v", "sum", "value", MONEY, "Sales (USD)", "المبيعات (دولار)"),
                                         ("n", "count", None, COUNT, "Purchases", "عمليات الشراء"))), True),
    ("arrears", Section("installments", "Arrears ageing", "أعمار المتأخرات", group_by=("aging",), use_period=False,
                        params={"filters": {"outstanding": True}},
                        measures=(("n", "count", None, COUNT, "Installments", "الأقساط"),
                                  ("v", "sum", "amount", MONEY, "Amount (USD)", "المبلغ (دولار)"))), True),
    ("secondary", Section("secondary_deals", "Secondary deals by status", "صفقات السوق الثانوي حسب الحالة",
                          group_by=("status",),
                          measures=(("n", "count", None, COUNT, "Deals", "الصفقات"),
                                    ("v", "sum", "value", MONEY, "Value (USD)", "القيمة (دولار)"))), True),
    ("revenue", Section("platform_ledger", "Platform revenue & fees by category", "إيرادات ورسوم المنصة حسب الفئة",
                        group_by=("category",), params={"filters": {"book": ["revenue"]}},
                        measures=(("v", "sum", "amount", MONEY, "Amount (USD)", "المبلغ (دولار)"),
                                  ("n", "count", None, COUNT, "Entries", "القيود"))), True),
    ("commissions", Section("commissions", "Brokerage commissions by status", "عمولات الوساطة حسب الحالة",
                            group_by=("status",),
                            measures=(("v", "sum", "commission", MONEY, "Commission (USD)", "العمولة (دولار)"),
                                      ("n", "count", None, COUNT, "Commissions", "العمولات"))), True),
    # internal only — names of people
    ("top_investors", Section("investors", "Top 20 investors", "أكبر 20 مستثمراً",
                              # the e-mail too: an investor who never gave a name is still identified
                              columns=("ref", "name", "email", "residence", "properties", "purchases", "invested", "units"),
                              params={"filters": {"buyer": True}, "sort": "-invested"},
                              use_period=False), False),
    ("brokers", Section("referrals", "Referral channel performance", "أداء قنوات الإحالة", group_by=("broker",),
                        measures=(("n", "count", None, COUNT, "Investors", "المستثمرون"),
                                  ("v", "sum", "invested", MONEY, "Invested (USD)", "المستثمر (دولار)"),
                                  ("c", "sum", "commission", MONEY, "Commission (USD)", "العمولة (دولار)"))), False),
)

EXTERNAL_LEVELS = {"numbers": Access.MASKED, "personal": Access.MASKED, "id_documents": Access.NONE,
                   "bank": Access.NONE, "edit": Access.NONE, "approve": Access.NONE, "export": Access.MASKED}


def validate() -> list[str]:
    return reports.validate_sections("PACK", [s for _k, s, _e in TABLES]) +         [f"PACK: KPI {c}" for _k, _e, _a, codes in KPI_SECTIONS for c in codes if c not in kpis.BY_CODE]


def external_grant(grant):
    """The aggregated, identity-hidden view (the External due-diligence role's levels)."""
    return replace(grant, levels=dict(EXTERNAL_LEVELS))


def _period(pack: FundingPack):
    return {"from": pack.period_start.isoformat(), "to": pack.period_end.isoformat()}


RECON_AR = {"gateway": "بوابات الدفع", "bank": "البنك", "ledger": "دفتر المحافظ", "onchain": "الحيازات على البلوكشين",
            "certificates": "الشهادات", "operations": "العمليات"}


def reconciliation_summary():
    runs = []
    for kind, label in ReconciliationRun.Kind.choices:
        r = ReconciliationRun.objects.filter(kind=kind, finished_at__isnull=False).order_by("-started_at").first()
        open_qs = ReconException.objects.filter(status__in=("open", "in_progress"), is_test=False,
                                                first_run__kind=kind)
        runs.append({"kind": kind, "label": str(label), "label_ar": RECON_AR.get(kind, str(label)), "available": r is not None,
                     "last_run": r.finished_at.isoformat() if r else None, "checked": r.checked if r else None,
                     "matched": r.matched if r else None, "exceptions": r.exceptions_found if r else None,
                     "open": open_qs.count()})
    return runs


def data_completion(grant):
    """M16-C4: what is still being completed — failing / unavailable quality checks and the
    dictionary's approval progress."""
    checks = quality.run(grant)
    items = [{"code": c["code"], "en": c["en"], "ar": c["ar"], "failing": c["failing"], "records": c["records"],
              "available": c["available"]} for c in checks if not c["available"] or c["failing"]]
    d = DataDictionaryEntry.objects
    return {"open_checks": items, "dictionary_total": d.count(), "dictionary_approved": d.filter(approved=True).count()}


def document_index():
    """Supporting operating documents (index only — never the documents themselves)."""
    from django.db.models import Count

    from .datasets.control import DOC_TYPES
    from .datasets.helpers import AR, value_en

    archived = list(ArchivedDocument.objects.values("document_type", "archive_status").annotate(n=Count("pk"))
                    .order_by("document_type", "archive_status"))
    for x in archived:   # named in both languages, on screen and in the files alike
        t, s = x["document_type"] or "other", x["archive_status"] or ""
        x["type_en"], x["type_ar"] = DOC_TYPES.get(t) or (value_en(t), AR.get(t, value_en(t)))
        x["status_en"], x["status_ar"] = value_en(s), AR.get(s, value_en(s))
    tables = [{"key": k, "en": s.en, "ar": s.ar, "external": ext} for k, s, ext in TABLES]
    return {"archived_documents": archived, "supporting_tables": tables,
            "reports": [{"code": r.code, "en": r.en, "ar": r.ar} for r in reports.LIBRARY if r.kind != "pack"]}


def compute(pack: FundingPack, grant) -> dict:
    """All figures of the pack (stored on it), each KPI with its definition and drill-down."""
    period = _period(pack)
    out = {"period": period, "kpis": {}, "sections": []}
    for key, en, ar, codes in KPI_SECTIONS:
        out["sections"].append({"key": key, "en": en, "ar": ar, "kpis": list(codes)})
        for code in codes:
            r = kpis.compute(kpis.BY_CODE[code], grant, period, "previous")
            # M14-C3: a figure that cannot be computed keeps its reason — never a bare dash or a zero
            out["kpis"][code] = {k: r.get(k) for k in ("code", "en", "ar", "unit", "value", "compare", "drill",
                                                         "restricted", "numerator", "denominator", "mode",
                                                         "unavailable_en", "unavailable_ar")}
    # M16-C4 / M14-C5: each KPI's definition and source as they were when the figures were computed — an
    # approved pack keeps the meaning its figures had, whatever the dictionary says later
    texts = kpis.edited_texts()
    out["definitions"] = {code: {k: v for k, v in kpis.shown(kpis.BY_CODE[code], texts).items()
                                 if k in ("definition_en", "definition_ar", "source_en", "source_ar", "method_en",
                                          "method_ar", "refresh_en", "refresh_ar", "definition_edited")}
                          for _k, _e, _a, codes in KPI_SECTIONS for code in codes}
    out["funnel"] = dashboard.funnel(grant, period)
    out["counts"] = dashboard.counts(grant)
    out["reconciliation"] = reconciliation_summary()
    out["computed_at"] = timezone.now().isoformat()
    return out


def _fmt(v, unit, ar):
    """A KPI value as the pack PDF shows it: thousands separators, 2 decimals for money and shares,
    a tiny but real share as "<0.01%" rather than a flat 0."""
    if v is None or v == "":
        return "—"
    try:
        n = Decimal(str(v))
    except Exception:  # noqa: BLE001
        return str(v)
    if unit == "money":
        return f"{n:,.2f} {'دولار' if ar else 'USD'}"
    if unit == "percent":
        if 0 < abs(n) < Decimal("0.005"):
            return f"{'-' if n < 0 else ''}<0.01%"
        return f"{n:,.2f}%"
    if unit in ("hours", "days"):
        return f"{n:,.1f} {({'hours': ('h', 'ساعة'), 'days': ('days', 'يوم')}[unit])[1 if ar else 0]}"
    return f"{n:,.0f}" if n == n.to_integral_value() else f"{n:,.2f}"


def _chg(pct) -> str:
    """The change against the previous period, signed and with its % ("+12.5%", "-100.0%")."""
    if pct in (None, ""):
        return "—"
    s = str(pct)
    if Decimal(s) == 0:
        return "0.0%"                     # never "-0.0%"
    return f"{'' if s.startswith('-') else '+'}{s}%"


def built_on(pack, ar: bool = False) -> str:
    """The date the pack's figures were (re)built — not when the pack record was first created.
    In Arabic the date is spelled out: an ISO date inside Arabic text is re-ordered by the layout."""
    import datetime as _dt

    from .exports import _ar_day

    at = (pack.figures or {}).get("built_at")
    when = timezone.localtime(_dt.datetime.fromisoformat(at) if at else pack.prepared_at)
    if ar:
        return f"{_ar_day(when.date())}، {when:%H:%M} UTC"
    return when.strftime("%Y-%m-%d %H:%M UTC")


def approved_on(pack, ar: bool = False, external: bool = False) -> str:
    """When the pack was approved — and, in the internal version, by whom (the external one names no staff)."""
    from .exports import _ar_day

    if not pack.approved_at:
        return "—"
    when = timezone.localtime(pack.approved_at)
    text = f"{_ar_day(when.date())}، {when:%H:%M} UTC" if ar else when.strftime("%Y-%m-%d %H:%M UTC")
    if not external and pack.approved_by_id:
        text += f" · {pack.approved_by.email}"
    return text


def ar_dates(text: str) -> str:
    """Every ISO date in an Arabic sentence spelled out ("2026-09-30" → "30 سبتمبر 2026")."""
    import re

    from .exports import _ar_day

    return re.sub(r"\b(\d{4}-\d{2}-\d{2})\b", lambda m: _ar_day(m.group(1)), text or "")


def _pdf(pack, figs, grant, user, lang, external: bool, specs=None, ref=None):
    """One version's PDF. `specs` are its supporting tables as stored at build (`table_specs`): an approved
    pack is printed again from its stored figures and tables, never from today's data."""
    from apps.reports import brand
    from apps.reports.doc_lang import doc_language

    ar = lang == "ar"
    L = (lambda en, a: a if ar else en)
    period = figs["period"]
    version = L("External version — aggregated, identities redacted", "النسخة الخارجية — أرقام مجمعة والهويات محجوبة") \
        if external else L("Detailed internal version — confidential", "النسخة الداخلية التفصيلية — سرية")
    with doc_language(lang):
        doc = brand.Doc(title=pack.title, ref=ref or brand.doc_ref("PCK"), subtitle=PLATFORM)
        doc.summary([(L("Period", "الفترة"), period_text(period['from'], period['to'], ar)),
                     (L("Version", "النسخة"), version),
                     (L("Prepared", "تاريخ الإعداد"), built_on(pack, ar)),
                     (L("Status", "الحالة"), L("Approved", "معتمدة") if pack.status == "approved"
                      else L("Draft — not approved yet", "مسودة — لم تُعتمد بعد")),
                     # M16-C6: an approved pack's files say so, when, and (internal) by whom
                     *([(L("Approved on", "تاريخ الاعتماد"), approved_on(pack, ar, external))]
                       if pack.status == "approved" else []),
                     (L("Currency", "العملة"), L("USD (reporting currency)", "الدولار الأمريكي")),
                     (L("Data", "البيانات"), L("Live data only (test data excluded)", "بيانات حية فقط"))], cols=3)
        asof = built_on(pack, ar)
        doc.section(L(f"Platform at a glance (as of {asof})", f"المنصة في لمحة (في {asof})"))
        doc.summary([(c["ar"] if ar else c["en"], c["value"]) for c in figs["counts"]][:9], cols=3)
        kcols = [brand.Col(key="code", header=L("Code", "الرمز"), weight=0.6),
                 brand.Col(key="name", header=L("Indicator", "المؤشر"), weight=2.4, wrap=True),
                 brand.Col(key="value", header=L("Period", "الفترة"), weight=1.3, align="right"),
                 brand.Col(key="prev", header=L("Previous period", "الفترة السابقة"), weight=1.3, align="right"),
                 brand.Col(key="chg", header=L("Change %", "التغير %"), weight=0.8, align="right")]
        for sec in figs["sections"]:
            doc.section(sec["ar"] if ar else sec["en"])
            rows = []
            now_rows = False
            why = []
            for code in sec["kpis"]:
                k = figs["kpis"][code]
                cmp_ = k.get("compare") or {}
                # E18: a current-position KPI is the figure at preparation, not at the period end
                now = k.get("mode") == "stock"
                now_rows = now_rows or now
                value = _fmt(k["value"], k["unit"], ar)
                if k.get("restricted"):
                    value = L("Not shown in this version", "غير معروض في هذه النسخة")
                elif k.get("unavailable_en"):
                    # M14-C3: unavailable, with its reason below — told apart from a true zero
                    value = L("Unavailable †", "غير متاح †")
                    why.append(f"† {code}: {ar_dates(k.get('unavailable_ar') or k['unavailable_en']) if ar else k['unavailable_en']}")
                rows.append({"code": code, "name": (k["ar"] if ar else k["en"]) + (" *" if now else ""),
                             "value": value,
                             "prev": _fmt(cmp_.get("value"), k["unit"], ar) if cmp_ else "—",
                             "chg": _chg(cmp_.get("change_pct"))})
            doc.table(kcols, rows)
            if now_rows:
                doc.paragraph(L(f"* Current position on {asof} — the period does not apply; no previous-period comparison.",
                                f"* الموقف الحالي في {asof} — لا تنطبق الفترة ولا توجد مقارنة بالفترة السابقة."))
            for line in why:
                doc.paragraph(line)
        doc.paragraph(L("— no figure to show: nothing in the period to average or compare (a true zero is shown as 0).",
                        "— لا يوجد رقم: لا شيء في الفترة لحساب متوسط أو مقارنة (الصفر الفعلي يظهر 0)."))
        doc.section(L("Investor journey — investors registered in the period", "رحلة المستثمر — المستثمرون المسجلون في الفترة"))
        fcols = [brand.Col(key="stage", header=L("Stage", "المرحلة"), weight=2.2),
                 brand.Col(key="n", header=L("Investors", "المستثمرون"), weight=1, align="right"),
                 brand.Col(key="c", header=L("From previous stage", "من المرحلة السابقة"), weight=1.2, align="right"),
                 brand.Col(key="o", header=L("Of registered", "من المسجلين"), weight=1.2, align="right")]
        doc.table(fcols, [{"stage": s["ar"] if ar else s["en"], "n": s["value"],
                           "c": f"{s['conversion_pct']}%" if s["conversion_pct"] else "—",
                           "o": f"{s['of_registered_pct']}%" if s["of_registered_pct"] else "—"} for s in figs["funnel"]])
        for spec in (specs if specs is not None else table_specs(grant, figs, lang, asof, external)):
            _draw_spec(doc, spec, lang)
        doc.section(L("Reconciliation results", "نتائج المطابقة"))
        rcols = [brand.Col(key="k", header=L("Check", "الفحص"), weight=1.6),
                 brand.Col(key="d", header=L("Last run", "آخر تشغيل"), weight=1.2),
                 brand.Col(key="c", header=L("Checked", "المفحوص"), weight=0.9, align="right"),
                 brand.Col(key="m", header=L("Matched", "المطابق"), weight=0.9, align="right"),
                 brand.Col(key="o", header=L("Open differences", "الفروقات المفتوحة"), weight=1.1, align="right")]
        doc.table(rcols, [{"k": r["label_ar"] if ar else r["label"], "d": (r["last_run"] or "")[:10] or L("Not run yet", "لم يُشغّل بعد"),
                           "c": r["checked"] if r["available"] else "—", "m": r["matched"] if r["available"] else "—",
                           "o": r["open"]} for r in figs["reconciliation"]])
        doc.section(L("Definitions & sources", "التعريفات والمصادر"))
        dcols = [brand.Col(key="code", header=L("Code", "الرمز"), weight=0.6),
                 brand.Col(key="def", header=L("Definition", "التعريف"), weight=3.0, wrap=True, max_lines=14),
                 brand.Col(key="src", header=L("Source", "المصدر"), weight=1.4, wrap=True, max_lines=6)]
        drows = []
        texts = kpis.edited_texts()
        kept = figs.get("definitions") or {}
        for sec in figs["sections"]:
            for code in sec["kpis"]:
                d = kept.get(code) or kpis.shown(kpis.BY_CODE[code], texts)
                drows.append({"code": code, "def": d["definition_ar" if ar else "definition_en"],
                              "src": d["source_ar" if ar else "source_en"]})
        doc.table(dcols, drows)
        doc.section(L("Data still being completed", "بيانات قيد الاستكمال"))
        comp = pack.data_completion_notes
        if comp:
            doc.paragraph(comp)
        for item in (pack.figures.get("completion") or {}).get("open_checks", []):
            # M14: a check with nothing to read is not measurable — never a pass
            state = (L("not measurable yet (nothing to check)", "غير قابل للقياس بعد (لا يوجد ما يُفحص)") if not item["available"]
                     else L(f"{item['failing']} of {item['records']}", f"{item['failing']} من {item['records']}"))
            doc.paragraph(f"• {item['ar'] if ar else item['en']}: {state}")
        doc.section(L("Index of supporting documents", "فهرس المستندات الداعمة"))
        idx = pack.document_index or {}
        for t in idx.get("supporting_tables", []):
            if external and not t["external"]:
                continue
            doc.paragraph(f"• {t['ar'] if ar else t['en']} — {L('supporting table', 'جدول داعم')}")
        doc.paragraph(L(f"Report library: {len(idx.get('reports', []))} reports available on request.",
                        f"مكتبة التقارير: {len(idx.get('reports', []))} تقريراً متاحة عند الطلب."))
        if idx.get("archived_documents"):
            total = sum(x["n"] for x in idx["archived_documents"])
            if external:
                doc.paragraph(L(f"Archived operating documents: {total} (by type and archive status in the internal version).",
                                f"المستندات التشغيلية المؤرشفة: {total} (حسب النوع وحالة الأرشفة في النسخة الداخلية)."))
            else:
                from .datasets.control import DOC_TYPES
                from .datasets.helpers import AR as _AR, value_en as _en

                doc.paragraph(L(f"Archived operating documents: {total}, by type and archive status:",
                                f"المستندات التشغيلية المؤرشفة: {total}، حسب النوع وحالة الأرشفة:"))
                acols = [brand.Col(key="t", header=L("Document type", "نوع المستند"), weight=2.2),
                         brand.Col(key="s", header=L("Archive status", "حالة الأرشفة"), weight=1.4),
                         brand.Col(key="n", header=L("Documents", "المستندات"), weight=0.8, align="right")]
                word = (lambda v: (_AR.get(v) or _AR.get(str(v).lower()) or _en(str(v))) if ar else _en(str(v)))
                kind = (lambda v: (DOC_TYPES.get(v) or (_en(v), word(v)))[1 if ar else 0])
                doc.table(acols, [{"t": x.get("type_ar" if ar else "type_en") or kind(x["document_type"] or "other"),
                                   "s": x.get("status_ar" if ar else "status_en") or word(x["archive_status"] or ""),
                                   "n": x["n"]} for x in idx["archived_documents"]])
        who = (pack.figures or {}).get("built_by") or {"email": user.email, "role_en": grant.role_name_en,
                                                        "role_ar": grant.role_name_ar}
        doc.paragraph(L(f"Prepared by {who['email']} · {who['role_en']}", f"أعدّها {who['email']} · {who['role_ar']}")
                      if not external else L("Prepared by Capimax BRX management.", "أعدّتها إدارة كابيماكس BRX."))
        return doc.finish()


TABLE_LIMITS = {"top_investors": 20}


def _table(key, section, grant, period, lang="en", asof=None):
    """One supporting table, or None when the grant may not see that breakdown (external).
    A table the period does not apply to says the date of its position (E18)."""
    from .exports import ExportError

    try:
        t_en, t_ar, cols, rows, totals, p = reports.section_rows(section, grant, period, None, lang=lang)
    except ExportError:
        return None
    if key in TABLE_LIMITS:
        rows, totals = rows[:TABLE_LIMITS[key]], {}
    if asof and not section.use_period:
        t_en, t_ar = f"{t_en} (as of {asof})", f"{t_ar} (في {asof})"
    return t_en, t_ar, cols, rows, totals, p


def table_specs(grant, figs, lang, asof, external: bool) -> list:
    """The supporting tables of one version as the PDF prints them — title, columns, rows (labels applied),
    totals — in plain JSON, stored with the pack at build so an approved pack is printed from them again."""
    import json

    from django.core.serializers.json import DjangoJSONEncoder

    from .exports import _PDF_WEIGHT, _header, _label, pdf_label, pdf_raw

    fmt = {"money": "money", "int": "int", "percent": "pct", "date": "date", "datetime": "date"}
    out = []
    for key, section, ext in TABLES:
        if external and not ext:
            continue
        part = _table(key, section, grant, figs["period"], lang, asof)
        if part is None:
            continue
        t_en, t_ar, cols, rows, totals, _p = part
        use = cols[:8]
        out.append({
            "key": key, "title": t_ar if lang == "ar" else t_en,
            "cols": [{"key": c.key, "header": _header(c, lang), "fmt": fmt.get(c.type, ""), "raw": pdf_raw(c),
                      "weight": _PDF_WEIGHT.get(c.type, 1.2),
                      "align": "right" if c.type in ("money", "int", "number", "percent") else "left"} for c, _m in use],
            "rows": [{c.key: (_label(r.get(c.key), c, lang) if pdf_label(c, ("date",)) else r.get(c.key))
                      for c, _m in use} for r in rows[:60]],
            "totals": {k: v for k, v in (totals or {}).items() if any(c.key == k for c, _ in use)} or None})
    return json.loads(json.dumps(out, cls=DjangoJSONEncoder))


def _draw_spec(doc, spec, lang):
    from apps.reports import brand

    doc.section(spec["title"])
    doc.table([brand.Col(**c) for c in spec["cols"]], spec["rows"],
              empty="لا توجد سجلات." if lang == "ar" else "No records.", totals=spec["totals"])


UNITS = {"money": ("USD", "دولار"), "count": ("Count", "عدد"), "percent": ("%", "%"), "hours": ("Hours", "ساعات"),
         "days": ("Days", "أيام")}


def _xl_num(v):
    """A figure as a number Excel can add up (stored as text it could not); blank when there is none."""
    if v in (None, ""):
        return None
    try:
        n = Decimal(str(v))
    except Exception:  # noqa: BLE001
        return v
    return int(n) if n == n.to_integral_value() and "." not in str(v) else float(n)


BASIS = {"flow": ("Within the period", "داخل الفترة"), "stock_to": ("At the period end", "في نهاية الفترة"),
         "stock": ("Current position at preparation", "الموقف الحالي عند الإعداد")}


def _tables_xlsx(pack, figs, grant, lang, user, external=False):
    """The supporting tables workbook. The external one (M16-D) holds only the aggregated tables,
    built with the external (masked) grant and the external figures."""
    asof = built_on(pack, lang == "ar")
    parts = [p for p in (_table(k, s, grant, figs["period"], lang, asof) for k, s, e in TABLES if e or not external)
             if p is not None]
    meta = reports._meta(pack.title, pack.title, figs["period"], None, lang)
    who = (("إدارة كابيماكس BRX" if lang == "ar" else "Capimax BRX management") if external
           else f"{user.email} ({grant.role_name_ar if lang == 'ar' else grant.role_name_en})")
    data = reports._xlsx(parts, meta, lang, who)
    # A KPI sheet first: value, previous, definition, source — every figure of the pack.
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data))
    ar = lang == "ar"
    ws = wb.create_sheet("المؤشرات" if ar else "KPIs", 1)
    if ar:
        ws.sheet_view.rightToLeft = True
    ws.append(["الرمز" if ar else "Code", "المؤشر" if ar else "Indicator", "القيمة" if ar else "Value",
               "الوحدة" if ar else "Unit", "الفترة السابقة" if ar else "Previous", "التغير %" if ar else "Change %",
               "التعريف" if ar else "Definition", "المصدر" if ar else "Source", "الأساس" if ar else "Basis"])
    texts = kpis.edited_texts()
    kept = figs.get("definitions") or {}
    for sec in figs["sections"]:
        for code in sec["kpis"]:
            k, d = figs["kpis"][code], (kept.get(code) or kpis.shown(kpis.BY_CODE[code], texts))
            cmp_ = k.get("compare") or {}
            value = _xl_num(k["value"])
            if k.get("restricted"):
                value = "غير معروض في هذه النسخة" if ar else "Not shown in this version"
            elif k.get("unavailable_en"):
                # M14-C3: unavailable with its reason — never a blank that reads as zero
                value = (f"غير متاح — {k.get('unavailable_ar') or k['unavailable_en']}" if ar
                         else f"Unavailable — {k['unavailable_en']}")
            ws.append([code, k["ar"] if ar else k["en"], value, UNITS.get(k["unit"], (k["unit"], k["unit"]))[1 if ar else 0],
                       _xl_num(cmp_.get("value")), _xl_num(cmp_.get("change_pct")),
                       d["definition_ar" if ar else "definition_en"],
                       d["source_ar" if ar else "source_en"],
                       BASIS.get(k.get("mode") or "flow", BASIS["flow"])[1 if ar else 0]])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build(pack: FundingPack, user, lang="en", job=None):
    """Compute and store the figures, then build its four files (internal and external PDF and Excel) for `user`'s access."""
    def frozen():
        return FundingPack.objects.filter(pk=pack.pk, status=FundingPack.Status.APPROVED).exists()

    if frozen():
        raise ValueError("An approved pack is frozen.")
    grant = export_grant(grant_for(user))
    figs = compute(pack, grant)
    if job:
        progress(job, 30)
    ext_figs = compute(pack, external_grant(grant))
    pack.figures = {"internal": figs, "external": ext_figs, "completion": data_completion(grant),
                    "modes": file_modes(grant),
                    "lang": lang,
                    # E17: when these figures were computed — a rebuilt pack says when it was rebuilt
                    "built_at": timezone.now().isoformat()}
    pack.sections = [s["key"] for s in figs["sections"]]
    pack.document_index = document_index()
    if job:
        progress(job, 50)
    from apps.reports.brand import doc_ref

    # M16-C6: what the files print is kept with the pack (supporting tables, references, who built it), so
    # approval prints the same pack again marked approved — nothing recomputed
    asof = built_on(pack, lang == "ar")
    pack.figures["built_by"] = {"email": user.email, "role_en": grant.role_name_en, "role_ar": grant.role_name_ar}
    pack.figures["pdf"] = {"internal": table_specs(grant, figs, lang, asof, False),
                           "external": table_specs(external_grant(grant), ext_figs, lang, asof, True),
                           "ref_internal": doc_ref("PCK"), "ref_external": doc_ref("PCK")}
    pdf = pack.figures["pdf"]
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    pack.internal_file.save(f"capimax-brx-pack-internal-{stamp}.pdf",
                            ContentFile(_pdf(pack, figs, grant, user, lang, external=False, specs=pdf["internal"],
                                             ref=pdf["ref_internal"])), save=False)
    pack.external_file.save(f"capimax-brx-pack-external-{stamp}.pdf",
                            ContentFile(_pdf(pack, ext_figs, external_grant(grant), user, lang, external=True,
                                             specs=pdf["external"], ref=pdf["ref_external"])), save=False)
    if job:
        progress(job, 80)
    pack.tables_file.save(f"capimax-brx-pack-tables-{stamp}.xlsx",
                          ContentFile(_tables_xlsx(pack, figs, grant, lang, user)), save=False)
    pack.external_tables_file.save(f"capimax-brx-pack-external-tables-{stamp}.xlsx",
                                   ContentFile(_tables_xlsx(pack, ext_figs, external_grant(grant), lang, user,
                                                            external=True)), save=False)
    if frozen():   # approved while this build was running: never overwrite the approved copy
        raise ValueError("An approved pack is frozen.")
    pack.save()
    return pack


def stamp_approved(pack: FundingPack) -> list:
    """M16-C6: on approval (status, approver and date already set on `pack`), print both PDFs again from the
    stored figures and tables marked approved, and add the approval to both workbooks' summary. Returns the
    replaced file names (removed by the caller once the approval is saved). A pack built before its tables
    were stored cannot be stamped: it is rebuilt first (ValueError)."""
    f = pack.figures or {}
    pdf = f.get("pdf")
    if not pdf or "internal" not in f or "external" not in f:
        raise ValueError("Rebuild the pack before approving it — its files predate the approval stamp.")
    lang = f.get("lang") or "en"
    ar = lang == "ar"
    old = [x.name for x in (pack.internal_file, pack.external_file, pack.tables_file, pack.external_tables_file) if x]
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    pack.internal_file.save(f"capimax-brx-pack-internal-approved-{stamp}.pdf",
                            ContentFile(_pdf(pack, f["internal"], None, None, lang, external=False,
                                             specs=pdf["internal"], ref=pdf.get("ref_internal"))), save=False)
    pack.external_file.save(f"capimax-brx-pack-external-approved-{stamp}.pdf",
                            ContentFile(_pdf(pack, f["external"], None, None, lang, external=True,
                                             specs=pdf["external"], ref=pdf.get("ref_external"))), save=False)
    for field, external in (("tables_file", False), ("external_tables_file", True)):
        fl = getattr(pack, field)
        if not fl:
            continue
        with fl.open("rb") as fh:
            data = _approve_xlsx(fh.read(), pack, ar, external)
        kind = "external-tables" if external else "tables"
        fl.save(f"capimax-brx-pack-{kind}-approved-{stamp}.xlsx", ContentFile(data), save=False)
    return old


def _approve_xlsx(data: bytes, pack, ar: bool, external: bool) -> bytes:
    """The workbook as built, with its summary saying it is approved, when and (internal) by whom."""
    from openpyxl import load_workbook
    from openpyxl.styles import Font

    wb = load_workbook(io.BytesIO(data))
    ws = wb.worksheets[0]
    at = next((c.row for c in ws["A"] if c.value in ("Extracted by", "المستخرج")), ws.max_row)
    ws.insert_rows(at + 1, 2)
    for i, (k, v) in enumerate(((("الحالة" if ar else "Status"), ("معتمدة" if ar else "Approved")),
                                (("تاريخ الاعتماد" if ar else "Approved on"), approved_on(pack, ar, external)))):
        ws.cell(row=at + 1 + i, column=1, value=k).font = Font(bold=True)
        ws.cell(row=at + 1 + i, column=2, value=v)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@handler("funding_pack")
def _job(job):
    pack = FundingPack.objects.get(pk=job.params["pack"])
    build(pack, job.requested_by, job.params.get("lang", "en"), job)
    job.result = {"pack": str(pack.pk)}
    job.row_count = len(pack.figures.get("internal", {}).get("kpis", {}))
