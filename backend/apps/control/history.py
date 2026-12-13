"""
M14 — data dictionary, reports as of a reference date and the approved-reports archive.

* Dictionary (DF-20): seeded from the live registries — every data source, every field, every
  KPI — so it can never drift from what the screens compute. Staff add the owning team and may
  rewrite a definition; an edited or approved definition is kept on later re-seeds.
* As of a date (DF-16 / AT-8): the snapshot that closed that day; when none exists the answer is
  "unavailable", never zero (M14-C3).
* Approved reports (M14-C5): a frozen PDF + the exact figures + a fingerprint; comparing with
  today shows what moved since, and corrections are recorded against the approved copy.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from decimal import Decimal

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from . import kpis, reports
from .exports import ExportError
from .datasets import all_datasets
from .datasets import base as ds_base
from .models import ApprovedReport, DataDictionaryEntry, ReportCorrection, Snapshot

CATEGORY_TEXT = {
    "general": ("General (every role)", "عام (لكل الأدوار)"),
    "numbers": ("Numbers & reports", "الأرقام والتقارير"),
    "personal": ("Personal data", "البيانات الشخصية"),
    "id_documents": ("Identity documents", "المستندات التعريفية"),
    "bank": ("Full bank data", "البيانات البنكية الكاملة"),
}
TYPE_TEXT = {
    "text": ("text", "نص"), "ref": ("reference", "مرجع"), "money": ("amount in USD", "مبلغ بالدولار"),
    "number": ("number", "رقم"), "int": ("whole number", "عدد صحيح"), "percent": ("percentage", "نسبة مئوية"),
    "date": ("date", "تاريخ"), "datetime": ("date & time", "تاريخ ووقت"), "status": ("status", "حالة"),
    "bool": ("yes / no", "نعم / لا"), "email": ("e-mail", "بريد إلكتروني"), "country": ("country", "دولة"),
}
LIVE = ("Live — read from the records each time it is shown.", "مباشر — يُقرأ من السجلات في كل مرة يُعرض فيها.")


# --------------------------------------------------------------------------- #
# Dictionary
# --------------------------------------------------------------------------- #
def _model_label(ds):
    try:
        m = ds.base_queryset().model
        return f"{m._meta.app_label}.{m.__name__}"
    except Exception:  # pragma: no cover - every dataset has a model
        return ds.key


def _field_entry(ds, c):
    model = _model_label(ds)
    t_en, t_ar = TYPE_TEXT.get(c.type, (c.type, c.type))
    cat_en, cat_ar = CATEGORY_TEXT.get(c.cap, CATEGORY_TEXT["numbers"])
    if c.field:
        src_en = src_ar = f"{model} · {c.field}"
        m_en, m_ar = "Stored value.", "قيمة محفوظة كما هي."
    elif c.annot is not None:
        src_en, src_ar = f"{model} · {ds.en}", f"{model} · {ds.ar}"
        m_en, m_ar = "Calculated by the database from the linked records.", "تُحسب في قاعدة البيانات من السجلات المرتبطة."
    else:
        src_en, src_ar = f"{model} · {ds.en}", f"{model} · {ds.ar}"
        m_en, m_ar = "Calculated from the record when it is shown.", "تُحسب من السجل عند عرضه."
    if c.agg:
        m_en += f" Totals row: {c.agg}."
        m_ar += f" صف الإجمالي: {'مجموع' if c.agg == 'sum' else 'متوسط' if c.agg == 'avg' else 'عدد'}."
    d_en = c.description_en or f"{c.en} of each record in {ds.en} ({t_en}; {cat_en})."
    d_ar = c.description_ar or f"{c.ar} لكل سجل في {ds.ar} ({t_ar}؛ {cat_ar})."
    return {"kind": "field", "key": f"field.{ds.key}.{c.key}", "name_en": f"{ds.en} — {c.en}",
            "name_ar": f"{ds.ar} — {c.ar}", "definition_en": d_en, "definition_ar": d_ar,
            "source": src_en, "source_ar": src_ar, "method": m_en, "method_ar": m_ar,
            "refresh": LIVE[0], "refresh_ar": LIVE[1], "module": ds.module, "dataset": ds.key,
            "data_category": c.cap}


def registry_entries():
    out = []
    for ds in all_datasets().values():
        out.append({"kind": "dataset", "key": f"dataset.{ds.key}", "name_en": ds.en, "name_ar": ds.ar,
                    "definition_en": ds.description_en or f"{ds.en}: one row per record.",
                    "definition_ar": ds.description_ar or f"{ds.ar}: صف لكل سجل.",
                    "source": _model_label(ds), "source_ar": _model_label(ds),
                    "method": "Live records" + (" · test data excluded by default" if ds.test_field else "") + ".",
                    "method_ar": "سجلات مباشرة" + (" · بيانات الاختبار مستبعدة افتراضياً" if ds.test_field else "") + ".",
                    "refresh": LIVE[0], "refresh_ar": LIVE[1], "module": ds.module, "dataset": ds.key,
                    "data_category": ""})
        out.extend(_field_entry(ds, c) for c in ds.columns)
    for k in kpis.KPIS:
        d = kpis.definition(k)
        out.append({"kind": "kpi", "key": f"kpi.{k.code.lower()}", "name_en": f"{k.code} {k.en}",
                    "name_ar": f"{k.code} {k.ar}", "definition_en": d["definition_en"], "definition_ar": d["definition_ar"],
                    "source": d["source_en"], "source_ar": d["source_ar"], "method": d["method_en"],
                    "method_ar": d["method_ar"], "refresh": d["refresh_en"], "refresh_ar": d["refresh_ar"],
                    "module": "M01", "dataset": d["dataset"], "data_category": "numbers"})
    return out


def seed_dictionary() -> dict:
    """Create / refresh every entry from the registries. Kept on refresh: owning team, approval
    and any definition edited in the panel. Entries no longer in the registry are removed unless
    approved (an approved definition is a record of what was agreed)."""
    entries = registry_entries()
    existing = {e.key: e for e in DataDictionaryEntry.objects.all()}
    created = updated = 0
    with transaction.atomic():
        for row in entries:
            e = existing.pop(row["key"], None)
            if e is None:
                DataDictionaryEntry.objects.create(**row)
                created += 1
                continue
            changed = False
            for f, v in row.items():
                if f in ("definition_en", "definition_ar") and (e.definition_edited or e.approved):
                    continue
                if getattr(e, f) != v:
                    setattr(e, f, v)
                    changed = True
            if changed:
                e.save()
                updated += 1
        stale = [e.pk for e in existing.values() if not e.approved]
        removed = DataDictionaryEntry.objects.filter(pk__in=stale).delete()[0] if stale else 0
    return {"created": created, "updated": updated, "removed": removed, "total": len(entries)}


# --------------------------------------------------------------------------- #
# As of a reference date
# --------------------------------------------------------------------------- #
def closing_snapshot(day: dt.date):
    """The snapshot that holds the figures at the CLOSE of `day`: the daily / month-end run taken
    just after that midnight (day + 1, before noon). Failing that, only a MANUAL snapshot taken
    during `day` itself (B4) — never `day`'s own early-morning run, which is the close of the day
    BEFORE. A manual one is a reading during the day, not the close (see `is_close`)."""
    tz = timezone.get_current_timezone()
    start_next = timezone.make_aware(dt.datetime.combine(day + dt.timedelta(days=1), dt.time.min), tz)
    snap = (Snapshot.objects.filter(as_of__gte=start_next, as_of__lt=start_next + dt.timedelta(hours=12))
            .exclude(kind=Snapshot.Kind.MANUAL).order_by("as_of").first())
    if snap is None:
        start = start_next - dt.timedelta(days=1)
        snap = (Snapshot.objects.filter(as_of__gte=start, as_of__lt=start_next, kind=Snapshot.Kind.MANUAL)
                .order_by("-as_of").first())
    return snap


def is_close(snap, day: dt.date) -> bool:
    """True when `snap` is the scheduled run just after `day` (the figures at its close)."""
    return snap is not None and snap.kind != Snapshot.Kind.MANUAL and timezone.localtime(snap.as_of).date() > day


def month_ends(limit=24):
    """Month ends that have a closing snapshot — the reference dates offered in the panel."""
    out = []
    for s in Snapshot.objects.filter(kind=Snapshot.Kind.MONTH_END).order_by("-as_of")[:limit]:
        local = timezone.localtime(s.as_of).date()
        out.append({"date": (local - dt.timedelta(days=1)).isoformat(), "snapshot": str(s.pk), "as_of": s.as_of,
                    "reconstructed": s.reconstructed})
    return out


def as_of(day: dt.date, grant, include_test=False) -> dict:
    snap = closing_snapshot(day)
    if snap is None:
        first = Snapshot.objects.order_by("as_of").first()
        return {"date": day.isoformat(), "available": False, "snapshot": None,
                "reason_en": "No snapshot covers this date — figures are unavailable, not zero."
                             + (f" History starts on {timezone.localtime(first.as_of).date().isoformat()}." if first else ""),
                "reason_ar": "لا توجد لقطة تغطي هذا التاريخ — الأرقام غير متاحة وليست صفراً."
                             + (f" يبدأ السجل التاريخي في {timezone.localtime(first.as_of).date().isoformat()}." if first else ""),
                "subjects": []}
    ds = ds_base.get("snapshot_rows")
    params = {"pin": {"snapshot_id": str(snap.pk)}, "include_test": include_test, "group_by": ["subject"],
              "measures": [{"fn": "count", "as": "records"}, {"fn": "distinct", "column": "party", "as": "parties"},
                           {"fn": "sum", "column": "units", "as": "units"}, {"fn": "sum", "column": "amount", "as": "amount"}]}
    res = ds_base.group(ds, params, grant)
    subjects = []
    missing = set((snap.totals or {}).get("unavailable") or ())
    for value, label in ds.col("subject").choices.items():
        if value in missing:
            # B5: a subject a rebuilt snapshot could not rebuild is unavailable — never zero
            subjects.append({"subject": value, "en": label[0], "ar": label[1], "available": False,
                             "records": None, "parties": None, "units": None, "amount": None, "drill": None})
            continue
        g = next((x for x in res["groups"] if x.get("subject") == value), None)
        subjects.append({"subject": value, "en": label[0], "ar": label[1], "available": True,
                         "records": (g or {}).get("records", 0), "parties": (g or {}).get("parties", 0),
                         "units": (g or {}).get("units"), "amount": (g or {}).get("amount"),
                         "drill": {"dataset": ds.key, "params": {"pin": {"snapshot_id": str(snap.pk)},
                                                                  "include_test": include_test,
                                                                  "filters": {"subject": [value]}}}})
    close = is_close(snap, day)
    out = {"date": day.isoformat(), "available": True, "is_close": close,
           "snapshot": {"id": str(snap.pk), "as_of": snap.as_of, "kind": snap.kind,
                        "reconstructed": snap.reconstructed},
           "subjects": subjects}
    if snap.reconstructed:
        out["note_en"], out["note_ar"] = snap.totals.get("note_en", ""), snap.totals.get("note_ar", "")
    if not close:
        t = timezone.localtime(snap.as_of).strftime("%H:%M")
        out["note_en"] = f"No closing snapshot for this date — figures as taken manually at {t} that day, not at its close."
        out["note_ar"] = f"لا توجد لقطة إقفال لهذا التاريخ — الأرقام كما أُخذت يدوياً الساعة {t} في ذلك اليوم، وليست عند الإقفال."
    return out


# --------------------------------------------------------------------------- #
# Approved reports
# --------------------------------------------------------------------------- #
def _num(v):
    if v is None:
        return None
    return str(Decimal(str(v)).normalize()) if not isinstance(v, str) else v


def figures(report, grant, period, subject_id=None, template_config=None, title="", options=None):
    """The headline numbers of a report: every section's record count and totals, KPI values."""
    def _by_names(ds, group_by):
        periods = {"day": ("day", "اليوم"), "week": ("week", "الأسبوع"), "month": ("month", "الشهر"),
                   "quarter": ("quarter", "الربع"), "year": ("year", "السنة")}
        en, ar = [], []
        for b in group_by:
            if b.startswith("period:"):
                e, a = periods.get(b.split(":", 1)[1].split("@")[0], ("period", "الفترة"))
            else:
                c = ds.col(b)
                e, a = (c.en.lower(), c.ar) if c else (b, b)
            en.append(e)
            ar.append(a)
        return " & ".join(en), " و".join(ar)

    out = {}
    if report is not None and report.kind == "kpis":
        for code in report.kpi_codes:
            k = kpis.BY_CODE[code]
            r = kpis.compute(k, grant, period)
            out[code] = {"en": k.en, "ar": k.ar, "value": r["value"], "unit": k.unit}
        return out
    sections = report.sections if report is not None else (reports.template_section(template_config),)
    subject = reports.subject_object(report, subject_id) if report is not None else None
    options = reports.clean_options(sections, options if report is not None else
                                    {"scope": (template_config or {}).get("scope")})
    for i, s in enumerate(sections, 1):
        if not reports.section_included(options, i - 1):
            continue
        ds = ds_base.get(s.dataset)
        sec_en, sec_ar = s.en or ds.en, s.ar or ds.ar
        params = reports.section_params(s, period, subject, reports.section_extra(options, i - 1))
        if s.group_by:
            res = ds_base.group(ds, params, grant)
            for m in s.measures:
                out[f"s{i}.{m[0]}"] = {"en": f"{sec_en} — {m[4] or m[0]}", "ar": f"{sec_ar} — {m[5] or m[0]}",
                                       "value": _num(res["totals"].get(m[0])), "unit": m[3]}
            by_en, by_ar = _by_names(ds, s.group_by)
            out[f"s{i}.groups"] = {"en": f"{sec_en} — lines by {by_en}", "ar": f"{sec_ar} — عدد البنود حسب {by_ar}",
                                   "value": str(len(res["groups"])), "unit": "count"}
        else:
            res = ds_base.query(ds, dict(params, page_size=1), grant)
            out[f"s{i}.records"] = {"en": f"{sec_en} — records", "ar": f"{sec_ar} — السجلات",
                                    "value": str(res["total"]), "unit": "count"}
            for key, val in (res.get("totals") or {}).items():
                c = ds.col(key)
                if c is None:
                    continue
                out[f"s{i}.{key}"] = {"en": f"{sec_en} — {c.en}", "ar": f"{sec_ar} — {c.ar}",
                                      "value": _num(val), "unit": c.type}
    return out


