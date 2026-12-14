"""
M13-C4/C5/C6 — downloads.

Any dataset view can be downloaded whole, as every row matching its filters, or as selected
rows / columns only — including rows outside the displayed page. Files are built by the jobs
engine in the background (the panel stays usable) and every file states the platform, the
report, the period, the filters, the currencies, the extraction date and who extracted it.

* Excel (.xlsx) and CSV for statements; branded PDF for approved summaries.
* The staff member's permission grant is applied AGAIN when the file is built, through the
  same render path as the screen (P-05: screen = search = export). The export capability
  itself is checked: `none` refuses, `masked` produces an aggregated / identity-hidden file.
* Every export is written to the audit log (M15-C4).
"""
from __future__ import annotations

import csv
import io
from dataclasses import replace
from decimal import Decimal

from django.core.files.base import ContentFile
from django.utils import timezone

from . import audit
from .datasets import base as ds_base
from .jobs import handler, progress
from .models import Access, AuditLog
from .permissions import Grant, grant_for

PLATFORM = "Capimax BRX — Control Center"
MAX_ROWS = 200_000
PDF_MAX_ROWS = 2_000
PDF_MAX_COLS = 8
FORMATS = ("xlsx", "csv", "pdf")


class ExportError(Exception):
    pass


# --------------------------------------------------------------------------- #
# Permission for exports
# --------------------------------------------------------------------------- #
def export_grant(grant: Grant) -> Grant:
    """The grant a file is built with. Export `none` → refused; `masked` → every data category
    is at most masked (aggregated / identity hidden); full / view → the screen grant."""
    if grant is None:
        raise ExportError("No Control Center access.")
    level = grant.level("export")
    if level == Access.NONE:
        raise ExportError("Your role cannot download data.")
    if level != Access.MASKED:
        return grant
    capped = {}
    for cap, lvl in grant.levels.items():
        capped[cap] = lvl if lvl in (Access.MASKED, Access.NONE) else Access.MASKED
    return replace(grant, levels=capped)


# --------------------------------------------------------------------------- #
# Rows
# --------------------------------------------------------------------------- #
def collect(ds, params: dict, grant: Grant, job=None, lang: str = "en"):
    """(columns [(Col, mode)], rows [dict], totals, total_count) for the whole selection."""
    qs = ds_base.apply_filters(ds, ds.queryset(), params, grant)
    cols = ds_base.visible_columns(ds, grant, params.get("columns"))
    total = qs.count()
    if total > MAX_ROWS:
        raise ExportError(f"{total:,} rows match — narrow the filters to {MAX_ROWS:,} rows or fewer.")
    rows = []
    # Names (e.g. a project's Arabic name) in the file's language while the rows are read — then the
    # reader's language again (an approval builds its file inside the reader's own request).
    token = ds_base.LANG.set("ar" if lang == "ar" else "en")
    try:
        ordered = ds_base._sort(ds, qs, params.get("sort"), grant)
        for i, obj in enumerate(ordered.iterator(chunk_size=2000)):
            rows.append(ds_base.render_row(ds, obj, cols))
            if job is not None and i % 2000 == 0 and total:
                progress(job, 5 + int(80 * i / total))
    finally:
        ds_base.LANG.reset(token)
    totals = ds_base.aggregates(ds, qs, cols)
    return cols, rows, totals, total


def _ar_day(v):
    """2026-11-01 → "1 نوفمبر 2026": an ISO date inside Arabic text is re-ordered by the
    right-to-left layout, a spelled-out date is not."""
    if not v:
        return v
    import datetime as _dt

    from apps.reports.doc_strings import MONTHS
    try:
        d = v if isinstance(v, _dt.date) else _dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return v
    return f"{d.day} {MONTHS['ar'][d.month - 1]} {d.year}"


