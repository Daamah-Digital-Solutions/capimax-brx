"""
M01-D (A17) — a dashboard screen as a file: its indicators and every chart as a table, exactly the
figures the screen shows for that period and scope, in PDF / Excel / CSV, Arabic or English. The PDF
is what an approver freezes into the approved-report archive.
"""
from __future__ import annotations

import io

from django.utils import timezone

from . import dashboard, kpis
from .exports import PLATFORM, ExportError, export_grant, period_text
from .permissions import grant_for

UNIT_EN = {"money": "USD", "percent": "%", "hours": "h", "days": "days", "count": ""}
UNIT_AR = {"money": "دولار", "percent": "%", "hours": "ساعة", "days": "يوم", "count": ""}


MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December")
MONTHS_AR = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر",
             "ديسمبر")


def num(v, unit) -> str:
    """A figure as people read it: 1,700.00 for money, 17 for counts."""
    from decimal import Decimal, InvalidOperation

    if v in (None, ""):
        return "—"
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError):
        return str(v)
    if unit in ("count", "int"):
        return f"{int(d):,}"
    if unit in ("hours", "days"):
        return f"{d:,.1f}"
    if unit == "percent" and d != 0 and abs(d) < Decimal("0.01"):
        return "<0.01" if d > 0 else ">-0.01"   # a real, tiny share — never a flat 0.00
    return f"{d:,.2f}"


def _v(v, unit, ar):
    if v is None:
        return "—"
    return f"{num(v, unit)} {(UNIT_AR if ar else UNIT_EN).get(unit, '')}".strip()


def bucket_label(key, label, by: str, ar: bool) -> str:
    """Period buckets read as "June 2026" / "يونيو 2026" instead of a timestamp."""
    import re

    text = str(label if label not in (None, "") else (key if key not in (None, "") else "—"))
    m = re.match(r"^(\d{4})-(\d{2})", str(key or ""))
    if m and str(by).startswith("period:"):
        y, mo = int(m.group(1)), int(m.group(2))
        unit = str(by).split(":", 1)[1].split("@")[0]
        if unit == "year":
            return str(y)
        if unit == "quarter":
            return f"{'الربع' if ar else 'Q'}{(mo - 1) // 3 + 1} {y}"
        if unit == "month":
            return f"{(MONTHS_AR if ar else MONTHS_EN)[mo - 1]} {y}"
        return str(key)[:10]
    return text


def scope_text(scope: dict | None, ar: bool) -> str:
    if not scope:
        return ""
    from .country_names import country_label

    parts = []
    for k, v in scope.items():
        if k == "property":
            from apps.properties.models import Property

            p = Property.objects.filter(pk=v).only("name", "name_ar").first() if str(v).isdigit() else \
                Property.objects.filter(slug=v).only("name", "name_ar").first()
            parts.append(("العقار: " if ar else "Property: ") + ((p.name_ar or p.name) if (p and ar) else
                                                                  (p.name if p else str(v))))
        elif k == "country":
            parts.append(("دولة العقار: " if ar else "Property country: ") + country_label(v, "ar" if ar else "en"))
        elif k == "residence":
            parts.append(("دولة الإقامة: " if ar else "Residence: ") + country_label(v, "ar" if ar else "en"))
        elif k == "party":
            from .refs import ref_for

            parts.append(("الطرف: " if ar else "Party: ") + ref_for("core.user", v))
    return " · ".join(parts)


def clean_compare(raw):
    """M01-C3: what a screen compared with — "previous" (the default), None ("none"), or another period.
    ValueError for anything else."""
    if raw in (None, "", "previous"):
        return "previous"
    if raw == "none":
        return None
    if isinstance(raw, dict):
        return kpis.resolve_period(raw)          # ValueError / TypeError on a bad date
    raise ValueError("Unknown comparison.")


def build_screen(screen: str, grant, period=None, scope=None, compare="previous") -> dict:
    if screen not in dashboard.SCREENS:
        raise ExportError("Unknown dashboard screen.")
    return dashboard.build(screen, grant, kpis.resolve_period(period), compare, scope=scope)


