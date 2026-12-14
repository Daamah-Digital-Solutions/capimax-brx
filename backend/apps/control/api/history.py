"""Data quality & history (M14): quality dashboard, data & KPI dictionary, figures as of a
reference date, approved reports archive with later corrections."""
from __future__ import annotations

import datetime as dt
import mimetypes
import os
import uuid

from django.db.models import Count, Q
from django.http import FileResponse
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from .. import audit, history, jobs, quality, reports
from ..datasets import base as ds_base
from ..exports import ExportError, export_grant
from ..models import Access, ApprovedReport, AuditLog, DataDictionaryEntry, ReportTemplate, Snapshot
from ..messages_ar import translate
from ..permissions import FILE_CATEGORIES, file_modes, mask_text, sees_at_least
from .common import ControlView, bad, body
from .core import job_json

def _options(view, p):
    from .reporting import _options as opts   # report scope + section filters (E1), same rules as a run

    return opts(view, p)


class _Numbers(ControlView):
    required = ("numbers", Access.MASKED)


def _uuid_or_404(pk):
    try:
        return uuid.UUID(str(pk))
    except ValueError:
        raise NotFound()


def _flag(v):
    return str(v).lower() in ("1", "true", "yes")


# --------------------------------------------------------------------------- #
# Data quality
# --------------------------------------------------------------------------- #
def _quality_response(checks, include_test, run=None):
    prev = quality._previous(include_test, before=run.at if run else None)
    return {
        "groups": [{"key": k, "en": en, "ar": ar} for k, (en, ar) in quality.GROUPS.items()],
        "checks": checks,
        "summary": quality.summarize(checks),
        "computed_at": run.at if run else timezone.now(),
        "recorded": ({"id": str(run.pk), "at": run.at, "kind": run.kind} if run else None),
        "previous_run": ({"id": str(prev.pk), "at": prev.at, "kind": prev.kind, "summary": prev.summary}
                         if prev else None),
    }


class QualityView(_Numbers):
    def get(self, request):
        include_test = _flag(request.query_params.get("include_test"))
        return Response(_quality_response(quality.run(self.grant, include_test=include_test), include_test))


class QualityRecordView(_Numbers):
    """Re-run the checks and keep the result (M14-C2): after correcting records, staff record the
    run so the improvement is dated in the history — the daily run records it anyway."""

    def post(self, request):
        self.need("edit", Access.FULL)
        include_test = _flag(body(request).get("include_test"))
        run, checks = quality.record(kind="manual", user=request.user, include_test=include_test)
        # compare what was just recorded with the run before it
        return Response(_quality_response(_with_previous(checks, include_test, run), include_test, run), status=201)


def _with_previous(checks, include_test, run):
    prev = quality._previous(include_test, before=run.at)
    before = {r.code: r for r in prev.results.all()} if prev else {}
    for c in checks:
        r = before.get(c["code"])
        c["previous"] = {"at": prev.at, "failing": r.failing, "records": r.records} if r else None
    return checks


# --------------------------------------------------------------------------- #
# Dictionary (the list itself is the "dictionary" dataset: query, filter, export)
# --------------------------------------------------------------------------- #
def _teams():
    """Every staff role a dictionary entry can be owned by, named in both languages."""
    from ..models import StaffRole

    return [{"code": r.code, "en": r.name_en, "ar": r.name_ar}
            for r in StaffRole.objects.exclude(code="external_dd").only("code", "name_en", "name_ar")]


def _team_names(code):
    from ..datasets.control import ROLE_NAMES

    return ROLE_NAMES.get(code) or ((code, code) if code else (None, None))


def entry_json(e: DataDictionaryEntry, grant):
    team_en, team_ar = _team_names(e.owner_team)
    return {"id": e.pk, "kind": e.kind, "key": e.key, "name_en": e.name_en, "name_ar": e.name_ar,
            "definition_en": e.definition_en, "definition_ar": e.definition_ar, "source": e.source,
            "source_ar": e.source_ar, "method": e.method, "method_ar": e.method_ar, "refresh": e.refresh,
            "refresh_ar": e.refresh_ar, "module": e.module, "dataset": e.dataset, "data_category": e.data_category,
            "owner_team": e.owner_team, "owner_team_en": team_en, "owner_team_ar": team_ar,
            "approved": e.approved, "definition_edited": e.definition_edited,
            # P-05: the approver's e-mail as the reader's role sees personal data (like the dictionary list)
            "approved_by": _person(e.approved_by, grant) if e.approved_by_id else None, "approved_at": e.approved_at,
            # M15-C5: a definition you changed is approved by someone else
            "edited_by_me": bool(e.edited_by_id) and e.edited_by_id == grant.user_id,
            "updated_at": e.updated_at}


