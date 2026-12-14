"""Funding & acquisition packs (M16): prepare (background build), view, approve, download."""
from __future__ import annotations

import datetime as dt
import mimetypes
import os
import uuid

from django.http import FileResponse
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from .. import audit, jobs
from ..exports import ExportError, export_grant
from ..funding import KPI_SECTIONS
from ..models import Access, AuditLog, ControlJob, FundingPack
from ..permissions import FILE_CATEGORIES, mask_value, sees_at_least
from .common import ControlView, bad, body
from .core import job_json


def _pack_or_404(pk):
    try:
        pk = uuid.UUID(str(pk))
    except ValueError:
        raise NotFound()
    p = FundingPack.objects.select_related("prepared_by", "approved_by").filter(pk=pk).first()
    if p is None:
        raise NotFound()
    return p


def _prepared_at(pack):
    at = (pack.figures or {}).get("built_at")
    return at or pack.prepared_at


def _last_job(pack):
    return ControlJob.objects.filter(kind="funding_pack", params__pack=str(pack.pk)).order_by("-created_at").first()


def _staff(user, grant):
    """Who prepared or approved a pack, at the reader's level for people (as an approval request's maker and
    checker): an external reviewer reads the external version without the staff's e-mails, as its PDF does."""
    if user is None:
        return None
    mode = grant.column_mode("personal")
    return user.email if mode == "raw" else (mask_value(user.email, "personal") if mode == "masked" else None)


def pack_json(p: FundingPack, grant, detail=False):
    raw = grant.column_mode("numbers") == "raw" and grant.column_mode("personal") == "raw"
    job = _last_job(p)
    out = {"id": str(p.pk), "title": p.title, "period": {"from": p.period_start.isoformat(), "to": p.period_end.isoformat()},
           "status": p.status, "prepared_by": _staff(p.prepared_by, grant),
           # M16-C6: the preparation date is when its figures were last built (with who built them), not
           # when the pack record was first created
           "prepared_at": _prepared_at(p), "created_at": p.prepared_at, "built_at": (p.figures or {}).get("built_at"), "approved_by": _staff(p.approved_by, grant),
           "approved_at": p.approved_at, "data_completion_notes": p.data_completion_notes,
           "files": {"internal": bool(p.internal_file), "external": bool(p.external_file), "tables": bool(p.tables_file),
                     "external_tables": bool(p.external_tables_file)},
           "job": ({**job_json(job), "requested_by": _staff(job.requested_by, grant) or ""} if job else None),
           "internal_allowed": raw,
           # M15-C5: the staff member who prepared it does not approve it
           "prepared_by_me": bool(p.prepared_by_id) and p.prepared_by_id == grant.user_id}
    if detail:
        # Internal figures only for staff who see figures and identities raw; others get the
        # aggregated external version (M16-C5).
        version = "internal" if raw else "external"
        figs = (p.figures or {}).get(version) or {}
        out.update({"version": version, "sections": [{"key": k, "en": en, "ar": ar, "kpis": list(c)}
                                                        for k, en, ar, c in KPI_SECTIONS],
                    "figures": figs, "completion": (p.figures or {}).get("completion"),
                    # the external version (its PDF and screen) gives the archived documents' total only
                    "document_index": p.document_index if raw else
                    {**(p.document_index or {}), "archived_documents": [],
                     "archived_total": sum(x.get("n", 0) for x in (p.document_index or {}).get("archived_documents") or [])}})
    return out


class _Packs(ControlView):
    required = ("numbers", Access.MASKED)


class PackListView(_Packs):
    def get(self, request):
        return Response([pack_json(p, self.grant) for p in FundingPack.objects.select_related(
            "prepared_by", "approved_by")[:100]])

    def post(self, request):
        self.need("numbers", Access.FULL, "Preparing a pack needs full access to the figures.")
        try:
            export_grant(self.grant)
        except ExportError as e:
            raise PermissionDenied(str(e))
        p = body(request)
        title = str(p.get("title") or "").strip()
        if not title:
            bad("Give the pack a title (e.g. Q3 2026 funding pack).", "title")
        period = p.get("period") or {}
        try:
            start = dt.date.fromisoformat(str(period.get("from")))
            end = dt.date.fromisoformat(str(period.get("to")))
        except (ValueError, TypeError, AttributeError):
            bad("Choose the pack period (YYYY-MM-DD).", "period")
        if start > end:
            bad("The period starts after it ends.", "period")
        pack = FundingPack.objects.create(title=title[:200], period_start=start, period_end=end,
                                          data_completion_notes=str(p.get("data_completion_notes") or "")[:4000],
                                          prepared_by=request.user)
        lang = "ar" if str(p.get("lang", self.lang())).startswith("ar") else "en"
        job = jobs.enqueue("funding_pack", user=request.user, title=pack.title, params={"pack": str(pack.pk), "lang": lang})
        return Response(dict(pack_json(pack, self.grant), job=job_json(job)), status=201)


