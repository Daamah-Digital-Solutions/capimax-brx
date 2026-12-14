"""Reports (M14): the 50-report library, statements by subject, saved templates (report builder)
and scheduled reports. Every figure is computed for the caller's own role (P-05); files are built
in the background for the requester and appear in the downloads centre (DF-19)."""
from __future__ import annotations

import uuid

from django.contrib.auth import get_user_model
from django.db.models import Q
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from .. import audit, jobs, kpis, reports
from ..datasets import all_datasets
from ..datasets import base as ds_base
from ..exports import FORMATS, ExportError, export_grant
from ..models import Access, AuditLog, ControlJob, ReportSchedule, ReportTemplate
from ..permissions import grant_for
from .common import ControlView, bad, body
from .core import job_json

PARTY_SUBJECTS = ("investor", "lp", "broker")
MEASURE_FNS = ("count", "distinct", "sum", "avg", "min", "max")
PERIOD_UNITS = ("day", "week", "month", "quarter", "year")


class _Reports(ControlView):
    # Numbers & reports: at least masked (aggregated) access to figures.
    required = ("numbers", Access.MASKED)

    def is_gm(self):
        return self.request.user.is_superuser or self.grant.role_code == "general_manager"

    def can_export(self):
        try:
            export_grant(self.grant)
        except ExportError as e:
            raise PermissionDenied(str(e))


def _period(value):
    if not value:
        return None
    try:
        return kpis.resolve_period(value)
    except (ValueError, TypeError, AttributeError):
        bad("Invalid period (use YYYY-MM-DD).", "period")


def _int(value, default, lo, hi):
    try:
        return max(lo, min(hi, int(value)))
    except (TypeError, ValueError):
        return default


def _report_or_404(code):
    r = reports.BY_CODE.get(str(code).upper())
    if r is None:
        raise NotFound("Unknown report.")
    return r


def _lang(view, p):
    return "ar" if str(p.get("lang", view.lang())).startswith("ar") else "en"


def _audit_subject(view, report, out):
    """A statement about a person opened with their personal data visible is a sensitive view."""
    if report.subject in PARTY_SUBJECTS and out.get("subject") and view.grant.column_mode("personal") == "raw":
        audit.log_event(AuditLog.Action.VIEW_SENSITIVE, target_type=f"control.{report.subject}",
                        target_id=out["subject"]["id"], target_label=out["subject"]["label"],
                        actor=view.request.user, meta={"report": report.code})


def _options(view, p) -> dict:
    """Report scope + per-section filters from a request (E1). Picking one person needs the
    personal-data permission (the same rule as searching by a person)."""
    opts = {"scope": p.get("scope") if isinstance(p.get("scope"), dict) else {},
            "section_filters": p.get("section_filters") if isinstance(p.get("section_filters"), dict) else {}}
    for k in ("section_pages", "section_sort"):   # E16 — validated per section by reports.clean_options
        if isinstance(p.get(k), dict):
            opts[k] = p[k]
    if isinstance(p.get("only"), list):   # M02-D: only some sections (e.g. wallet movements only)
        opts["only"] = p["only"]
    if opts["scope"].get("party") and view.grant.column_mode("personal") != "raw":
        raise PermissionDenied("Your role cannot filter a report by a person.")
    return opts


def _run_library(view, report, period, subject_id, page, page_size, options=None):
    if report.kind == "pack":
        bad("The funding pack is prepared in Funding & acquisition packs.", "report")
    try:
        out = reports.run(report, view.grant, period, subject_id, page, page_size, options=options)
    except reports.ReportError as e:
        bad(str(e), "subject_id")
    _audit_subject(view, report, out)
    return out


# --------------------------------------------------------------------------- #
# Library
# --------------------------------------------------------------------------- #
class ReportLibraryView(_Reports):
    def get(self, request):
        return Response({
            "categories": [{"key": k, "en": en, "ar": ar} for k, (en, ar) in reports.CATEGORIES.items()],
            "subjects": [{"key": k, "dataset": d, "en": en, "ar": ar} for k, (d, en, ar) in reports.SUBJECTS.items()],
            "reports": [reports.describe_report(r, self.grant) for r in reports.LIBRARY
                        if reports.report_allowed(r, self.grant)],
            "frequencies": [{"key": v, "label": str(lbl)} for v, lbl in ReportSchedule.Frequency.choices],
            "formats": list(FORMATS),
        })