def fingerprint(figs: dict) -> str:
    return hashlib.sha256(json.dumps({k: v["value"] for k, v in sorted(figs.items())}, sort_keys=True,
                                     default=str).encode()).hexdigest()


def narrowed_options(base: dict, extra: dict | None) -> dict:
    """A saved template's options with the approver's additions: the scope and each section's filters
    are merged key by key (the template's own stay), a section choice replaces the template's."""
    out = dict(base or {})
    extra = extra or {}
    if extra.get("scope"):
        out["scope"] = {**(out.get("scope") or {}), **extra["scope"]}
    if extra.get("section_filters"):
        sf = {k: dict(v) for k, v in (out.get("section_filters") or {}).items()}
        for i, f in extra["section_filters"].items():
            sf[str(i)] = {**sf.get(str(i), {}), **(f or {})}
        out["section_filters"] = sf
    for k in ("only", "section_pages", "section_sort"):
        if extra.get(k):
            out[k] = extra[k]
    return out


def approve(*, user, grant, report=None, template=None, period=None, subject_id=None, title="", note="", lang="en",
            options=None, dashboard=None, scope=None):
    """Freeze a report: exact figures + PDF copy, by an approver (who sees the numbers raw)."""
    from .exports import ExportError, period_text

    if dashboard:
        return _approve_dashboard(user=user, grant=grant, screen=dashboard, period=period, scope=scope,
                                  title=title, note=note, lang=lang)

    if report is not None and report.kind == "pack":
        raise reports.ReportError("Funding packs are approved in Funding & acquisition packs.")
    tpl_config = None
    if template is not None:
        if template.library_code:
            report = reports.BY_CODE[template.library_code]
            subject_id = subject_id or template.config.get("subject_id")
            options = narrowed_options(template.config, options)
        else:
            tpl_config = template.config
        title = title or template.name
    if report is None and tpl_config is None:
        raise reports.ReportError("Choose a report.")
    period = kpis.resolve_period(period)
    if report is not None:
        options = reports.clean_options(report.sections, options)
    figs = figures(report, grant, period, subject_id, tpl_config, options=options)
    title = (title or (report.ar if lang == "ar" else report.en))[:200]
    try:
        data, name, _n = reports.build_report_file(report, user, "pdf", lang, period=period, subject_id=subject_id,
                                                   template_config=tpl_config, title=title, options=options)
    except ExportError as e:
        raise reports.ReportError(str(e))
    config = {"period": period, "subject_id": subject_id, "lang": lang}
    if report is not None and (options["scope"] or options["section_filters"] or options.get("only")):
        config["options"] = options
    if tpl_config is not None:
        config["template_config"] = tpl_config
    if template is not None:
        config["template"] = str(template.pk)
    a = ApprovedReport(title=title, library_code=report.code if report else "", config=config,
                       as_of=timezone.now(), period_label=period_text(period['from'], period['to'], lang == "ar"), figures=figs,
                       data_hash=fingerprint(figs), approved_by=user, note=note[:2000])
    a.file.save(name.replace(".pdf", "-approved.pdf"), ContentFile(data), save=False)
    a.save()
    return a