def period_text(frm, to, ar: bool) -> str:
    """A date range in the file's language: Arabic reads right-to-left, so it is spelled out
    ("من … إلى …") instead of an arrow that would read end-first."""
    if not frm and not to:
        return "كل الفترات" if ar else "All dates"
    if ar:
        if frm and to and str(frm)[:4] == str(to)[:4] and len(str(frm)) >= 10 and len(str(to)) >= 10:
            # same year: the year once ("من 1 أكتوبر إلى 31 ديسمبر 2026"); same month: the month once too
            f, t = _ar_day(frm).rsplit(" ", 1)[0], _ar_day(to)
            if str(frm)[:7] == str(to)[:7]:
                f = f.split(" ", 1)[0]
            return f"من {f} إلى {t}"
        frm, to = _ar_day(frm), _ar_day(to)
        if frm and to:
            return f"من {frm} إلى {to}"
        return f"من {frm}" if frm else f"حتى {to}"
    return f"{frm or '…'} → {to or '…'}"


def changes_text(changes: dict, ar: bool) -> str:
    """M15-C3: an audit diff in a file reads as on screen — "Status: pending → completed; Role: — → Finance"."""
    import json

    def one(x):
        if x is None or x == "":
            return "—"
        return json.dumps(x, ensure_ascii=False) if isinstance(x, (dict, list)) else str(x)

    from .field_names import field_label

    import re

    from .datasets.helpers import AR, value_en
    from .field_names import team_names

    teams = team_names()

    def one_value(x):
        # a stored date-time reads as the rest of the file does ("2026-12-14 06:12"), never raw ISO text
        if isinstance(x, str) and len(x) >= 16 and x[4] == "-" and x[10] == "T":
            return x[:10] + " " + x[11:16]
        # as on screen: yes / no, a coded value by its label, a period as a date range
        if isinstance(x, bool):
            return ("نعم" if x else "لا") if ar else ("Yes" if x else "No")
        if isinstance(x, str) and re.fullmatch(r"[a-z][a-z_]*", x) and x in AR:
            return AR[x] if ar else value_en(x)
        if isinstance(x, str) and x in teams:
            return teams[x][1] if ar else teams[x][0]
        if isinstance(x, dict) and x and set(x) <= {"from", "to"}:
            return period_text(x.get("from"), x.get("to"), ar)
        return one(x)

    arrow = "←" if ar else "→"
    parts = []
    for k, v in changes.items():
        if k == "id":
            continue
        name = field_label(k, "ar" if ar else "en")
        if isinstance(v, list) and len(v) == 2:          # older rows kept a change as [before, after]
            v = {"before": v[0], "after": v[1]}
        if isinstance(v, dict) and ("before" in v or "after" in v):
            parts.append(f"{name}: {one_value(v.get('before')) + f' {arrow} ' if 'before' in v else ''}{one_value(v.get('after'))}")
        else:
            parts.append(f"{name}: {one_value(v)}")
    return "; ".join(parts)


def _filter_text(f, v, ar: bool) -> str:
    """A filter's value as words: a date range as a period, choices by their labels."""
    if isinstance(v, dict):
        if "from" in v or "to" in v:
            return period_text(v.get("from"), v.get("to"), ar)
        lo, hi = v.get("min"), v.get("max")
        if lo not in (None, "") and hi not in (None, ""):
            return f"{lo} – {hi}"
        if lo not in (None, ""):
            return f"≥ {lo}"
        if hi not in (None, ""):
            return f"≤ {hi}"
        return ""
    try:
        choices = f.choices() if callable(f.choices) else f.choices
    except Exception:
        choices = None

    def one(x):
        if isinstance(choices, dict) and str(x) in choices:
            lab = choices[str(x)]
            return str(lab[1] if ar else lab[0]) if isinstance(lab, (list, tuple)) else str(lab)
        if isinstance(x, bool) or str(x).lower() in ("true", "false"):
            yes = x is True or str(x).lower() == "true"
            return ("نعم" if yes else "لا") if ar else ("Yes" if yes else "No")
        return str(x)

    return "، ".join(map(one, v)) if ar and isinstance(v, list) else ", ".join(map(one, v)) if isinstance(v, list) else one(v)