def tables(data: dict, ar: bool, compare="previous") -> list[tuple[str, list[str], list[list]]]:
    """(title, header, rows) — the indicators, then one table per chart that has a title."""
    if compare == "previous":
        prev = "الفترة السابقة" if ar else "Previous period"
    elif compare:
        prev = "فترة المقارنة" if ar else "Compared period"
    else:
        prev = "بلا مقارنة" if ar else "No comparison"
    head = ["الرمز" if ar else "Code", "المؤشر" if ar else "Indicator", "القيمة" if ar else "Value",
            prev, "التغير %" if ar else "Change %"]
    rows = []
    for k in data["kpis"]:
        cmp_ = k.get("compare") or {}
        value = _v(k["value"], k["unit"], ar)
        name = k["ar"] if ar else k["en"]
        if k.get("unavailable_en") and k["value"] is None and not k.get("scope_not_applied"):
            # M14-C3: unavailable, its reason under the name — never a dash that reads as "nothing"
            value = "غير متاح" if ar else "Unavailable"
            name = f"{name} — {k.get('unavailable_ar') or k['unavailable_en']}" if ar else f"{name} — {k['unavailable_en']}"
        if k.get("scope_not_applied"):
            value = "غير متاح لهذا النطاق" if ar else "Not available for this scope"
        cv = _v(cmp_.get("value"), k["unit"], ar) if cmp_ else "—"
        if cmp_.get("unavailable_en"):
            cv = "غير متاح" if ar else "Unavailable"
        rows.append([k["code"], name, value, cv, cmp_.get("change_pct") or "—"])
        ex = k.get("extra") or {}
        if ex.get("en") and ex.get("value") is not None and not k.get("restricted"):
            # The second figure shown under the indicator (e.g. collection: installments only).
            rows.append([k["code"], f"{k['ar'] if ar else k['en']} — {ex['ar'] if ar else ex['en']}",
                         _v(ex["value"], ex["unit"], ar), "—", "—"])
    out = [("المؤشرات" if ar else "Indicators", head, rows)]
    for name, items in (("counts", data.get("counts")), ("funnel", data.get("funnel"))):
        if items:
            t = {"counts": ("الأعداد", "Counts"), "funnel": ("مسار المستثمر", "Investor funnel")}[name]
            out.append((t[0] if ar else t[1], ["البند" if ar else "Item", "القيمة" if ar else "Value"],
                        [[i["ar"] if ar else i["en"], num(i.get("value"), "count" if name == "funnel" or
                                                          "(USD)" not in i.get("en", "") else "money")]
                         for i in items]))
    for ch in data["charts"]:
        title = ch.get("ar") if ar else ch.get("en")
        if not title:
            continue
        series = ch.get("series") or []
        h = ["البند" if ar else "Item"] + [
            f"{s['ar'] if ar else s['en']}" for s in series] + ["النسبة %" if ar else "Share %"]
        body = []
        for r in ch.get("rows") or []:
            label = bucket_label(r.get("key"), r.get("label_ar") if ar else r.get("label_en"), ch.get("by", ""), ar)
            body.append([label] + [num(r["values"].get(s["key"]), s.get("unit")) for s in series]
                        + [r.get("share_pct") or "—"])
        if ch.get("scope_not_applied"):
            body = [["غير متاح لهذا النطاق" if ar else "Not available for this scope"] + [""] * (len(h) - 1)]
        elif ch.get("restricted"):
            body = [["غير متاح لصلاحيتك" if ar else "Not available for your role"] + [""] * (len(h) - 1)]
        out.append((title, h, body))
    return out