class DictionarySummaryView(ControlView):
    """Every staff role may read the dictionary (definitions carry no data)."""

    def get(self, request):
        history.ensure_dictionary_fresh()
        qs = DataDictionaryEntry.objects.all()
        return Response({"total": qs.count(), "kpis": qs.filter(kind="kpi").count(),
                         "fields": qs.filter(kind="field").count(), "datasets": qs.filter(kind="dataset").count(),
                         "approved": qs.filter(approved=True).count(),
                         "without_owner": qs.filter(owner_team="").count(),
                         "last_update": qs.order_by("-updated_at").values_list("updated_at", flat=True).first(),
                         "teams": _teams()})


def _need_dictionary_edit(view):
    # Definitions describe figures: editing them needs edit rights AND access to the numbers.
    view.need("edit", Access.FULL)
    view.need("numbers", Access.VIEW)


class DictionarySeedView(ControlView):
    def post(self, request):
        _need_dictionary_edit(self)
        return Response(history.seed_dictionary())


def _withdraw(e, fields):
    if e.approved:
        e.approved, e.approved_by, e.approved_at = False, None, None
        fields += ["approved", "approved_by", "approved_at"]


class DictionaryEntryView(ControlView):
    def get(self, request, pk):
        e = DataDictionaryEntry.objects.select_related("approved_by").filter(pk=pk).first()
        if e is None:
            raise NotFound()
        return Response(entry_json(e, self.grant))

    def patch(self, request, pk):
        _need_dictionary_edit(self)
        e = DataDictionaryEntry.objects.filter(pk=pk).first()
        if e is None:
            raise NotFound()
        p = body(request)
        before = {"owner_team": e.owner_team, "definition_en": e.definition_en, "definition_ar": e.definition_ar,
                  "approved": e.approved}
        fields = []
        if "owner_team" in p:
            team = str(p["owner_team"] or "").strip()
            if team not in {t["code"] for t in _teams()}:
                bad("Choose the team that owns this entry.", "owner_team")
            if team != e.owner_team:
                e.owner_team = team
                fields.append("owner_team")
        for f in ("definition_en", "definition_ar"):
            if f in p:
                v = str(p[f] or "").strip()
                if len(v) < 5:
                    bad("Write the definition (at least a few words).", f)
                if v != getattr(e, f):
                    setattr(e, f, v)
                    fields.append(f)
        if fields:
            if "definition_en" in fields or "definition_ar" in fields:
                e.definition_edited = True
                fields.append("definition_edited")
            # an approval covers the meaning AND the team that answers for it — given by someone else (M15-C5)
            e.edited_by = request.user
            fields.append("edited_by")
            _withdraw(e, fields)
            e.save(update_fields=fields + ["updated_at"])
            changes = {f: {"before": before[f], "after": getattr(e, f)}
                       for f in ("owner_team", "definition_en", "definition_ar") if before[f] != getattr(e, f)}
            if before["approved"] and not e.approved:
                changes["approved"] = {"before": True, "after": False}
            audit.log_event(AuditLog.Action.UPDATE, target_type="control.dictionary", target_id=e.key,
                            target_label=e.key, changes=changes)
        return Response(entry_json(e, self.grant))


class DictionaryApproveView(ControlView):
    def post(self, request, pk):
        self.need("approve", Access.FULL)
        e = DataDictionaryEntry.objects.filter(pk=pk).first()
        if e is None:
            raise NotFound()
        approve = body(request).get("approved", True) not in (False, "false", "0", 0)
        if approve and not e.owner_team:
            bad("Choose the team that owns this entry before approving it.", "owner_team")
        if approve and not e.approved and e.edited_by_id == request.user.pk:
            raise PermissionDenied("A definition you changed is approved by a different staff member.")
        if approve != e.approved:
            e.approved = approve
            e.approved_by = request.user if approve else None
            e.approved_at = timezone.now() if approve else None
            e.save(update_fields=["approved", "approved_by", "approved_at", "updated_at"])
            audit.log_event(AuditLog.Action.APPROVE if approve else AuditLog.Action.UPDATE,
                            target_type="control.dictionary", target_id=e.key, target_label=e.key,
                            changes={"approved": {"before": not approve, "after": approve}})
        return Response(entry_json(e, self.grant))


