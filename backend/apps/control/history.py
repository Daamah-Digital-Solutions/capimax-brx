"""
M14 — data dictionary, reports as of a reference date and the approved-reports archive.

* Dictionary (DF-20): seeded from the live registries — every data source, every field, every
  KPI — so it can never drift from what the screens compute. Staff set the owning team and may
  rewrite a definition; a definition staff edited is kept on later re-seeds, while a system change
  to an approved entry's wording, source or calculation takes effect and withdraws its approval
  (audited) — it is approved again by staff.
* As of a date (DF-16 / AT-8): the snapshot that closed that day; when none exists the answer is
  "unavailable", never zero (M14-C3).
* Approved reports (M14-C5): a frozen PDF + the exact figures + a fingerprint; comparing with
  today shows what moved since, and corrections are recorded against the approved copy.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from decimal import Decimal, InvalidOperation

from django.core.files.base import ContentFile
from django.core.cache import cache
from django.db import connection, transaction
from django.utils import timezone

from . import dictionary_text, kpis, reports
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


# M14-C1: the team that answers for each source, its fields and its KPIs — a staff role (named in
# the reader's language). This is the proposed owner; staff change it in the dictionary, and a team
# set there is never overwritten by a refresh.
OWNER_BY_MODULE = {
    "M01": "executive", "M02": "operations", "M03": "compliance", "M04": "operations", "M05": "operations",
    "M06": "operations", "M07": "operations", "M08": "operations", "M09": "finance", "M10": "finance",
    "M11": "operations", "M12": "customer_service", "M13": "executive", "M14": "operations",
    "M15": "compliance", "M16": "executive",
    "M17": "finance", "M18": "technical", "M19": "finance", "M20": "rights_review",
}
OWNER_BY_DATASET = {
    "commissions": "finance", "lp_transactions": "finance", "rent_periods": "finance",
    "installment_plans": "finance", "installments": "finance", "distributions": "finance",
    "distribution_payouts": "finance", "exceptions": "operations", "chain_wallets": "operations",
    "chain_reads": "operations", "jobs": "operations", "approved_reports": "executive",
    "report_corrections": "executive", "approvals": "finance",
}
OWNER_BY_KPI_GROUP = {"growth": "executive", "sales": "executive", "collection": "finance",
                      "trading": "operations", "finance": "finance", "quality": "operations",
                      "costs": "finance"}
OWNER_BY_KPI = {"K-34": "compliance"}

# How often a source changes, when it is not simply read live from the records.
REFRESH_BY_DATASET = {   # at most 60 characters each (the dictionary's "Update" field)
    "snapshots": ("Daily after 00:05 UTC, and any snapshot taken by hand.",
                  "يومياً بعد 00:05 UTC، ومع أي لقطة تؤخذ يدوياً."),
    "chain_reads": ("Each on-chain check (nightly after 02:00 UTC).",
                    "مع كل فحص على البلوكشين (ليلياً بعد 02:00 UTC)."),
    "recon_runs": ("Each reconciliation (nightly after 02:00 UTC).",
                   "مع كل مطابقة (ليلياً بعد 02:00 UTC)."),
}
REFRESH_BY_DATASET["snapshot_rows"] = REFRESH_BY_DATASET["snapshots"]


def owner_for(kind: str, module: str, dataset: str = "", kpi=None) -> str:
    if kind == "kpi" and kpi is not None:
        return OWNER_BY_KPI.get(kpi.code) or OWNER_BY_KPI_GROUP.get(kpi.group, "executive")
    return OWNER_BY_DATASET.get(dataset) or OWNER_BY_MODULE.get(module, "operations")


def _refresh_of(ds):
    return REFRESH_BY_DATASET.get(ds.key, LIVE)


def _field_entry(ds, c):
    model = _model_label(ds)
    t_en, t_ar = TYPE_TEXT.get(c.type, (c.type, c.type))
    cat_en, cat_ar = CATEGORY_TEXT.get(c.cap, CATEGORY_TEXT["numbers"])
    text = dictionary_text.field_text(ds.key, c.key)
    if c.field:
        src_en, src_ar = f"{ds.en} · {model}.{c.field}", f"{ds.ar} · {model}.{c.field}"
        m_en, m_ar = "Stored value.", "قيمة محفوظة كما هي."
    elif c.annot is not None:
        src_en, src_ar = f"{ds.en} · {model}", f"{ds.ar} · {model}"
        m_en, m_ar = "Calculated by the database from the linked records.", "تُحسب في قاعدة البيانات من السجلات المرتبطة."
    else:
        src_en, src_ar = f"{ds.en} · {model}", f"{ds.ar} · {model}"
        m_en, m_ar = "Calculated from the record when it is shown.", "تُحسب من السجل عند عرضه."
    if text and text[2]:
        m_en, m_ar = text[2], text[3]
    if c.agg:
        m_en += {"sum": " Totals row: the sum.", "avg": " Totals row: the average."}.get(c.agg, " Totals row: the count.")
        m_ar += f" صف الإجمالي: {'المجموع' if c.agg == 'sum' else 'المتوسط' if c.agg == 'avg' else 'العدد'}."
    d_en = c.description_en or (text and text[0]) or f"{c.en} of each record in {ds.en} ({t_en}; {cat_en})."
    d_ar = c.description_ar or (text and text[1]) or f"{c.ar} لكل سجل في {ds.ar} ({t_ar}؛ {cat_ar})."
    refresh = _refresh_of(ds)
    return {"kind": "field", "key": f"field.{ds.key}.{c.key}", "name_en": f"{ds.en} — {c.en}",
            "name_ar": f"{ds.ar} — {c.ar}", "definition_en": d_en, "definition_ar": d_ar,
            "source": src_en, "source_ar": src_ar, "method": m_en, "method_ar": m_ar,
            "refresh": refresh[0], "refresh_ar": refresh[1], "module": ds.module, "dataset": ds.key,
            "data_category": c.cap, "owner_team": owner_for("field", ds.module, ds.key)}


def registry_entries():
    out = []
    for ds in all_datasets().values():
        text = dictionary_text.dataset_text(ds.key)
        refresh = _refresh_of(ds)
        out.append({"kind": "dataset", "key": f"dataset.{ds.key}", "name_en": ds.en, "name_ar": ds.ar,
                    "definition_en": ds.description_en or (text and text[0]) or f"{ds.en}: one row per record.",
                    "definition_ar": ds.description_ar or (text and text[1]) or f"{ds.ar}: صف لكل سجل.",
                    "source": f"{ds.en} · {_model_label(ds)}", "source_ar": f"{ds.ar} · {_model_label(ds)}",
                    "method": "Live records" + (" · test data excluded by default" if ds.test_field else "") + ".",
                    "method_ar": "سجلات مباشرة" + (" · بيانات الاختبار مستبعدة افتراضياً" if ds.test_field else "") + ".",
                    "refresh": refresh[0], "refresh_ar": refresh[1], "module": ds.module, "dataset": ds.key,
                    "data_category": "", "owner_team": owner_for("dataset", ds.module, ds.key)})
        out.extend(_field_entry(ds, c) for c in ds.columns)
    for k in kpis.KPIS:
        d = kpis.definition(k)
        out.append({"kind": "kpi", "key": f"kpi.{k.code.lower()}", "name_en": f"{k.code} {k.en}",
                    "name_ar": f"{k.code} {k.ar}", "definition_en": d["definition_en"], "definition_ar": d["definition_ar"],
                    "source": d["source_en"], "source_ar": d["source_ar"], "method": d["method_en"],
                    "method_ar": d["method_ar"], "refresh": d["refresh_en"], "refresh_ar": d["refresh_ar"],
                    "module": "M01", "dataset": d["dataset"], "data_category": "numbers",
                    "owner_team": owner_for("kpi", "M01", kpi=k)})
    return out


# What an approval covers: a change to any of these by the system (a new calculation, source or
# wording) withdraws the approval so the new text is approved again — an approved entry is a
# record of what was agreed, never silently rewritten.
APPROVED_TEXT = ("definition_en", "definition_ar", "source", "source_ar", "method", "method_ar")
DICT_FP_KEY = "control:dictionary:fingerprint"
DICT_LOCK = 0x43_4443   # pg advisory lock id for refreshing the dictionary


def seed_dictionary(entries=None) -> dict:
    """Create / refresh every entry from the registries. Kept on refresh: an owning team set in the
    panel and any definition edited there. A system change to an APPROVED entry's wording, source or
    calculation withdraws its approval (audited). Entries no longer in the registry are removed
    unless approved (an approved definition is a record of what was agreed)."""
    from . import audit
    from .models import AuditLog

    entries = registry_entries() if entries is None else entries
    created = updated = 0
    withdrawn = []
    with transaction.atomic():
        if connection.vendor == "postgresql":
            with connection.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(%s)", [DICT_LOCK])
        existing = {e.key: e for e in DataDictionaryEntry.objects.select_for_update()}
        for row in entries:
            row = dict(row)
            team = row.pop("owner_team", "")
            e = existing.pop(row["key"], None)
            if e is None:
                DataDictionaryEntry.objects.create(**row, owner_team=team)
                created += 1
                continue
            changed = []
            for f, v in row.items():
                if f in ("definition_en", "definition_ar") and e.definition_edited:
                    continue
                if getattr(e, f) != v:
                    changed.append((f, getattr(e, f), v))
                    setattr(e, f, v)
            if not e.owner_team and team:
                e.owner_team = team
                changed.append(("owner_team", "", team))
            if not changed:
                continue
            if e.approved and any(f in APPROVED_TEXT for f, _, _ in changed):
                e.approved, e.approved_by, e.approved_at = False, None, None
                withdrawn.append({"key": e.key, "changed": {f: {"before": a, "after": b} for f, a, b in changed
                                                                 if f in APPROVED_TEXT}})
            e.save()
            updated += 1
        stale = [e.pk for e in existing.values() if not e.approved]
        removed = DataDictionaryEntry.objects.filter(pk__in=stale).delete()[0] if stale else 0
        for w in withdrawn:
            audit.log_event(AuditLog.Action.UPDATE, target_type="control.dictionary", target_id=w["key"],
                            target_label=w["key"], changes=w["changed"],
                            meta={"approval_withdrawn": True,
                                  "reason": "The system's wording, source or calculation changed — approve it again."})
    return {"created": created, "updated": updated, "removed": removed, "total": len(entries),
            "approvals_withdrawn": len(withdrawn)}


def _registry_fingerprint(entries) -> str:
    return hashlib.sha256(json.dumps(entries, sort_keys=True, default=str).encode()).hexdigest()


def ensure_dictionary_fresh() -> dict | None:
    """Re-seed when the code's registries changed since this process last checked (a deploy that
    added a field or KPI, or reworded one) — the dictionary is never read stale."""
    entries = registry_entries()
    fp = _registry_fingerprint(entries)
    if cache.get(DICT_FP_KEY) == fp and DataDictionaryEntry.objects.exists():
        return None
    res = seed_dictionary(entries)
    cache.set(DICT_FP_KEY, fp, None)
    return res


# --------------------------------------------------------------------------- #
# As of a reference date
# --------------------------------------------------------------------------- #
CLOSE_WINDOW = dt.timedelta(hours=12)   # a scheduled run up to noon still holds the previous day's close
TIMELY = dt.timedelta(hours=1)           # …and within the first hour it is that close, to the minute


def _start_of(day: dt.date):
    return timezone.make_aware(dt.datetime.combine(day, dt.time.min), timezone.get_current_timezone())


def closing_snapshot(day: dt.date, holdings: bool = False):
    """The snapshot that holds the figures at the CLOSE of `day`: the daily / month-end run taken
    just after that midnight (day + 1, before noon). Failing that, only a MANUAL snapshot taken
    during `day` itself (B4) — never `day`'s own early-morning run, which is the close of the day
    BEFORE. A manual one is a reading during the day, not the close (see `is_close`).

    holdings=True: only a snapshot that holds the units held at that close — a scheduled run taken at
    the time (a rebuilt month end has no holdings, a manual one is not the close)."""
    start_next = _start_of(day + dt.timedelta(days=1))
    runs = (Snapshot.objects.filter(as_of__gte=start_next, as_of__lt=start_next + CLOSE_WINDOW)
            .exclude(kind=Snapshot.Kind.MANUAL))
    if holdings:
        return runs.filter(reconstructed=False).order_by("as_of").first()
    snap = runs.order_by("as_of").first()
    if snap is None:
        start = start_next - dt.timedelta(days=1)
        snap = (Snapshot.objects.filter(as_of__gte=start, as_of__lt=start_next, kind=Snapshot.Kind.MANUAL)
                .order_by("-as_of").first())
    return snap


def close_day(snap) -> dt.date:
    """The day whose close a snapshot holds: a scheduled or rebuilt run before noon closes the day
    before it was taken; a manual one is a reading of its own day."""
    local = timezone.localtime(snap.as_of)
    if snap.kind != Snapshot.Kind.MANUAL and local - _start_of(local.date()) < CLOSE_WINDOW:
        return local.date() - dt.timedelta(days=1)
    return local.date()


def holds_close(snap) -> bool:
    """Whether a snapshot stands for a day's close: a scheduled run taken before noon (the close of the day
    before) or a rebuilt one. A run taken later in the day (the worker was down) is a reading at its time, and
    a manual one is a reading during its day — neither is offered or named as a close."""
    if snap is None or snap.kind == Snapshot.Kind.MANUAL:
        return False
    if snap.reconstructed:
        return True
    local = timezone.localtime(snap.as_of)
    return local - _start_of(local.date()) < CLOSE_WINDOW


def is_close(snap, day: dt.date) -> bool:
    """True when `snap` is the scheduled run taken in the first hour after `day` ended — the figures
    at its close. A run taken later that morning still stands for the close, with a note that it
    also holds what happened between midnight and its time (see `as_of`)."""
    if snap is None or not holds_close(snap) or close_day(snap) != day:
        return False
    return snap.reconstructed or timezone.localtime(snap.as_of) - _start_of(day + dt.timedelta(days=1)) <= TIMELY


def first_day():
    """The first day whose figures are kept: the close held by the earliest snapshot."""
    first = Snapshot.objects.order_by("as_of").first()
    return close_day(first) if first else None


def month_ends(limit=24):
    """Month ends that have a closing snapshot — the reference dates offered in the panel."""
    out, seen = [], set()
    for s in Snapshot.objects.filter(kind=Snapshot.Kind.MONTH_END).order_by("-as_of")[:limit * 2]:
        day = close_day(s)
        if not holds_close(s) or day in seen or len(out) >= limit:   # a run on the 1st after noon is no close
            continue
        seen.add(day)
        out.append({"date": day.isoformat(), "snapshot": str(s.pk), "as_of": s.as_of,
                    "reconstructed": s.reconstructed})
    return out


def as_of(day: dt.date, grant, include_test=False) -> dict:
    snap = closing_snapshot(day)
    if snap is None:
        first = first_day()
        return {"date": day.isoformat(), "available": False, "snapshot": None, "first_day": first,
                "reason_en": "No snapshot covers this date — figures are unavailable, not zero."
                             + (f" History starts on {first.isoformat()}." if first else ""),
                "reason_ar": "لا توجد لقطة تغطي هذا التاريخ — الأرقام غير متاحة وليست صفراً."
                             + (f" يبدأ السجل التاريخي في {first.isoformat()}." if first else ""),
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
    # What the wallet balances held for withdrawals not yet paid out (part of the balance, not spendable):
    # kept by every snapshot taken live; a rebuilt one cannot know it (unavailable, not zero).
    tot = ((snap.totals or {}).get("including_test") if include_test else snap.totals) or {}
    for x in subjects:
        if x["subject"] == "balance" and x["available"]:
            x["reserved"] = tot.get("reserved")
            x["reserved_kept"] = tot.get("reserved") is not None
    close = is_close(snap, day)
    out = {"date": day.isoformat(), "available": True, "is_close": close,
           "snapshot": {"id": str(snap.pk), "as_of": snap.as_of, "kind": snap.kind,
                        "reconstructed": snap.reconstructed, "close_day": close_day(snap)},
           "subjects": subjects}
    t = timezone.localtime(snap.as_of)
    if snap.reconstructed:
        out["note_en"], out["note_ar"] = snap.totals.get("note_en", ""), snap.totals.get("note_ar", "")
    elif snap.kind == Snapshot.Kind.MANUAL:
        hm = t.strftime("%H:%M")
        out["note_en"] = f"No closing snapshot for this date — figures as taken manually at {hm} that day, not at its close."
        out["note_ar"] = f"لا توجد لقطة إقفال لهذا التاريخ — الأرقام كما أُخذت يدوياً الساعة {hm} في ذلك اليوم، وليست عند الإقفال."
    elif not close:
        hm, nd = t.strftime("%H:%M"), t.date().isoformat()
        out["note_en"] = (f"The closing snapshot was taken late, at {hm} on {nd} — it also holds what happened "
                          "between midnight and then.")
        out["note_ar"] = (f"لقطة الإقفال أُخذت متأخرة، الساعة {hm} يوم {nd} — فهي تشمل أيضاً ما حدث بين منتصف "
                          "الليل وذلك الوقت.")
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
        texts = kpis.edited_texts()
        for code in report.kpi_codes:
            k = kpis.BY_CODE[code]
            r = kpis.compute(k, grant, period)
            d_en, d_ar = texts.get(code) or (k.def_en, k.def_ar)
            # M14-C5: the basis (the period's figure, or the position at that moment) and the
            # definition it had — a later comparison never mistakes either for a correction
            out[code] = {"en": k.en, "ar": k.ar, "value": r["value"], "unit": k.unit,
                         "basis": "position" if kpis.is_position(k) else "period",
                         "definition_en": d_en, "definition_ar": d_ar,
                         # M14-C3: why a figure is blank — unavailable, never a zero or a change
                         **({"unavailable_en": r["unavailable_en"], "unavailable_ar": r.get("unavailable_ar")}
                            if r.get("unavailable_en") else {})}
        return out
    sections = report.sections if report is not None else (reports.template_section(template_config),)
    reports.assert_report_allowed(report, grant, sections)      # M15-C1: e.g. the audit trail
    subject = reports.subject_object(report, subject_id) if report is not None else None
    options = reports.clean_options(sections, options if report is not None else
                                    {"scope": (template_config or {}).get("scope")})
    for i, s in enumerate(sections, 1):
        if not reports.section_included(options, i - 1):
            continue
        ds = ds_base.get(s.dataset)
        sec_en, sec_ar = s.en or ds.en, s.ar or ds.ar
        params = reports.section_params(s, period, subject, reports.section_extra(options, i - 1))
        # a section the period does not apply to lists the records as they stand now (E18)
        basis = "period" if (s.use_period and ds.date_field) else "position"
        if s.group_by:
            res = ds_base.group(ds, params, grant)
            for m in s.measures:
                out[f"s{i}.{m[0]}"] = {"en": f"{sec_en} — {m[4] or m[0]}", "ar": f"{sec_ar} — {m[5] or m[0]}",
                                       "value": _num(res["totals"].get(m[0])), "unit": m[3], "basis": basis}
            by_en, by_ar = _by_names(ds, s.group_by)
            out[f"s{i}.groups"] = {"en": f"{sec_en} — lines by {by_en}", "ar": f"{sec_ar} — عدد البنود حسب {by_ar}",
                                   "value": str(len(res["groups"])), "unit": "count", "basis": basis}
        else:
            res = ds_base.query(ds, dict(params, page_size=1), grant)
            out[f"s{i}.records"] = {"en": f"{sec_en} — records", "ar": f"{sec_ar} — السجلات",
                                    "value": str(res["total"]), "unit": "count", "basis": basis}
            for key, val in (res.get("totals") or {}).items():
                c = ds.col(key)
                if c is None:
                    continue
                out[f"s{i}.{key}"] = {"en": f"{sec_en} — {c.en}", "ar": f"{sec_ar} — {c.ar}",
                                      "value": _num(val), "unit": c.type, "basis": basis}
    return out


def copy_allowed(a, grant) -> bool:
    """M15-C1: an approved copy of a report the role may not open (the audit trail, the access log) is
    not theirs to read either — its figures are that report's."""
    cfg = a.config or {}
    if cfg.get("dashboard"):
        # the costs dashboard holds the registers' figures: only for a role that sees expenses and fees
        if cfg.get("dashboard") == "costs":
            return bool(grant.reg("expenses", "view") and grant.reg("fees", "view"))
        return True
    if a.library_code:
        r = reports.BY_CODE.get(a.library_code)
        return r is None or r.kind == "kpis" or reports.report_allowed(r, grant)
    try:
        return reports.report_allowed(None, grant, (reports.template_section(cfg.get("template_config")),))
    except Exception:
        return True


