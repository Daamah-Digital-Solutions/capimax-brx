"""Data quality & history (M14): quality dashboard, data & KPI dictionary, figures as of a
reference date, approved reports archive with later corrections."""
from __future__ import annotations

import datetime as dt
import mimetypes
import os
import uuid

from django.db.models import Count
from django.http import FileResponse
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from .. import audit, history, jobs, quality, reports
from ..datasets import base as ds_base
from ..exports import ExportError, export_grant
from ..models import Access, ApprovedReport, AuditLog, DataDictionaryEntry, ReportTemplate, Snapshot
from ..permissions import FILE_CATEGORIES, file_modes, sees_at_least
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
class QualityView(_Numbers):
    def get(self, request):
        checks = quality.run(self.grant, include_test=_flag(request.query_params.get("include_test")))
        failing = [c for c in checks if c["available"] and c["failing"]]
        return Response({
            "groups": [{"key": k, "en": en, "ar": ar} for k, (en, ar) in quality.GROUPS.items()],
            "checks": checks,
            "summary": {"checks": len(checks), "passing": sum(1 for c in checks if c["available"] and not c["failing"]),
                        "failing": len(failing), "unavailable": sum(1 for c in checks if not c["available"]),
                        "records_to_fix": sum(c["failing"] for c in failing)},
            "computed_at": timezone.now(),
        })


# --------------------------------------------------------------------------- #
# Dictionary (the list itself is the "dictionary" dataset: query, filter, export)
# --------------------------------------------------------------------------- #
def entry_json(e: DataDictionaryEntry):
    return {"id": e.pk, "kind": e.kind, "key": e.key, "name_en": e.name_en, "name_ar": e.name_ar,
            "definition_en": e.definition_en, "definition_ar": e.definition_ar, "source": e.source,
            "source_ar": e.source_ar, "method": e.method, "method_ar": e.method_ar, "refresh": e.refresh,
            "refresh_ar": e.refresh_ar, "module": e.module, "dataset": e.dataset, "data_category": e.data_category,
            "owner_team": e.owner_team, "approved": e.approved, "definition_edited": e.definition_edited,
            "approved_by": e.approved_by.email if e.approved_by_id else None, "approved_at": e.approved_at,
            "updated_at": e.updated_at}


class DictionarySummaryView(ControlView):
    """Every staff role may read the dictionary (definitions carry no data)."""

    def get(self, request):
        if not DataDictionaryEntry.objects.exists():
            history.seed_dictionary()
        qs = DataDictionaryEntry.objects.all()
        return Response({"total": qs.count(), "kpis": qs.filter(kind="kpi").count(),
                         "fields": qs.filter(kind="field").count(), "datasets": qs.filter(kind="dataset").count(),
                         "approved": qs.filter(approved=True).count(),
                         "without_owner": qs.filter(owner_team="").count(),
                         "last_update": qs.order_by("-updated_at").values_list("updated_at", flat=True).first()})


def _need_dictionary_edit(view):
    # Definitions describe figures: editing them needs edit rights AND access to the numbers.
    view.need("edit", Access.FULL)
    view.need("numbers", Access.VIEW)


class DictionarySeedView(ControlView):
    def post(self, request):
        _need_dictionary_edit(self)
        return Response(history.seed_dictionary())


class DictionaryEntryView(ControlView):
    def get(self, request, pk):
        e = DataDictionaryEntry.objects.select_related("approved_by").filter(pk=pk).first()
        if e is None:
            raise NotFound()
        return Response(entry_json(e))

    def patch(self, request, pk):
        _need_dictionary_edit(self)
        e = DataDictionaryEntry.objects.filter(pk=pk).first()
        if e is None:
            raise NotFound()
        p = body(request)
        fields = []
        if "owner_team" in p:
            e.owner_team = str(p["owner_team"] or "").strip()[:80]
            fields.append("owner_team")
        for f in ("definition_en", "definition_ar"):
            if f in p:
                v = str(p[f] or "").strip()
                if len(v) < 5:
                    bad("Write the definition (at least a few words).", f)
                setattr(e, f, v)
                fields.append(f)
        if "definition_en" in fields or "definition_ar" in fields:
            e.definition_edited = True
            if e.approved:   # a changed definition needs a fresh approval
                e.approved, e.approved_by, e.approved_at = False, None, None
                fields += ["approved", "approved_by", "approved_at"]
            fields.append("definition_edited")
        if fields:
            e.save(update_fields=fields + ["updated_at"])
        return Response(entry_json(e))