def describe(ds, params: dict, lang: str, grant=None) -> list[tuple[str, str]]:
    """The metadata block every file starts with (only the filters this role's list applied)."""
    ar = lang == "ar"
    period = params.get("period") or {}
    p = period_text(period.get("from"), period.get("to"), ar)
    parts = []
    for f in ds.filters:
        v = (params.get("filters") or {}).get(f.key)
        if v in (None, "", [], {}) or not ds_base.filter_usable(f, grant):
            continue
        parts.append(f"{f.ar if ar else f.en}: {_filter_text(f, v, ar)}")
    if params.get("q"):
        parts.append(("بحث" if ar else "Search") + f": {params['q']}")
    units = {"day": ("day", "اليوم"), "week": ("week", "الأسبوع"), "month": ("month", "الشهر"),
             "quarter": ("quarter", "الربع"), "year": ("year", "السنة")}
    none = "(غير محدد)" if ar else "(none)"
    for key, val in (params.get("where") or {}).items():
        if key.startswith("period:"):
            unit = key.split(":", 1)[1].partition("@")[0]
            u = units.get(unit, (unit, unit))[1 if ar else 0]
            shown = (("بدون تاريخ" if ar else "no date") if val in (None, "")
                     else str(val)[:10])
            parts.append((f"شريحة الرسم ({u})" if ar else f"Chart bar ({u})") + f": {shown}")
            continue
        c = ds.col(key)
        if c is None:
            continue
        if grant is not None and grant.column_mode(c.cap) != "raw":
            parts.append(("شريحة الرسم: عمود محجوب" if ar else "Chart bar: a hidden column"))
            continue
        parts.append(((c.ar if ar else c.en) + f" = {none if val in (None, '') else _label(val, c, lang)}"))
    if params.get("dq"):
        from .quality import BY_CODE as DQ

        chk = DQ.get(str(params["dq"]))
        parts.append(("فحص جودة البيانات" if ar else "Data-quality check") + f": {(chk.ar if ar else chk.en) if chk else params['dq']}")
    if params.get("ids"):
        n = len(params["ids"])
        narrowed = any(params.get(k) for k in ("filters", "q", "where", "dq", "pin")) or bool(period)
        parts.append(("صفوف محددة" if ar else "Selected rows") + f": {n}"
                     + ((" (ما يطابق منها الفلاتر فقط)" if ar else " (only those that also match the filters)")
                        if narrowed else ""))
    if params.get("pin"):
        # the same words as the list's chip ("Snapshot of: close of 2026-11-30 (rebuilt)"), never a raw id
        from .datasets.base import pin_text

        named = {t["key"]: t for t in pin_text(ds, params["pin"]) if t["value_en"]}
        for key, val in params["pin"].items():
            t = named.get(key)
            if t:
                parts.append(f"{t['ar'] if ar else t['en']}: {t['value_ar'] if ar else t['value_en']}")
            else:
                parts.append(("مقيد بالسجل" if ar else "Limited to record") + f": {val}")
    filters = "; ".join(parts) or ("بدون" if ar else "None")
    test = (("تشمل بيانات الاختبار" if ar else "Includes test data") if params.get("include_test")
            else ("بيانات حية فقط" if ar else "Live data only (test data excluded)"))
    L = (lambda en, a: a if ar else en)
    return [
        (L("Platform", "المنصة"), PLATFORM),
        (L("Report", "التقرير"), ds.ar if ar else ds.en),
        (L("Period", "الفترة"), p),
        (L("Filters", "الفلاتر"), filters),
        (L("Data", "البيانات"), test),
        (L("Currencies", "العملات"), L("Amounts in USD (reporting currency); original currency and rate kept per transaction",
                                         "المبالغ بالدولار الأمريكي (عملة التقارير)، والعملة الأصلية وسعر الصرف محفوظان لكل عملية")),
        (L("Extracted", "تاريخ الاستخراج"), timezone.localtime().strftime("%Y-%m-%d %H:%M %Z")),
    ]