def _approve_dashboard(*, user, grant, screen, period, scope, title, note, lang):
    """M01-D: freeze a dashboard screen — its figures and the PDF of exactly what it shows."""
    from . import dashboard as dash
    from . import dashboard_file
    from .exports import ExportError, period_text

    if screen not in dash.SCREENS:
        raise reports.ReportError("Unknown dashboard screen.")
    period = kpis.resolve_period(period)
    scope = kpis.clean_scope(scope)
    figs = dashboard_file.figures(screen, grant, period, scope)
    _c, en, ar, _k = dash.SCREENS[screen]
    title = (title or (ar if lang == "ar" else en))[:200]
    try:
        data, name, _n = dashboard_file.build_file(screen, user, "pdf", lang, period=period, scope=scope)
    except ExportError as e:
        raise reports.ReportError(str(e))
    config = {"dashboard": screen, "period": period, "lang": lang}
    if scope:
        config["scope"] = scope
    a = ApprovedReport(title=title, library_code="", config=config, as_of=timezone.now(),
                       period_label=period_text(period['from'], period['to'], lang == "ar"), figures=figs,
                       data_hash=fingerprint(figs), approved_by=user, note=note[:2000])
    a.file.save(name.replace(".pdf", "-approved.pdf"), ContentFile(data), save=False)
    a.save()
    return a