def period_open(period: dict | None, at=None) -> bool:
    """True when the period had not ended yet at `at` (now by default): its figures still move with
    the activity of its remaining days, so a copy approved then is an interim one."""
    if not period or not period.get("to"):
        return False
    try:
        end = dt.date.fromisoformat(str(period["to"])[:10])
    except ValueError:
        return False
    return end >= timezone.localtime(at or timezone.now()).date()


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
            options=None, dashboard=None, scope=None, compare="previous"):
    """Freeze a report: exact figures + PDF copy, by an approver (who sees the numbers raw)."""
    from .exports import ExportError, period_text

    if dashboard:
        return _approve_dashboard(user=user, grant=grant, screen=dashboard, period=period, scope=scope,
                                  title=title, note=note, lang=lang, compare=compare)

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
    config = {"period": period, "subject_id": subject_id, "lang": lang,
              "open_at_approval": period_open(period) and any(f.get("basis") == "period" for f in figs.values()),
              # the approved file's own fingerprint: the copy kept is shown to be the copy approved
              "file_sha256": hashlib.sha256(data).hexdigest()}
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


def _approve_dashboard(*, user, grant, screen, period, scope, title, note, lang, compare="previous"):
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
        # M01-C3: the approved PDF compares with what the screen compared with
        data, name, _n = dashboard_file.build_file(screen, user, "pdf", lang, period=period, scope=scope,
                                                   compare=compare)
    except ExportError as e:
        raise reports.ReportError(str(e))
    config = {"dashboard": screen, "period": period, "lang": lang, "compare": compare,
              "open_at_approval": period_open(period) and any(f.get("basis") == "period" for f in figs.values()),
              "file_sha256": hashlib.sha256(data).hexdigest()}
    if scope:
        config["scope"] = scope
    a = ApprovedReport(title=title, library_code="", config=config, as_of=timezone.now(),
                       period_label=period_text(period['from'], period['to'], lang == "ar"), figures=figs,
                       data_hash=fingerprint(figs), approved_by=user, note=note[:2000])
    a.file.save(name.replace(".pdf", "-approved.pdf"), ContentFile(data), save=False)
    a.save()
    return a