def _header(c, lang):
    h = c.ar if lang == "ar" else c.en
    return f"{h} (UTC)" if c.type == "datetime" else h   # every time the platform keeps is UTC


def when(v, c):
    """E15: a date / date-time value as a real date (date) or a naive UTC datetime (datetime) —
    what Excel needs to sort and filter it — or None when it is not one."""
    import datetime as _dt

    if v in (None, "") or c.type not in ("date", "datetime"):
        return None
    if isinstance(v, _dt.datetime):
        d = v
    elif isinstance(v, _dt.date):
        return v
    else:
        try:
            d = _dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        except ValueError:
            try:
                return _dt.date.fromisoformat(str(v)[:10])
            except ValueError:
                return None
    if c.type == "date":
        return d.date()
    if timezone.is_aware(d):
        d = d.astimezone(_dt.timezone.utc).replace(tzinfo=None)
    return d.replace(second=0, microsecond=0)


def xl_value(v, c, lang):
    """A cell for Excel: real dates / date-times, otherwise the same words as CSV."""
    w = when(v, c)
    return w if w is not None else _label(v, c, lang)


def xl_format(ws, col_index, c, first_row):
    fmt = {"money": "#,##0.00", "date": "yyyy-mm-dd", "datetime": "yyyy-mm-dd hh:mm"}.get(c.type)
    if fmt:
        for row in ws.iter_rows(min_row=first_row, min_col=col_index, max_col=col_index):
            row[0].number_format = fmt


def _cell(v, c):
    if v is None:
        return ""
    if c.type in ("money", "number", "percent") and v not in ("",):
        try:
            return float(Decimal(str(v)))
        except Exception:
            return v
    if c.type == "int":
        try:
            return int(v)
        except Exception:
            return v
    if isinstance(v, (dict, list)):
        import json

        return json.dumps(v, ensure_ascii=False)
    if c.choices and str(v) in c.choices:
        en, ar = c.choices[str(v)]
        return v if not en else en
    return v


def _label(v, c, lang):
    w = when(v, c)
    if w is not None:  # E15: "2026-11-04 09:30" (UTC, said in the header) — never raw ISO text
        return w.isoformat() if c.type == "date" else w.strftime("%Y-%m-%d %H:%M")
    if c.type == "changes" and isinstance(v, dict):   # M15-C3: "field: before → after" in words
        return changes_text(v, lang == "ar")
    if c.choices and str(v) in c.choices:
        en, ar = c.choices[str(v)]
        return ar if lang == "ar" else en
    if c.type == "status" and isinstance(v, bool):  # e.g. an account's is_active, shown as on screen
        return ("نشط" if v else "غير نشط") if lang == "ar" else ("Active" if v else "Inactive")
    if c.type == "status" and isinstance(v, str) and v:
        from .datasets.helpers import AR, value_en

        return AR.get(v, value_en(v)) if lang == "ar" else value_en(v)
    if c.type == "country" and isinstance(v, str) and v:
        from .country_names import country_label

        return country_label(v, lang)
    if c.type == "bool" and isinstance(v, bool):
        return ("نعم" if v else "لا") if lang == "ar" else ("Yes" if v else "No")
    if getattr(c, "localize", None) is not None and isinstance(v, str) and v:
        return c.localize(v, lang)
    return _cell(v, c)


def pdf_raw(c) -> bool:
    """A PDF cell shown exactly as stored: a person's name, an e-mail or a reference must never be
    "translated" (the PDF translator would turn an investor called like a property into that property's
    Arabic name)."""
    return (c.category == "personal" or c.type in ("email", "ref", "hash", "address")
            or (c.field or "").rsplit("__", 1)[-1] in _OWN_NAMES)


# Fields that hold a person's or a company's own name (never a property's).
_OWN_NAMES = {"full_name", "first_name", "last_name", "contact_name", "company_name", "account_holder_name",
              "member_name", "bank_name", "file_name"}