class DictionaryBulkApproveView(ControlView):
    """Approve every entry of the list as filtered on screen (or the rows picked), in one step —
    the dictionary holds about a thousand entries. Entries without an owning team are skipped."""

    def post(self, request):
        self.need("approve", Access.FULL)
        p = body(request)
        ds = ds_base.get("dictionary")
        params = {k: p[k] for k in ("filters", "q", "ids") if p.get(k) not in (None, "", [], {})}
        qs = ds_base.apply_filters(ds, ds.queryset(), params, self.grant)
        todo = qs.filter(approved=False).exclude(owner_team="")
        own = todo.filter(edited_by=request.user).count()   # M15-C5: what you changed, someone else approves
        keys = list(todo.exclude(edited_by=request.user).values_list("key", flat=True)[:5000])
        if not keys:
            if own:
                bad("Every entry left to approve in this list was changed by you — a different staff member approves it.")
            bad("Nothing to approve in this list — every entry shown is approved already or has no owning team.")
        now = timezone.now()
        n = DataDictionaryEntry.objects.filter(key__in=keys, approved=False).update(
            approved=True, approved_by=request.user, approved_at=now, updated_at=now)
        audit.log_event(AuditLog.Action.APPROVE, target_type="control.dictionary", target_id="bulk",
                        target_label=f"{n} dictionary entries",
                        meta={"count": n, "keys": keys[:200], "more": max(0, len(keys) - 200),
                              "filters": params.get("filters"), "q": params.get("q")})
        return Response({"approved": n, "skipped_own": own})


# --------------------------------------------------------------------------- #
# As of a reference date
# --------------------------------------------------------------------------- #
class AsOfView(_Numbers):
    def post(self, request):
        p = body(request)
        try:
            day = dt.date.fromisoformat(str(p.get("date") or ""))
        except ValueError:
            bad("Choose a reference date (YYYY-MM-DD).", "date")
        if day > timezone.localdate():
            bad("The reference date cannot be in the future.", "date")
        return Response(history.as_of(day, self.grant, include_test=_flag(p.get("include_test"))))


class SnapshotListView(_Numbers):
    def get(self, request):
        first = Snapshot.objects.order_by("as_of").first()
        return Response({"month_ends": history.month_ends(),
                         "first": first.as_of if first else None,
                         # the first day whose close is kept (a run just after midnight closes the day before)
                         "first_day": history.first_day(),
                         "latest": [{"id": str(s.pk), "as_of": s.as_of, "kind": s.kind, "totals": s.totals,
                                     "close_day": history.close_day(s), "reconstructed": s.reconstructed,
                                     "holds_close": history.holds_close(s)}
                                    for s in Snapshot.objects.order_by("-as_of")[:10]]})


class SnapshotTakeView(ControlView):
    required = ("numbers", Access.FULL)

    def post(self, request):
        self.need("edit", Access.FULL)
        job = jobs.enqueue("snapshot", user=request.user, title="Manual snapshot", params={"kind": "manual"})
        return Response(job_json(job), status=201)


# --------------------------------------------------------------------------- #
# Approved reports
# --------------------------------------------------------------------------- #
def _title(a: ApprovedReport) -> str:
    """A library report approved under its own name is shown in the reader's language."""
    rep = reports.BY_CODE.get(a.library_code or "")
    if rep and a.title in (rep.en, rep.ar):
        return rep.ar if ds_base.LANG.get() == "ar" else rep.en
    return a.title


def _person(user, grant):
    """A staff member's e-mail as the reader's role may see personal data (P-05): raw, masked or not at all."""
    if user is None:
        return None
    mode = grant.column_mode("personal") if grant is not None else "raw"
    return user.email if mode == "raw" else mask_text(user.email) if mode == "masked" else None