class ReportRunView(_Reports):
    def post(self, request, code):
        report = _report_or_404(code)
        p = body(request)
        return Response(_run_library(self, report, _period(p.get("period")), p.get("subject_id"),
                                     _int(p.get("page"), 1, 1, 100000), _int(p.get("page_size"), 50, 1, 500),
                                     options=_options(self, p)))


class ReportExportView(_Reports):
    def post(self, request, code):
        report = _report_or_404(code)
        p = body(request)
        self.can_export()
        fmt = (p.get("format") or "xlsx").lower()
        if fmt not in FORMATS:
            bad("Unknown file format.", "format")
        if report.kind == "pack":
            bad("The funding pack is prepared in Funding & acquisition packs.", "report")
        period = _period(p.get("period"))
        subject_id = p.get("subject_id")
        if report.subject:
            try:
                subject = reports.subject_object(report, subject_id)
            except reports.ReportError as e:
                bad(str(e), "subject_id")
            subject_id = str(subject.pk)
        lang = _lang(self, p)
        title = (report.ar if lang == "ar" else report.en)[:200]
        job = jobs.enqueue("export", user=request.user, title=title,
                           params={"report": report.code, "format": fmt, "lang": lang, "title": title,
                                   "period": period, "subject_id": subject_id,
                                   "options": reports.clean_options(report.sections, _options(self, p))})
        return Response(job_json(job), status=201)


class ReportSubjectSearchView(_Reports):
    """Pick the investor / property / liquidity provider / broker a statement is about."""

    def get(self, request, subject):
        if subject not in reports.SUBJECTS:
            raise NotFound("Unknown subject.")
        ds = ds_base.get(reports.SUBJECTS[subject][0])
        q = (request.query_params.get("q") or "").strip()
        params = {"page_size": 10, "include_test": True}
        if q:
            params["q"] = q
        res = ds_base.query(ds, params, self.grant)
        keys = [k for k in ("name", "company", "title", "email", "ref", "reference") if k in res["columns"]]
        hits = []
        for row in res["rows"]:
            label = next((str(row[k]) for k in keys if row.get(k)), row["_id"])
            hits.append({"id": row["_id"], "label": label, "ref": row.get("ref") or "",
                         "fields": {k: v for k, v in row.items() if not k.startswith("_")}})
        return Response({"subject": subject, "dataset": ds.key, "total": res["total"], "results": hits})


# --------------------------------------------------------------------------- #
# Templates (report builder)
# --------------------------------------------------------------------------- #
def validate_config(config) -> dict:
    """A custom template is one dataset: columns, filters, sort, grouping and measures that exist."""
    if not isinstance(config, dict):
        bad("The template settings are not valid.", "config")
    registry = all_datasets()
    ds = registry.get(config.get("dataset") or "")
    if ds is None:
        bad("Choose a data source.", "config.dataset")
    keys = {c.key for c in ds.columns}
    cols = config.get("columns") or []
    if not isinstance(cols, list) or any(c not in keys for c in cols):
        bad("Unknown column in the template.", "config.columns")
    filters = config.get("filters") or {}
    fkeys = {f.key for f in ds.filters}
    if not isinstance(filters, dict) or any(k not in fkeys for k in filters):
        bad("Unknown filter in the template.", "config.filters")
    sort = str(config.get("sort") or "")
    if sort and sort.lstrip("-") not in keys:
        bad("Unknown sort column.", "config.sort")
    group_by = config.get("group_by") or []
    if not isinstance(group_by, list) or len(group_by) > 2:
        bad("Group by at most two columns.", "config.group_by")
    for g in group_by:
        g = str(g)
        if g.startswith("period:"):
            unit, _, col = g[7:].partition("@")
            if unit not in PERIOD_UNITS or (col and (ds.col(col) is None or ds.col(col).type not in ("date", "datetime"))) \
                    or (not col and not ds.date_field):
                bad("Unknown period grouping.", "config.group_by")
        elif g not in keys:
            bad("Unknown grouping column.", "config.group_by")
    measures = config.get("measures") or []
    if not isinstance(measures, list) or len(measures) > 6:
        bad("At most six measures.", "config.measures")
    for m in measures:
        if not isinstance(m, dict) or m.get("fn", "count") not in MEASURE_FNS:
            bad("Unknown measure.", "config.measures")
        if m.get("fn", "count") != "count":
            c = ds.col(m.get("column") or "")
            if c is None or not c.sortable:
                bad("A measure needs a column that can be added up.", "config.measures")
            if m["fn"] in ("sum", "avg") and c.type not in ds_base.NUMERIC_TYPES:
                bad("Sum and average need a number column.", "config.measures")
    allowed = ("dataset", "columns", "filters", "sort", "q", "group_by", "measures", "period", "include_test")
    return {k: v for k, v in config.items() if k in allowed}