def pdf_label(c, extra=()) -> bool:
    """Whether a PDF shows a column's values through `_label` (words in the file's language) rather
    than as stored."""
    return (c.type in ("status", "bool", "country", "changes", *extra) or bool(c.choices)
            or getattr(c, "localize", None) is not None)


_PDF_WEIGHT = {"ref": 1.75,  # a 16-character reference (ENT-CAAADF0E3BC4) fits whole
               "date": 1.2, "datetime": 1.2, "email": 1.8, "money": 1.0, "number": 0.9,
               "int": 0.65, "percent": 0.75, "status": 1.0, "bool": 0.6, "country": 0.9, "hash": 1.2,
               "address": 1.4, "text": 1.4}


# --------------------------------------------------------------------------- #
# Writers
# --------------------------------------------------------------------------- #
def to_xlsx(ds, meta, cols, rows, totals, lang, extracted_by) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = ("التقرير" if lang == "ar" else "Report")[:31]
    if lang == "ar":
        ws.sheet_view.rightToLeft = True
    bold = Font(bold=True)
    head_fill = PatternFill("solid", fgColor="0A2928")
    head_font = Font(bold=True, color="FFFFFF")
    ws.append([PLATFORM])
    ws["A1"].font = Font(bold=True, size=14, color="0A2928")
    for k, v in meta[1:]:
        ws.append([k, v])
        ws.cell(row=ws.max_row, column=1).font = bold
    ws.append(["المستخرج" if lang == "ar" else "Extracted by", extracted_by])
    ws.cell(row=ws.max_row, column=1).font = bold
    ws.append(["عدد الصفوف" if lang == "ar" else "Rows", len(rows)])
    ws.cell(row=ws.max_row, column=1).font = bold
    ws.append([])
    ws.append([_header(c, lang) for c, _m in cols])
    hdr = ws.max_row
    for i in range(1, len(cols) + 1):
        cell = ws.cell(row=hdr, column=i)
        cell.fill, cell.font = head_fill, head_font
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for r in rows:
        ws.append([xl_value(r.get(c.key), c, lang) for c, _m in cols])
    for i, (c, _m) in enumerate(cols, start=1):
        xl_format(ws, i, c, hdr + 1)
        ws.column_dimensions[get_column_letter(i)].width = max(12, min(40, len(_header(c, lang)) + 6))
    if totals:
        ws.append([("الإجمالي" if lang == "ar" else "Total") if i == 0 and cols[0][0].key not in totals else
                   _cell(totals.get(c.key), c) if c.key in totals else ""
                   for i, (c, _m) in enumerate(cols)])
        for i in range(1, len(cols) + 1):
            ws.cell(row=ws.max_row, column=i).font = bold
    ws.freeze_panes = ws.cell(row=hdr + 1, column=1)
    # Column definitions (data dictionary excerpt) on a second sheet.
    d = wb.create_sheet("التعريفات" if lang == "ar" else "Definitions")
    if lang == "ar":
        d.sheet_view.rightToLeft = True
    d.append(["العمود" if lang == "ar" else "Column", "التعريف" if lang == "ar" else "Definition"])
    for c, m in cols:
        desc = (c.description_ar if lang == "ar" else c.description_en) or ""
        if m == "masked":
            desc = (desc + " " if desc else "") + ("(مقنّع حسب صلاحيتك)" if lang == "ar" else "(masked for your role)")
        d.append([_header(c, lang), desc])
    d.column_dimensions["A"].width, d.column_dimensions["B"].width = 34, 90
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_csv(ds, meta, cols, rows, totals, lang, extracted_by) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    for k, v in meta:
        w.writerow([k, v])
    w.writerow(["المستخرج" if lang == "ar" else "Extracted by", extracted_by])
    w.writerow(["عدد الصفوف" if lang == "ar" else "Rows", len(rows)])
    w.writerow([])
    w.writerow([_header(c, lang) for c, _m in cols])
    for r in rows:
        w.writerow([_label(r.get(c.key), c, lang) for c, _m in cols])
    if totals:
        w.writerow([("الإجمالي" if lang == "ar" else "Total") if i == 0 and c.key not in totals else
                    totals.get(c.key, "") for i, (c, _m) in enumerate(cols)])
    return buf.getvalue().encode("utf-8-sig")  # BOM so Excel opens Arabic correctly