class DictionaryApproveView(ControlView):
    def post(self, request, pk):
        self.need("approve", Access.FULL)
        e = DataDictionaryEntry.objects.filter(pk=pk).first()
        if e is None:
            raise NotFound()
        approve = body(request).get("approved", True) not in (False, "false", "0", 0)
        e.approved = approve
        e.approved_by = request.user if approve else None
        e.approved_at = timezone.now() if approve else None
        e.save(update_fields=["approved", "approved_by", "approved_at", "updated_at"])
        return Response(entry_json(e))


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
                         "latest": [{"id": str(s.pk), "as_of": s.as_of, "kind": s.kind, "totals": s.totals}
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


def approved_json(a: ApprovedReport, detail=False):
    out = {"id": str(a.pk), "title": _title(a), "library_code": a.library_code,
           "dashboard": (a.config or {}).get("dashboard") or None, "scope": (a.config or {}).get("scope") or None,
           "period_label": a.period_label,
           "period": (a.config or {}).get("period"), "as_of": a.as_of, "approved_at": a.approved_at,
           "approved_by": a.approved_by.email if a.approved_by_id else None, "note": a.note,
           "data_hash": a.data_hash, "has_file": bool(a.file), "corrections": a.n_corr if hasattr(a, "n_corr") else a.corrections.count()}
    if detail:
        out["figures"] = [{"key": k, **v} for k, v in a.figures.items()]
        out["correction_list"] = [{"id": str(c.pk), "figure": c.figure, "value_as_approved": c.value_as_approved,
                                   "value_now": c.value_now, "explanation": c.explanation, "audit_ref": c.audit_ref,
                                   "recorded_by": c.recorded_by.email if c.recorded_by_id else None,
                                   "recorded_at": c.recorded_at}
                                  for c in a.corrections.select_related("recorded_by")]
    return out


class ApprovedListView(_Numbers):
    def get(self, request):
        qs = ApprovedReport.objects.select_related("approved_by").annotate(n_corr=Count("corrections"))[:200]
        return Response([approved_json(a) for a in qs])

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
        try:
            a = history.approve(user=request.user, grant=self.grant, report=report, template=template,
                                period=p.get("period"), subject_id=p.get("subject_id"),
                                title=str(p.get("title") or ""), note=str(p.get("note") or ""), lang=lang,
                                options=_options(self, p) if not p.get("dashboard") else None,
                                dashboard=str(p.get("dashboard") or "") or None, scope=p.get("scope"))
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
        return Response(approved_json(a, detail=True), status=201)


class ApprovedDetailView(_Numbers):
    def get(self, request, pk):
        a = ApprovedReport.objects.select_related("approved_by").filter(pk=_uuid_or_404(pk)).first()
        if a is None:
            raise NotFound()
        out = approved_json(a, detail=True)
        if request.query_params.get("compare") not in (None, "0", "false"):
            out["compare"] = history.compare(a, self.grant)
        return Response(out)


class ApprovedCorrectionView(_Numbers):
    def post(self, request, pk):
        if not (self.grant.at_least("approve", Access.FULL) or self.grant.at_least("edit", Access.FULL)):
            raise PermissionDenied("Your role cannot record corrections.")
        a = ApprovedReport.objects.filter(pk=_uuid_or_404(pk)).first()
        if a is None:
            raise NotFound()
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
        return Response({"id": str(c.pk), "audit_ref": c.audit_ref, "report": approved_json(a, detail=True)},
                        status=201)


class ApprovedFileView(_Numbers):
    """The frozen PDF — only for staff who may download and see at least what the approver saw."""

    def get(self, request, pk):
        a = ApprovedReport.objects.filter(pk=_uuid_or_404(pk)).first()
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
                (Col("records", "Records", "السجلات", type="int"), "raw"),
                (Col("failing", "Failing", "غير المطابقة", type="int"), "raw"),
                (Col("pct", "Failing %", "نسبة غير المطابقة %", type="percent"), "raw"),
                (Col("fix", "How to fix", "طريقة المعالجة"), "raw")]
        rows = [{"group": c["group_ar"] if ar else c["group_en"], "check": c["ar"] if ar else c["en"],
                 "severity": sev[c["severity"]][1 if ar else 0], "list": c["dataset_ar"] if ar else c["dataset_en"],
                 "records": c["records"], "failing": c["failing"] if c["available"] else None,
                 "pct": c["pct"], "fix": c["fix_ar"] if ar else c["fix_en"]} for c in checks]
        title_en, title_ar = "Data quality summary", "ملخص جودة البيانات"
        parts = [(title_en, title_ar, cols, rows, {}, {})]
        meta = reports._meta(title_en, title_ar, None, None, lang)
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
