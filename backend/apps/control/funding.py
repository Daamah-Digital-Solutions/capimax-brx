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
                              columns=("ref", "name", "residence", "properties", "purchases", "invested", "units"),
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

    archived = list(ArchivedDocument.objects.values("document_type", "archive_status").annotate(n=Count("pk"))
                    .order_by("document_type", "archive_status"))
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
            out["kpis"][code] = {k: r.get(k) for k in ("code", "en", "ar", "unit", "value", "compare", "drill",
                                                         "restricted", "numerator", "denominator", "mode")}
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


def built_on(pack) -> str:
    """The date the pack's figures were (re)built — not when the pack record was first created."""
    import datetime as _dt

    at = (pack.figures or {}).get("built_at")
    when = _dt.datetime.fromisoformat(at) if at else pack.prepared_at
    return timezone.localtime(when).strftime("%Y-%m-%d %H:%M UTC")


def _pdf(pack, figs, grant, user, lang, external: bool):
    from apps.reports import brand
    from apps.reports.doc_lang import doc_language

    ar = lang == "ar"
    L = (lambda en, a: a if ar else en)
    period = figs["period"]
    version = L("External version — aggregated, identities redacted", "النسخة الخارجية — أرقام مجمعة والهويات محجوبة") \
        if external else L("Detailed internal version — confidential", "النسخة الداخلية التفصيلية — سرية")
    with doc_language(lang):
        doc = brand.Doc(title=pack.title, ref=brand.doc_ref("PCK"), subtitle=PLATFORM)
        doc.summary([(L("Period", "الفترة"), period_text(period['from'], period['to'], ar)),
                     (L("Version", "النسخة"), version),
                     (L("Prepared", "تاريخ الإعداد"), built_on(pack)),
                     (L("Status", "الحالة"), L("Approved", "معتمدة") if pack.status == "approved" else L("Draft", "مسودة")),
                     (L("Currency", "العملة"), L("USD (reporting currency)", "الدولار الأمريكي")),
                     (L("Data", "البيانات"), L("Live data only (test data excluded)", "بيانات حية فقط"))], cols=3)
        asof = built_on(pack)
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
            for code in sec["kpis"]:
                k = figs["kpis"][code]
                cmp_ = k.get("compare") or {}
                # E18: a current-position KPI is the figure at preparation, not at the period end
                now = k.get("mode") == "stock"
                now_rows = now_rows or now
                rows.append({"code": code, "name": (k["ar"] if ar else k["en"]) + (" *" if now else ""),
                             "value": _fmt(k["value"], k["unit"], ar),
                             "prev": _fmt(cmp_.get("value"), k["unit"], ar) if cmp_ else "—",
                             "chg": cmp_.get("change_pct") or "—"})
            doc.table(kcols, rows)
            if now_rows:
                doc.paragraph(L(f"* Current position on {asof} — the period does not apply; no previous-period comparison.",
                                f"* الموقف الحالي في {asof} — لا تنطبق الفترة ولا توجد مقارنة بالفترة السابقة."))
        doc.section(L("Investor journey", "رحلة المستثمر"))
        fcols = [brand.Col(key="stage", header=L("Stage", "المرحلة"), weight=2.2),
                 brand.Col(key="n", header=L("Investors", "المستثمرون"), weight=1, align="right"),
                 brand.Col(key="c", header=L("From previous stage", "من المرحلة السابقة"), weight=1.2, align="right"),
                 brand.Col(key="o", header=L("Of registered", "من المسجلين"), weight=1.2, align="right")]
        doc.table(fcols, [{"stage": s["ar"] if ar else s["en"], "n": s["value"],
                           "c": f"{s['conversion_pct']}%" if s["conversion_pct"] else "—",
                           "o": f"{s['of_registered_pct']}%" if s["of_registered_pct"] else "—"} for s in figs["funnel"]])
        for key, section, ext in TABLES:
            if external and not ext:
                continue
            part = _table(key, section, grant, figs["period"], lang, asof)
            if part is not None:
                _tables(doc, [part], lang)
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
                 brand.Col(key="def", header=L("Definition", "التعريف"), weight=3.0, wrap=True),
                 brand.Col(key="src", header=L("Source", "المصدر"), weight=1.4, wrap=True)]
        drows = []
        texts = kpis.edited_texts()
        for sec in figs["sections"]:
            for code in sec["kpis"]:
                d = kpis.shown(kpis.BY_CODE[code], texts)
                drows.append({"code": code, "def": d["definition_ar" if ar else "definition_en"],
                              "src": d["source_ar" if ar else "source_en"]})
        doc.table(dcols, drows)
        doc.section(L("Data still being completed", "بيانات قيد الاستكمال"))
        comp = pack.data_completion_notes
        if comp:
            doc.paragraph(comp)
        for item in (pack.figures.get("completion") or {}).get("open_checks", []):
            state = (L("no data yet", "لا توجد بيانات بعد") if not item["available"]
                     else f"{item['failing']} / {item['records']}")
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
            doc.paragraph(L(f"Archived operating documents: {total} (by type and archive status in the internal version).",
                            f"المستندات التشغيلية المؤرشفة: {total} (حسب النوع وحالة الأرشفة في النسخة الداخلية)."))
        doc.paragraph(L(f"Prepared by {user.email} · {grant.role_name_en}", f"أعدّها {user.email} · {grant.role_name_ar}")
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


def _tables(doc, parts, lang):
    from apps.reports import brand

    from .exports import _PDF_WEIGHT, _header, _label, pdf_label, pdf_raw

    fmt = {"money": "money", "int": "int", "percent": "pct", "date": "date", "datetime": "date"}
    for t_en, t_ar, cols, rows, totals, _p in parts:
        doc.section(t_ar if lang == "ar" else t_en)
        use = cols[:7]
        bcols = [brand.Col(key=c.key, header=_header(c, lang), fmt=fmt.get(c.type, ""), raw=pdf_raw(c),
                           weight=_PDF_WEIGHT.get(c.type, 1.2),
                           align="right" if c.type in ("money", "int", "number", "percent") else "left") for c, _m in use]
        shown = [{c.key: (_label(r.get(c.key), c, lang) if pdf_label(c, ("date",)) else r.get(c.key))
                  for c, _m in use} for r in rows[:60]]
        doc.table(bcols, shown, empty="لا توجد سجلات." if lang == "ar" else "No records.",
                  totals={k: v for k, v in (totals or {}).items() if any(c.key == k for c, _ in use)} or None)


BASIS = {"flow": ("Within the period", "داخل الفترة"), "stock_to": ("At the period end", "في نهاية الفترة"),
         "stock": ("Current position at preparation", "الموقف الحالي عند الإعداد")}


def _tables_xlsx(pack, figs, grant, lang, user, external=False):
    """The supporting tables workbook. The external one (M16-D) holds only the aggregated tables,
    built with the external (masked) grant and the external figures."""
    asof = built_on(pack)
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
    for sec in figs["sections"]:
        for code in sec["kpis"]:
            k, d = figs["kpis"][code], kpis.shown(kpis.BY_CODE[code], texts)
            cmp_ = k.get("compare") or {}
            ws.append([code, k["ar"] if ar else k["en"], k["value"], k["unit"], cmp_.get("value"),
                       cmp_.get("change_pct"), d["definition_ar" if ar else "definition_en"],
                       d["source_ar" if ar else "source_en"],
                       BASIS.get(k.get("mode") or "flow", BASIS["flow"])[1 if ar else 0]])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build(pack: FundingPack, user, lang="en", job=None):
    """Compute and store the figures, then build the three files for `user`'s access."""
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
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    pack.internal_file.save(f"capimax-brx-pack-internal-{stamp}.pdf",
                            ContentFile(_pdf(pack, figs, grant, user, lang, external=False)), save=False)
    pack.external_file.save(f"capimax-brx-pack-external-{stamp}.pdf",
                            ContentFile(_pdf(pack, ext_figs, external_grant(grant), user, lang, external=True)), save=False)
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


@handler("funding_pack")
def _job(job):
    pack = FundingPack.objects.get(pk=job.params["pack"])
    build(pack, job.requested_by, job.params.get("lang", "en"), job)
    job.result = {"pack": str(pack.pk)}
    job.row_count = len(pack.figures.get("internal", {}).get("kpis", {}))