def file_intact(a: ApprovedReport):
    """True / False when the kept PDF still hashes to the fingerprint taken at approval; None when the
    copy predates the fingerprint or its file is gone."""
    want = (a.config or {}).get("file_sha256")
    if not want or not a.file:
        return None
    try:
        h = hashlib.sha256()
        with a.file.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
    except (FileNotFoundError, OSError):
        return None
    return h.hexdigest() == want


def compare(a: ApprovedReport, grant):
    """The approved figures next to the same report computed today — what a later correction moved.

    Only a figure of the period is comparable: recomputed today for the same period it reads the same
    records, so a difference is a change to those records (a correction, a record dated late). A
    position (a balance, an open list — the period does not apply) is the position at approval and
    today's is another day's position; a KPI whose definition changed since approval counts something
    else now. Neither is shown as a change of the approved copy (M14-C5 / T)."""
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
    latest = {}
    for c in a.corrections.order_by("recorded_at"):
        latest[c.figure] = c
    open_at = cfg.get("open_at_approval")
    if open_at is None:   # a copy approved before this was kept with it
        open_at = period_open(cfg.get("period"), a.as_of)
    rows = []
    for key, f in a.figures.items():
        n = now.get(key) or {}
        cur = n.get("value")
        basis = f.get("basis") or n.get("basis") or "period"
        differs = _norm(cur) != _norm(f["value"])
        defined_then, defined_now = f.get("definition_en"), n.get("definition_en")
        # None = not known (a copy approved before definitions were kept with its figures)
        redefined = (defined_then != defined_now) if (defined_then and defined_now) else None
        corr = latest.get(key)
        if basis == "position":
            status = "position"
        elif cur is None and f["value"] is not None and n.get("unavailable_en"):
            # today's figure cannot be computed and says why (e.g. no closing snapshot holds the period's end):
            # unavailable, not a change to record as a correction (M14-C3). A blank with no reason (a total
            # emptied by a refund, a chart bar gone) is a change like any other.
            status = "unavailable"
        elif not differs:
            status = "same"
        elif redefined:
            status = "definition"
        elif corr is not None and _norm(corr.value_now) == _norm(cur):
            status = "corrected"
        else:
            status = "changed"
        rows.append({"key": key, "en": f["en"], "ar": f["ar"], "unit": f.get("unit"), "approved": f["value"],
                     "now": cur, "basis": basis, "status": status, "changed": status == "changed",
                     "definition_changed": redefined,
                     **({"unavailable_en": n.get("unavailable_en"), "unavailable_ar": n.get("unavailable_ar")}
                        if status == "unavailable" else {}),
                     **({"definition_now_en": n.get("definition_en"), "definition_now_ar": n.get("definition_ar")}
                        if redefined else {})})
    period_rows = [r for r in rows if r["basis"] == "period"]
    comparable = [r for r in period_rows if r["status"] != "unavailable"]
    if any(r["status"] != "same" for r in comparable):
        match = False
    elif len(comparable) < len(period_rows) or not period_rows:
        match = None   # a figure unavailable today cannot be said to match (nor to differ)
    else:
        match = True
    return {"available": True, "rows": rows,
            "changed": sum(1 for r in rows if r["status"] == "changed"),
            "corrected": sum(1 for r in rows if r["status"] == "corrected"),
            "redefined": sum(1 for r in rows if r["status"] == "definition"),
            "unavailable": sum(1 for r in rows if r["status"] == "unavailable"),
            "positions": sum(1 for r in rows if r["basis"] == "position"),
            # the period's figures as approved vs today (positions left out: they always move)
            "period_figures_match": match,
            "open_at_approval": bool(open_at),
            "fingerprint_now": fingerprint(now)}