def compare(a: ApprovedReport, grant):
    """The approved figures next to the same report computed today (what moved since approval)."""
    report = reports.BY_CODE.get(a.library_code) if a.library_code else None
    cfg = a.config or {}
    try:
        if cfg.get("dashboard"):
            from . import dashboard_file

            now = dashboard_file.figures(cfg["dashboard"], grant, cfg.get("period"), cfg.get("scope"))
        else:
            now = figures(report, grant, cfg.get("period"), cfg.get("subject_id"), cfg.get("template_config"),
                          options=cfg.get("options"))
    except (reports.ReportError, KeyError, ExportError) as e:
        return {"available": False, "reason": str(e), "rows": []}
    rows = []
    for key, f in a.figures.items():
        cur = now.get(key, {}).get("value")
        rows.append({"key": key, "en": f["en"], "ar": f["ar"], "unit": f.get("unit"), "approved": f["value"],
                     "now": cur, "changed": _norm(cur) != _norm(f["value"])})
    return {"available": True, "rows": rows, "changed": sum(1 for r in rows if r["changed"]),
            "fingerprint_now": fingerprint(now)}


def _norm(v):
    if v in (None, ""):
        return None
    try:
        return Decimal(str(v)).normalize()
    except Exception:
        return str(v)


def record_correction(a: ApprovedReport, *, user, figure: str, value_now: str, explanation: str):
    from . import audit
    from .models import AuditLog

    f = a.figures.get(figure)
    if f is None:
        raise reports.ReportError("Unknown figure.")
    c = ReportCorrection.objects.create(report=a, figure=figure, value_as_approved=str(f["value"]),
                                        value_now=str(value_now)[:120], explanation=explanation, recorded_by=user)
    row = audit.log_event(AuditLog.Action.UPDATE, target=a, actor=user,
                          changes={figure: [f["value"], str(value_now)]},
                          meta={"correction": str(c.pk), "explanation": explanation})
    if row is not None:
        from .refs import ref

        c.audit_ref = ref(row)
        c.save(update_fields=["audit_ref"])
    return c