def labelled_totals(totals, use, lang):
    """The totals row of a PDF table, labelled "Total" in its first column when that column is
    not itself a figure."""
    tot = {k: v for k, v in (totals or {}).items() if any(c.key == k for c, _ in use)}
    if not tot or not use:
        return None
    first = use[0][0]
    if first.key not in tot:
        tot[first.key] = "الإجمالي" if lang == "ar" else "Total"
    return tot


def pdf_summary_fields(fields, extracted_by, lang):
    """The PDF header panel has narrow cells (long values get clipped), so it gets the short form
    of the currency note and the extractor's e-mail and role as two separate fields. Excel / CSV
    keep the full wording."""
    ar = lang == "ar"
    out = []
    for label, value in fields:
        if label in ("Currencies", "العملات"):
            value = "الدولار الأمريكي (عملة التقارير)" if ar else "USD (reporting currency)"
        elif ar and label == "البيانات" and str(value).startswith("بيانات حية"):
            value = "حية فقط (دون بيانات الاختبار)"
        out.append((label, value))
    email, _sep, role = str(extracted_by).partition(" (")
    out.append(("المستخرج" if ar else "Extracted by", email))
    if role:
        out.append(("الدور" if ar else "Role", role.rstrip(")")))
    return out


def to_pdf(ds, meta, cols, rows, totals, lang, extracted_by, title=None) -> bytes:
    from apps.reports import brand
    from apps.reports.doc_lang import doc_language

    fmt = {"money": "money", "int": "int", "percent": "pct", "date": "date", "datetime": "date"}
    use = cols[:PDF_MAX_COLS]
    with doc_language(lang):
        doc = brand.Doc(title=title or (ds.ar if lang == "ar" else ds.en),
                        ref=brand.doc_ref("CC"), subtitle=PLATFORM)
        doc.summary(pdf_summary_fields(
            [(k, v) for k, v in meta[2:5]] + [("عدد الصفوف" if lang == "ar" else "Rows", f"{len(rows):,}"),
                                              (meta[-1][0], meta[-1][1])], extracted_by, lang), cols=3)
        bcols = [brand.Col(key=c.key, header=_header(c, lang), fmt=fmt.get(c.type, ""), raw=pdf_raw(c),
                           weight=_PDF_WEIGHT.get(c.type, 1.2),
                           align="right" if c.type in ("money", "int", "number", "percent") else "left",
                           # Emails / ids never wrap (no spaces) — they are clipped with "…".
                           wrap=c.type == "text" and c.category != "personal")
                 for c, _m in use]
        shown = [{c.key: (_label(r.get(c.key), c, lang) if pdf_label(c) else r.get(c.key))
                  for c, _m in use} for r in rows[:PDF_MAX_ROWS]]
        doc.table(bcols, shown, empty="لا توجد سجلات." if lang == "ar" else "No records.",
                  totals=labelled_totals(totals, use, lang))
        if len(rows) > PDF_MAX_ROWS or len(cols) > PDF_MAX_COLS:
            doc.paragraph(("الملف PDF يعرض أول {r} صف و{c} أعمدة — للبيانات كاملة استخدم Excel أو CSV."
                           if lang == "ar" else
                           "The PDF shows the first {r} rows and {c} columns — use Excel or CSV for the full data.")
                          .format(r=PDF_MAX_ROWS, c=PDF_MAX_COLS))
        return doc.finish()


WRITERS = {"xlsx": (to_xlsx, "xlsx"), "csv": (to_csv, "csv"), "pdf": (to_pdf, "pdf")}