class PackDetailView(_Packs):
    def get(self, request, pk):
        return Response(pack_json(_pack_or_404(pk), self.grant, detail=True))

    def patch(self, request, pk):
        self.need("numbers", Access.FULL)
        pack = _pack_or_404(pk)
        if pack.status == FundingPack.Status.APPROVED:
            bad("An approved pack is frozen.", "status")
        p = body(request)
        if "title" in p and str(p["title"]).strip():
            pack.title = str(p["title"]).strip()[:200]
        if "data_completion_notes" in p:
            pack.data_completion_notes = str(p["data_completion_notes"] or "")[:4000]
        # M15-C5: whoever last wrote the pack is its preparer — they cannot also approve it
        pack.prepared_by = request.user
        pack.save()
        return Response(pack_json(pack, self.grant, detail=True))


class PackRebuildView(_Packs):
    def post(self, request, pk):
        self.need("numbers", Access.FULL)
        try:
            export_grant(self.grant)
        except ExportError as e:
            raise PermissionDenied(str(e))
        pack = _pack_or_404(pk)
        if pack.status == FundingPack.Status.APPROVED:
            bad("An approved pack is frozen — prepare a new one.", "status")
        lang = "ar" if str(body(request).get("lang", self.lang())).startswith("ar") else "en"
        pack.prepared_by = request.user          # rebuilt files are prepared by whoever rebuilt them
        pack.save(update_fields=["prepared_by"])
        job = jobs.enqueue("funding_pack", user=request.user, title=pack.title, params={"pack": str(pack.pk), "lang": lang})
        return Response(job_json(job), status=201)


class PackApproveView(_Packs):
    def post(self, request, pk):
        self.need("approve", Access.FULL, "Only staff who can approve may approve a pack.")
        pack = _pack_or_404(pk)
        if pack.status == FundingPack.Status.APPROVED:
            bad("Already approved.", "status")
        if pack.prepared_by_id == request.user.pk:
            # M15-C5: what goes to a funder is approved by someone other than who prepared it
            raise PermissionDenied("A pack is approved by a different staff member than the one who prepared it.")
        if not (pack.internal_file and pack.external_file):
            bad("The pack files are still being prepared.", "status")
        job = _last_job(pack)
        if job is not None and job.status in (ControlJob.Status.QUEUED, ControlJob.Status.RUNNING):
            bad("The pack is being rebuilt — approve it when it is ready.", "status")
        from .. import funding

        pack.status = FundingPack.Status.APPROVED
        pack.approved_by, pack.approved_at = request.user, timezone.now()
        try:
            # M16-C6: the files say approved, when and by whom — printed again from the stored figures
            replaced = funding.stamp_approved(pack)
        except ValueError as e:
            bad(str(e), "status")
        pack.save(update_fields=["status", "approved_by", "approved_at", "internal_file", "external_file",
                                 "tables_file", "external_tables_file"])
        for name in replaced:     # the draft files the approved ones replace
            try:
                pack.internal_file.storage.delete(name)
            except OSError:
                pass
        audit.log_event(AuditLog.Action.APPROVE, target=pack, actor=request.user,
                        meta={"period": f"{pack.period_start} → {pack.period_end}",
                              "prepared_at": str(_prepared_at(pack)),
                              "prepared_by": pack.prepared_by.email if pack.prepared_by_id else ""})
        return Response(pack_json(pack, self.grant, detail=True))


FILES = {"internal": "internal_file", "external": "external_file", "tables": "tables_file",
         "external_tables": "external_tables_file"}
PUBLIC = {"external", "external_tables"}   # aggregated, identity-hidden versions


class PackFileView(_Packs):
    def get(self, request, pk, which):
        if which not in FILES:
            raise NotFound()
        pack = _pack_or_404(pk)
        f = getattr(pack, FILES[which])
        if not f:
            raise NotFound()
        try:
            mine = export_grant(self.grant)
        except ExportError as e:
            raise PermissionDenied(str(e))
        if which not in PUBLIC:
            needed = (pack.figures or {}).get("modes") or {c: "raw" for c in FILE_CATEGORIES}
            if not sees_at_least(mine, needed):
                raise PermissionDenied("The internal version contains data your role does not see — use the external version.")
        path = f.path
        if not os.path.exists(path):
            raise NotFound("The file is no longer available.")
        audit.log_event(AuditLog.Action.EXPORT, target=pack, actor=request.user,
                        meta={"download": True, "version": which})
        name = os.path.basename(f.name)
        resp = FileResponse(open(path, "rb"), as_attachment=True, filename=name,
                            content_type=mimetypes.guess_type(name)[0] or "application/octet-stream")
        resp["Cache-Control"] = "no-store"
        return resp