def _norm(v):
    if v in (None, ""):
        return None
    try:
        return Decimal(str(v)).normalize()
    except Exception:
        return str(v)


NUMERIC_UNITS = ("count", "money", "percent", "hours", "days", "int", "number")


def record_correction(a: ApprovedReport, *, user, figure: str, value_now: str, explanation: str):
    from . import audit
    from .models import AuditLog

    f = a.figures.get(figure)
    if f is None:
        raise reports.ReportError("Unknown figure.")
    if f.get("basis") == "position":
        raise reports.ReportError("This figure is the position at approval — the period does not apply, so a "
                                  "later position is not a correction of this report.")
    if f.get("unit") in NUMERIC_UNITS:
        try:
            Decimal(str(value_now).replace(",", "").strip())
        except (InvalidOperation, ValueError):
            raise reports.ReportError("Enter the corrected figure as a number.")
        value_now = str(value_now).replace(",", "").strip()
    c = ReportCorrection.objects.create(report=a, figure=figure, value_as_approved=str(f["value"]),
                                        value_now=str(value_now)[:120], explanation=explanation, recorded_by=user)
    row = audit.log_event(AuditLog.Action.UPDATE, target=a, actor=user,
                          changes={figure: {"before": f["value"], "after": str(value_now)}},
                          meta={"correction": str(c.pk), "explanation": explanation})
    if row is not None:
        from .refs import ref

        c.audit_ref = ref(row)
        c.save(update_fields=["audit_ref"])
    return c