def approved_json(a: ApprovedReport, detail=False, grant=None):
    cfg = a.config or {}
    open_at = cfg.get("open_at_approval")
    if open_at is None:   # copies approved before this was kept with them
        open_at = history.period_open(cfg.get("period"), a.as_of)
    out = {"id": str(a.pk), "title": _title(a), "library_code": a.library_code,
           "dashboard": cfg.get("dashboard") or None, "scope": cfg.get("scope") or None,
           "period_label": a.period_label,
           "period": cfg.get("period"), "as_of": a.as_of, "approved_at": a.approved_at,
           "approved_by": _person(a.approved_by if a.approved_by_id else None, grant), "note": a.note,
           "open_at_approval": bool(open_at),
           "data_hash": a.data_hash, "has_file": bool(a.file), "corrections": a.n_corr if hasattr(a, "n_corr") else a.corrections.count()}
    if detail:
        out["file_sha256"] = cfg.get("file_sha256") or None
        out["file_intact"] = history.file_intact(a) if a.file else None
        out["figures"] = [{"key": k, **v} for k, v in a.figures.items()]
        out["correction_list"] = [{"id": str(c.pk), "figure": c.figure, "value_as_approved": c.value_as_approved,
                                   "value_now": c.value_now, "explanation": c.explanation, "audit_ref": c.audit_ref,
                                   "recorded_by": _person(c.recorded_by if c.recorded_by_id else None, grant),
                                   "recorded_at": c.recorded_at}
                                  for c in a.corrections.select_related("recorded_by")]
    return out


class ApprovedListView(_Numbers):
    PAGE = 100

    def get(self, request):
        """The archive, newest first, a page at a time — searched by title, report, period or note."""
        qs = ApprovedReport.objects.select_related("approved_by").annotate(n_corr=Count("corrections"))
        hidden = [r.code for r in reports.LIBRARY if r.kind != "kpis" and not reports.report_allowed(r, self.grant)]
        if hidden:
            qs = qs.exclude(library_code__in=hidden)
        q = (request.query_params.get("q") or "").strip()
        if q:
            cond = (Q(title__icontains=q) | Q(library_code__icontains=q) | Q(period_label__icontains=q)
                    | Q(note__icontains=q))
            if self.grant.column_mode("personal") == "raw":   # finding by approver needs their e-mail
                cond |= Q(approved_by__email__icontains=q)
            qs = qs.filter(cond)
        try:
            offset = max(0, int(request.query_params.get("offset") or 0))
        except ValueError:
            offset = 0
        total = qs.count()
        page = qs.order_by("-approved_at")[offset:offset + self.PAGE]
        return Response({"results": [approved_json(a, grant=self.grant) for a in page], "total": total,
                         "offset": offset, "limit": self.PAGE})

    def post(self, request):
        """Approve a report: the approver must see figures raw and be allowed to approve."""
        self.need("approve", Access.FULL, "Only staff who can approve may approve a report.")
        if self.grant.column_mode("numbers") != "raw":
            raise PermissionDenied("Approving needs full access to the figures.")
        try:
            export_grant(self.grant)
        except ExportError as e:
            raise PermissionDenied(str(e))
        p = body(request)
        report = template = None
        if p.get("template"):
            template = ReportTemplate.objects.filter(pk=_uuid_or_404(p["template"])).first()
            # only a template this approver can see (their own, a shared one, or any for the general manager)
            if template is None or not (template.is_shared or template.owner_id == request.user.pk
                                        or request.user.is_superuser or self.grant.role_code == "general_manager"):
                raise NotFound("Unknown template.")
            if reports.template_needs_personal(template.config) and self.grant.column_mode("personal") != "raw":
                raise PermissionDenied("Your role cannot run a report narrowed to one person.")
        elif p.get("report"):
            report = reports.BY_CODE.get(str(p["report"]).upper())
            if report is None:
                raise NotFound("Unknown report.")
        elif not p.get("dashboard"):
            bad("Choose a report, a saved template or a dashboard screen.", "report")
        lang = "ar" if str(p.get("lang", self.lang())).startswith("ar") else "en"
        compare = "previous"
        if p.get("dashboard"):
            from .. import dashboard_file

            try:
                compare = dashboard_file.clean_compare(p.get("compare"))
            except (ValueError, TypeError):
                bad("Invalid comparison (\"previous\", \"none\" or a period with YYYY-MM-DD dates).", "compare")
        try:
            a = history.approve(user=request.user, grant=self.grant, report=report, template=template,
                                period=p.get("period"), subject_id=p.get("subject_id"),
                                title=str(p.get("title") or ""), note=str(p.get("note") or ""), lang=lang,
                                options=_options(self, p) if not p.get("dashboard") else None,
                                dashboard=str(p.get("dashboard") or "") or None, scope=p.get("scope"),
                                compare=compare)
        except reports.ReportError as e:
            bad(str(e), "report")
        except (ValueError, TypeError, AttributeError):
            bad("Invalid period (use YYYY-MM-DD).", "period")
        # Who may download the frozen copy later: someone who sees at least what the approver saw.
        a.config = dict(a.config, modes=file_modes(export_grant(self.grant)))
        a.save(update_fields=["config"])
        audit.log_event(AuditLog.Action.APPROVE, target=a, actor=request.user,
                        meta={"report": a.library_code or (a.config or {}).get("dashboard", ""),
                              "period": a.period_label, "hash": a.data_hash})
        return Response(approved_json(a, detail=True, grant=self.grant), status=201)