def template_json(t: ReportTemplate, user, lang="en", grant=None):
    lib = reports.BY_CODE.get(t.library_code) if t.library_code else None
    ds = ds_base.get(t.config["dataset"]) if t.config.get("dataset") in all_datasets() else None
    config, q_masked = t.config, False
    if grant is not None and t.owner_id != user.pk and grant.column_mode("personal") != "raw":
        # someone else's search or chosen person is personal data for a role that does not see people:
        # left out (applied on the server), with a flag — never a fake value that could be searched or saved
        config = dict(config)
        if config.get("q"):
            config.pop("q")
            q_masked = True
        if isinstance(config.get("scope"), dict) and config["scope"].get("party"):
            config["scope"] = dict(config["scope"], party="•••")
    return {"id": str(t.pk), "name": t.name, "description": t.description, "config": config, "q_masked": q_masked,
            "library_code": t.library_code, "library": reports.describe_report(lib, grant) if lib else None,
            "dataset": ds.key if ds else None, "dataset_en": ds.en if ds else None, "dataset_ar": ds.ar if ds else None,
            "is_shared": t.is_shared, "owner": t.owner.email if t.owner else None,
            "mine": t.owner_id == user.pk, "created_at": t.created_at, "updated_at": t.updated_at,
            "schedules": t.schedules.count()}


class _Templates(_Reports):
    def visible(self):
        qs = ReportTemplate.objects.select_related("owner")
        if self.is_gm():
            return qs
        return qs.filter(Q(owner=self.request.user) | Q(is_shared=True))

    def get_template(self, pk, edit=False):
        try:
            pk = uuid.UUID(str(pk))
        except ValueError:
            raise NotFound("Unknown template.")
        t = self.visible().filter(pk=pk).first()
        if t is None:
            raise NotFound("Unknown template.")
        if edit and t.owner_id != self.request.user.pk and not self.is_gm():
            raise PermissionDenied("Only the person who saved this template (or the general manager) can change it.")
        return t

    def clean(self, p, partial=False, current=None):
        out = {}
        if "name" in p or not partial:
            name = str(p.get("name") or "").strip()
            if not name:
                bad("Give the template a name.", "name")
            out["name"] = name[:160]
        if "description" in p:
            out["description"] = str(p.get("description") or "")[:255]
        if "is_shared" in p:
            out["is_shared"] = bool(p.get("is_shared"))
        code = str(p.get("library_code") or "").upper() if "library_code" in p else (current.library_code if current else "")
        if "config" in p or "library_code" in p or not partial:
            config = p.get("config") if "config" in p else (current.config if current else {})
            if code:
                report = reports.BY_CODE.get(code)
                if report is None or report.kind == "pack":
                    bad("Unknown library report.", "library_code")
                config = config if isinstance(config, dict) else {}
                opts = reports.clean_options(report.sections, _options(self, config))   # E1: kept with the template
                config = {k: v for k, v in config.items() if k in ("subject_id", "period")}
                config.update({k: v for k, v in opts.items() if v})
                if report.subject:
                    try:
                        config["subject_id"] = str(reports.subject_object(report, config.get("subject_id")).pk)
                    except reports.ReportError as e:
                        bad(str(e), "config.subject_id")
                else:
                    config.pop("subject_id", None)
            else:
                config = validate_config(config)
            if config.get("period"):
                config["period"] = _period(config["period"])
            out["library_code"], out["config"] = code, config
        return out

    def check_party(self, t):
        if reports.template_needs_personal(t.config) and self.grant.column_mode("personal") != "raw":
            raise PermissionDenied("Your role cannot run a report narrowed to one person.")

    def run_template(self, t, p):
        self.check_party(t)
        period = _period(p.get("period")) or (_period(t.config.get("period")) if t.config.get("period") else None)
        page, size = _int(p.get("page"), 1, 1, 100000), _int(p.get("page_size"), 50, 1, 500)
        if t.library_code:
            out = _run_library(self, reports.BY_CODE[t.library_code], period, t.config.get("subject_id"), page, size,
                               options=t.config)
        else:
            section = reports.template_section(t.config)
            out = {"report": {"code": "", "en": t.name, "ar": t.name, "kind": "table"},
                   "period": period, "subject": None,
                   "sections": [reports.run_section(section, self.grant, period, None, page, size)]}
        out["template"] = {"id": str(t.pk), "name": t.name}
        return out