def build_file(screen: str, user, fmt: str, lang: str = "en", period=None, scope=None, compare="previous"):
    """Bytes, file name, number of table rows."""
    ar = lang == "ar"
    grant = export_grant(grant_for(user))
    data = build_screen(screen, grant, period, scope, compare)
    tabs = tables(data, ar, compare)
    name = data["ar"] if ar else data["en"]
    who = f"{user.email} ({grant.role_name_ar if ar else grant.role_name_en})"
    p = data["period"]
    if compare:
        cp = kpis.previous_period(p) if compare == "previous" else kpis.resolve_period(compare)
        compared = period_text(cp["from"], cp["to"], ar)
    else:
        compared = "بلا مقارنة" if ar else "No comparison"
    meta = [("الفترة" if ar else "Period", period_text(p["from"], p["to"], ar)),
            # M01-C3: what the figures are compared with, as the screen showed it
            ("مقارنة بـ" if ar else "Compared with", compared),
            ("المستخرج" if ar else "Extracted by", who),
            ("تاريخ الاستخراج" if ar else "Extracted", timezone.localtime().strftime("%Y-%m-%d %H:%M %Z"))]
    st = scope_text(data.get("scope"), ar)
    meta.append(("عوامل التصفية" if ar else "Filters", st or ("لا يوجد" if ar else "None")))
    meta += [("البيانات" if ar else "Data", "بيانات حية فقط (بدون بيانات الاختبار)" if ar
              else "Live data only (test data excluded)"),
             ("العملات" if ar else "Currencies", "المبالغ بالدولار الأمريكي" if ar
              else "Amounts in USD (reporting currency)")]
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    base = f"capimax-brx-dashboard-{screen}-{stamp}"
    n = sum(len(t[2]) for t in tabs)
    if fmt == "pdf":
        from apps.reports import brand
        from apps.reports.doc_lang import doc_language

        with doc_language(lang):
            doc = brand.Doc(title=name, ref=brand.doc_ref("CC"), subtitle=PLATFORM)
            doc.summary(meta, cols=3 if len(meta) <= 3 else 2)
            for title, head, rows in tabs:
                doc.section(title)
                # the name column is the wide one that wraps: the indicator (after its code) or the item
                wide = 1 if head[0] in ("Code", "الرمز") else 0
                cols = [brand.Col(key=f"c{i}", header=h,
                                  weight=2.6 if i == wide else (0.6 if i < wide else 1.1), wrap=i == wide,
                                  max_lines=5 if i == wide else 2,
                                  align="left" if i <= wide else "right", raw=True) for i, h in enumerate(head)]
                doc.table(cols, [{f"c{i}": v for i, v in enumerate(r)} for r in rows])
            return doc.finish(), f"{base}.pdf", n
    if fmt == "csv":
        import csv

        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow([PLATFORM])
        w.writerow([name])
        for k, v in meta:
            w.writerow([k, v])
        for title, head, rows in tabs:
            w.writerow([])
            w.writerow([title])
            w.writerow(head)
            for r in rows:
                w.writerow(r)
        return buf.getvalue().encode("utf-8-sig"), f"{base}.csv", n
    if fmt == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font

        wb = Workbook()
        ws = wb.active
        ws.title = "اللوحة" if ar else "Dashboard"
        if ar:
            ws.sheet_view.rightToLeft = True
        ws.append([PLATFORM])
        ws.append([name])
        for k, v in meta:
            ws.append([k, v])
        for title, head, rows in tabs:
            ws.append([])
            ws.append([title])
            ws[ws.max_row][0].font = Font(bold=True)
            ws.append(head)
            for c in ws[ws.max_row]:
                c.font = Font(bold=True)
            for r in rows:
                ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue(), f"{base}.xlsx", n
    raise ExportError("Unknown file format.")


def figures(screen: str, grant, period=None, scope=None) -> dict:
    """The screen's headline numbers, for the approved archive and its later comparison."""
    from . import kpis

    data = build_screen(screen, grant, period, scope)
    out = {}
    texts = kpis.edited_texts()
    for k in data["kpis"]:
        kpi = kpis.BY_CODE[k["code"]]
        d_en, d_ar = texts.get(kpi.code) or (kpi.def_en, kpi.def_ar)
        # M14-C5: whether the figure is the period's (recomputed the same later) or the position at
        # approval, and the definition it had — so a later comparison never mistakes either for a correction
        out[f"kpi.{k['code']}"] = {"en": k["en"], "ar": k["ar"], "value": k["value"], "unit": k["unit"],
                                   "basis": "position" if kpis.is_position(kpi) else "period",
                                   "definition_en": d_en, "definition_ar": d_ar,
                                   # M14-C3: why a figure is blank — unavailable, never a zero or a change
                                   **({"unavailable_en": k["unavailable_en"], "unavailable_ar": k.get("unavailable_ar")}
                                      if k.get("unavailable_en") else {})}
        ex = k.get("extra") or {}
        if ex.get("en"):
            extra_now = kpi.extra is not None and kpi.extra.mode == "stock"
            out[f"kpi.{k['code']}.extra"] = {"en": f"{k['en']} — {ex['en']}", "ar": f"{k['ar']} — {ex['ar']}",
                                              "value": ex.get("value"), "unit": ex.get("unit"),
                                              "basis": "position" if extra_now else "period",
                                              "definition_en": d_en, "definition_ar": d_ar}
    for ch in data["charts"]:
        if not ch.get("en"):
            continue
        for r in ch.get("rows") or []:
            for s in ch.get("series") or []:
                out[f"{ch['key']}.{r.get('key')}.{s['key']}"] = {
                    "en": f"{ch['en']} — {r.get('label_en')} — {s['en']}",
                    "ar": f"{ch['ar']} — {r.get('label_ar')} — {s['ar']}",
                    "value": r["values"].get(s["key"]), "unit": s.get("unit"),
                    "basis": "position" if ch.get("position") else "period"}
    return out