# --------------------------------------------------------------------------- #
# Job
# --------------------------------------------------------------------------- #
def build_file(ds, params: dict, user, fmt: str, lang: str = "en", job=None, title=None):
    """Build the file bytes for `user` (permission re-checked now). Returns (bytes, name, n)."""
    if fmt not in WRITERS:
        raise ExportError("Unknown file format.")
    grant = export_grant(grant_for(user))
    cols, rows, totals, _n = collect(ds, params, grant, job, lang)
    meta = describe(ds, params, lang, grant)
    who = f"{user.email} ({grant.role_name_ar if lang == 'ar' else grant.role_name_en})"
    writer, ext = WRITERS[fmt]
    data = writer(ds, meta, cols, rows, totals, lang, who, title) if fmt == "pdf" else \
        writer(ds, meta, cols, rows, totals, lang, who)
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    name = f"capimax-brx-{ds.key.replace('_', '-')}-{stamp}.{ext}"
    return data, name, len(rows)


@handler("export")
def _export_job(job):
    p = job.params or {}
    if p.get("report") or p.get("template"):
        return _report_job(job, p)
    if p.get("dashboard"):
        return _dashboard_job(job, p)
    ds = ds_base.get(p["dataset"])
    progress(job, 3)
    data, name, n = build_file(ds, p.get("query") or {}, job.requested_by, p.get("format", "xlsx"),
                               p.get("lang", "en"), job=job, title=p.get("title"))
    job.file.save(name, ContentFile(data), save=False)
    job.file_name = name
    job.row_count = n
    job.result = {"dataset": ds.key, "format": p.get("format", "xlsx"), "rows": n}
    audit.log_event(AuditLog.Action.EXPORT, target_type="control.dataset", target_id=ds.key,
                    target_label=ds.en, actor=job.requested_by,
                    meta={"format": p.get("format", "xlsx"), "rows": n, "query": p.get("query") or {},
                          "job": str(job.pk)})


def _dashboard_job(job, p):
    """M01-D: one dashboard screen as a file (indicators + every chart), for the requester."""
    from . import dashboard_file

    progress(job, 3)
    data, name, n = dashboard_file.build_file(p["dashboard"], job.requested_by, p.get("format", "pdf"),
                                              p.get("lang", "en"), period=p.get("period"), scope=p.get("scope"),
                                              compare=p.get("compare", "previous"))
    job.file.save(name, ContentFile(data), save=False)
    job.file_name = name
    job.row_count = n
    job.result = {"dashboard": p["dashboard"], "format": p.get("format", "pdf"), "rows": n}
    audit.log_event(AuditLog.Action.EXPORT, target_type="control.dashboard", target_id=p["dashboard"],
                    target_label=p.get("title") or p["dashboard"], actor=job.requested_by,
                    meta={"format": p.get("format", "pdf"), "rows": n, "period": p.get("period"),
                          "scope": p.get("scope") or {}, "job": str(job.pk)})


def _report_job(job, p):
    """A library report (R-xx) or a saved template, every section, for the requester."""
    from . import reports

    progress(job, 3)
    report = reports.BY_CODE.get(p["report"]) if p.get("report") else None
    data, name, n = reports.build_report_file(
        report, job.requested_by, p.get("format", "xlsx"), p.get("lang", "en"), period=p.get("period"),
        subject_id=p.get("subject_id"), template_config=p.get("template_config"), title=p.get("title"), job=job,
        options=p.get("options"))
    job.file.save(name, ContentFile(data), save=False)
    job.file_name = name
    job.row_count = n
    job.result = {"report": p.get("report") or "", "template": p.get("template") or "",
                  "format": p.get("format", "xlsx"), "rows": n}
    audit.log_event(AuditLog.Action.EXPORT, target_type="control.report",
                    target_id=p.get("report") or p.get("template") or "", target_label=p.get("title") or "",
                    actor=job.requested_by,
                    meta={"format": p.get("format", "xlsx"), "rows": n, "period": p.get("period"),
                          "subject_id": p.get("subject_id"), "job": str(job.pk)})