class TemplateListView(_Templates):
    def get(self, request):
        return Response([template_json(t, request.user, self.lang(), self.grant) for t in self.visible()])

    def post(self, request):
        data = self.clean(body(request))
        t = ReportTemplate.objects.create(owner=request.user, is_shared=data.pop("is_shared", True), **data)
        return Response(template_json(t, request.user, grant=self.grant), status=201)


class TemplateDetailView(_Templates):
    def get(self, request, pk):
        return Response(template_json(self.get_template(pk), request.user, grant=self.grant))

    def patch(self, request, pk):
        t = self.get_template(pk, edit=True)
        for k, v in self.clean(body(request), partial=True, current=t).items():
            setattr(t, k, v)
        t.save()
        return Response(template_json(t, request.user, grant=self.grant))

    def delete(self, request, pk):
        t = self.get_template(pk, edit=True)
        t.delete()
        return Response(status=204)


class TemplateRunView(_Templates):
    def post(self, request, pk):
        return Response(self.run_template(self.get_template(pk), body(request)))


class TemplateExportView(_Templates):
    def post(self, request, pk):
        t = self.get_template(pk)
        p = body(request)
        self.can_export()
        self.check_party(t)
        fmt = (p.get("format") or "xlsx").lower()
        if fmt not in FORMATS:
            bad("Unknown file format.", "format")
        period = _period(p.get("period")) or (_period(t.config.get("period")) if t.config.get("period") else None)
        params = {"template": str(t.pk), "format": fmt, "lang": _lang(self, p), "title": t.name[:200],
                  "period": period}
        if t.library_code:
            params.update(report=t.library_code, subject_id=t.config.get("subject_id"),
                          options=reports.clean_options(reports.BY_CODE[t.library_code].sections, t.config))
        else:
            params["template_config"] = t.config
        job = jobs.enqueue("export", user=request.user, title=t.name[:200], params=params)
        return Response(job_json(job), status=201)


# --------------------------------------------------------------------------- #
# Scheduled reports
# --------------------------------------------------------------------------- #
def schedule_json(s: ReportSchedule):
    return {"id": str(s.pk), "template": str(s.template_id), "template_name": s.template.name,
            "frequency": s.frequency, "frequency_label": s.get_frequency_display(), "file_format": s.file_format,
            "language": s.language, "recipients": s.recipients, "notify_users": [{"id": str(u.pk), "email": u.email,
                                                          "name": u.email}
                                                         for u in s.notify_users.all()],
            "is_active": s.is_active, "next_run_at": s.next_run_at, "last_run_at": s.last_run_at,
            "last_job": job_json(s.last_job) if s.last_job_id else None,
            "next_period": reports.schedule_period(s.frequency, s.next_run_at),
            # a report of current positions reads the position when it runs — the period does not apply
            "as_of": reports.template_now_only(s.template),
            "created_by": s.created_by.email if s.created_by else None, "created_at": s.created_at}