class ApprovedDetailView(_Numbers):
    def get(self, request, pk):
        a = ApprovedReport.objects.select_related("approved_by").filter(pk=_uuid_or_404(pk)).first()
        if a is None:
            raise NotFound()
        if not history.copy_allowed(a, self.grant):
            raise PermissionDenied("Your role cannot open this report.")
        out = approved_json(a, detail=True, grant=self.grant)
        if request.query_params.get("compare") not in (None, "0", "false"):
            cmp = history.compare(a, self.grant)
            if not cmp.get("available") and cmp.get("reason"):
                cmp["reason_ar"] = translate(cmp["reason"])
            out["compare"] = cmp
        return Response(out)


class ApprovedCorrectionView(_Numbers):
    def post(self, request, pk):
        if not (self.grant.at_least("approve", Access.FULL) or self.grant.at_least("edit", Access.FULL)):
            raise PermissionDenied("Your role cannot record corrections.")
        a = ApprovedReport.objects.filter(pk=_uuid_or_404(pk)).first()
        if a is None:
            raise NotFound()
        if not history.copy_allowed(a, self.grant):
            raise PermissionDenied("Your role cannot open this report.")
        p = body(request)
        explanation = str(p.get("explanation") or "").strip()
        if len(explanation) < 10:
            bad("Explain the correction (at least 10 characters).", "explanation")
        if str(p.get("value_now") or "").strip() == "":
            bad("Enter the corrected value.", "value_now")
        try:
            c = history.record_correction(a, user=request.user, figure=str(p.get("figure") or ""),
                                          value_now=str(p["value_now"]).strip(), explanation=explanation)
        except reports.ReportError as e:
            bad(str(e), "figure")
        return Response({"id": str(c.pk), "audit_ref": c.audit_ref,
                         "report": approved_json(a, detail=True, grant=self.grant)}, status=201)


class ApprovedFileView(_Numbers):
    """The frozen PDF — only for staff who may download and see at least what the approver saw."""

    def get(self, request, pk):
        a = ApprovedReport.objects.filter(pk=_uuid_or_404(pk)).first()
        if a is not None and not history.copy_allowed(a, self.grant):
            raise PermissionDenied("Your role cannot open this report.")
        if a is None or not a.file:
            raise NotFound()
        try:
            mine = export_grant(self.grant)
        except ExportError as e:
            raise PermissionDenied(str(e))
        needed = (a.config or {}).get("modes") or {c: "raw" for c in FILE_CATEGORIES}
        if not sees_at_least(mine, needed):
            raise PermissionDenied("This approved copy contains data your role does not see.")
        path = a.file.path
        if not os.path.exists(path):
            raise NotFound("The file is no longer available.")
        audit.log_event(AuditLog.Action.EXPORT, target=a, actor=request.user,
                        meta={"download": True, "approved_report": str(a.pk)})
        name = os.path.basename(a.file.name)
        resp = FileResponse(open(path, "rb"), as_attachment=True, filename=name,
                            content_type=mimetypes.guess_type(name)[0] or "application/pdf")
        resp["Cache-Control"] = "no-store"
        return resp