class _Schedules(_Templates):
    def schedules(self):
        qs = ReportSchedule.objects.select_related("template", "created_by", "last_job__requested_by") \
            .prefetch_related("notify_users")
        return qs if self.is_gm() else qs.filter(created_by=self.request.user)

    def get_schedule(self, pk):
        s = self.schedules().filter(pk=pk).first()
        if s is None:
            raise NotFound("Unknown schedule.")
        return s

    def clean_schedule(self, p, partial=False, current=None, current_schedule=None):
        out, users = {}, None
        if "template" in p or not partial:
            out["template"] = self.get_template(p.get("template"))
        tpl = out.get("template") or current
        if tpl is not None:
            self.check_party(tpl)
        narrowed = tpl is not None and reports.template_needs_personal(tpl.config)
        if "frequency" in p or not partial:
            if p.get("frequency") not in ReportSchedule.Frequency.values:
                bad("Choose how often the report is sent.", "frequency")
            out["frequency"] = p["frequency"]
        if "file_format" in p or not partial:
            fmt = (p.get("file_format") or "xlsx").lower()
            if fmt not in FORMATS:
                bad("Unknown file format.", "file_format")
            out["file_format"] = fmt
        if "language" in p or not partial:
            language = str(p.get("language") or self.lang()).lower()[:2]
            if language not in ("en", "ar"):
                bad("Choose the file language (English or Arabic).", "language")
            out["language"] = language
        if "is_active" in p:
            out["is_active"] = bool(p.get("is_active"))
        User = get_user_model()

        def _receiver(u, field):
            g = grant_for(u)
            if g is None or g.level("export") == Access.NONE:
                bad(f"{u.email} cannot receive Control Center files.", field)
            if narrowed and g.column_mode("personal") != "raw":
                bad("This report is narrowed to one person — only roles that see personal data can receive it.", field)
            return u

        if "recipients" in p:
            emails = p.get("recipients") or []
            if not isinstance(emails, list):
                bad("Recipients must be a list of e-mails.", "recipients")
            clean = []
            for e in emails:
                e = str(e).strip().lower()
                if not e:
                    continue
                u = User.objects.filter(email__iexact=e).first()
                if u is None:
                    bad(f"{e} is not a Control Center staff member — reports are sent to staff only.", "recipients")
                _receiver(u, "recipients")
                clean.append(u.email.lower())
            out["recipients"] = sorted(set(clean))
        if narrowed and current_schedule is not None:
            # people already on the schedule (kept when only the template changes) are checked too
            if "recipients" not in p:
                for u in User.objects.filter(email__in=current_schedule.recipients or []):
                    _receiver(u, "recipients")
            if "notify_users" not in p:
                for u in current_schedule.notify_users.all():
                    _receiver(u, "notify_users")
        if "notify_users" in p:
            ids = p.get("notify_users") or []
            if not isinstance(ids, list):
                bad("Choose staff members.", "notify_users")
            try:
                wanted = {uuid.UUID(str(i)) for i in ids}
            except ValueError:
                bad("Unknown staff member.", "notify_users")
            found = list(User.objects.filter(pk__in=wanted))
            if len(found) != len(wanted):
                bad("Unknown staff member.", "notify_users")
            users = [_receiver(u, "notify_users") for u in found]
        return out, users


class ScheduleListView(_Schedules):
    def get(self, request):
        return Response([schedule_json(s) for s in self.schedules()])

    def post(self, request):
        self.can_export()
        data, users = self.clean_schedule(body(request))
        s = ReportSchedule.objects.create(created_by=request.user, next_run_at=reports.next_run(data["frequency"]),
                                          **data)
        if users is not None:
            s.notify_users.set(users)
        return Response(schedule_json(self.get_schedule(s.pk)), status=201)


class ScheduleDetailView(_Schedules):
    def get(self, request, pk):
        return Response(schedule_json(self.get_schedule(pk)))

    def patch(self, request, pk):
        s = self.get_schedule(pk)
        data, users = self.clean_schedule(body(request), partial=True, current=s.template, current_schedule=s)
        if data.get("is_active") and s.created_by and grant_for(s.created_by) is None:
            bad("The person who set up this schedule no longer has access — create a new one.", "is_active")
        changed_freq = "frequency" in data and data["frequency"] != s.frequency
        for k, v in data.items():
            setattr(s, k, v)
        if changed_freq or data.get("is_active"):
            s.next_run_at = reports.next_run(s.frequency)
        s.save()
        if users is not None:
            s.notify_users.set(users)
        return Response(schedule_json(self.get_schedule(pk)))

    def delete(self, request, pk):
        self.get_schedule(pk).delete()
        return Response(status=204)


class ScheduleRunNowView(_Schedules):
    """Send it now (for the last complete period) without moving the regular timetable."""

    def post(self, request, pk):
        s = self.get_schedule(pk)
        self.can_export()
        self.check_party(s.template)
        created = reports.enqueue_schedule(s, start_now=True)
        if not created:
            bad("Nobody on this schedule can receive files.", "recipients")
        s.save(update_fields=["last_job"])
        return Response({"jobs": [job_json(j) for j in ControlJob.objects.filter(pk__in=[j.pk for j in created])
                                  .select_related("requested_by")]}, status=201)