class QualityExportView(_Numbers):
    """M14-D (B17): the data-quality summary as a file — every check, its source list, how many
    records fail it and how to fix it. Built with the person's download grant and audited."""

    def get(self, request):
        from ..datasets.base import Col

        # ?format= is DRF's own content-negotiation switch, so the file type is ?file_format=
        fmt = (request.query_params.get("file_format") or "xlsx").lower()
        if fmt not in ("xlsx", "csv", "pdf"):
            bad("Unknown file format.", "file_format")
        try:
            g = export_grant(self.grant)
        except ExportError as e:
            raise PermissionDenied(str(e))
        lang = "ar" if str(request.query_params.get("lang") or self.lang()).startswith("ar") else "en"
        ar = lang == "ar"
        include_test = _flag(request.query_params.get("include_test"))
        checks = quality.run(g, include_test=include_test)
        sev = {"high": ("High", "عالية"), "medium": ("Medium", "متوسطة"), "low": ("Low", "منخفضة")}
        cols = [(Col("group", "Group", "المجموعة"), "raw"), (Col("check", "Check", "الفحص"), "raw"),
                (Col("severity", "Severity", "الأهمية"), "raw"), (Col("list", "List", "القائمة"), "raw"),
                (Col("result", "Result", "النتيجة"), "raw"),
                (Col("records", "Records checked", "السجلات المفحوصة", type="int"), "raw"),
                (Col("failing", "Failing", "غير المطابقة", type="int"), "raw"),
                (Col("pct", "Failing %", "نسبة غير المطابقة %", type="percent"), "raw"),
                (Col("fix", "How to fix", "طريقة المعالجة"), "raw")]
        cols += [(Col("previous", "At the last recorded run", "في آخر تشغيل مسجّل", type="int"), "raw"),
                 (Col("previous_at", "Recorded on", "تاريخ التسجيل", type="datetime"), "raw"),
                 (Col("affects", "Reports & KPIs a fix changes", "التقارير والمؤشرات التي يغيّرها التصحيح"), "raw")]

        def _affects(c):
            return "; ".join(f"{a['code']} {a['ar'] if ar else a['en']}".strip() for a in c["affects"])

        def _result(c):
            if not c["available"]:   # M14-C3: nothing to check is not a pass
                return "غير قابل للقياس — لا سجلات للفحص" if ar else "Not measurable — no records to check"
            if not c["failing"]:
                return "كلها مطابقة" if ar else "All pass"
            return (f"{c['failing']} من {c['records']} غير مطابقة" if ar
                    else f"{c['failing']} of {c['records']} fail")

        rows = [{"group": c["group_ar"] if ar else c["group_en"], "check": c["ar"] if ar else c["en"],
                 "severity": sev[c["severity"]][1 if ar else 0], "list": c["dataset_ar"] if ar else c["dataset_en"],
                 "result": _result(c),
                 "records": c["records"], "failing": c["failing"] if c["available"] else None,
                 "pct": c["pct"], "fix": c["fix_ar"] if ar else c["fix_en"],
                 "previous": (c["previous"] or {}).get("failing"),
                 "previous_at": (c["previous"] or {}).get("at"), "affects": _affects(c)} for c in checks]
        title_en, title_ar = "Data quality summary", "ملخص جودة البيانات"
        parts = [(title_en, title_ar, cols, rows, {}, {})]
        # the checks read the records as they stand now — a current position, live or with test data
        meta = reports._meta(title_en, title_ar, None, None, lang, as_of=True, include_test=include_test)
        who = f"{request.user.email} ({g.role_name_ar if ar else g.role_name_en})"
        data = (reports._xlsx(parts, meta, lang, who) if fmt == "xlsx" else
                reports._csv(parts, meta, lang, who) if fmt == "csv" else
                reports._pdf(parts, meta, lang, who, title_ar if ar else title_en))
        if isinstance(data, str):
            data = data.encode("utf-8-sig")
        name = f"capimax-brx-data-quality-{timezone.localtime().strftime('%Y%m%d-%H%M')}.{fmt}"
        audit.log_event(AuditLog.Action.EXPORT, target_type="control.quality", target_label="Data quality summary",
                        actor=request.user, meta={"format": fmt, "include_test": include_test, "rows": len(rows)})
        from django.http import HttpResponse

        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        resp = HttpResponse(data, content_type=ctype)
        resp["Content-Disposition"] = f'attachment; filename="{name}"'
        resp["Cache-Control"] = "no-store"
        return resp
