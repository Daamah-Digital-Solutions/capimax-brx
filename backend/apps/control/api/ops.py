"""Operational endpoints: maker–checker approvals (M15 / MC-01..03), roles & staff assignments
(RL-01..09), reconciliation exceptions (M12) and the identity-document archive (M03)."""
from __future__ import annotations

import mimetypes
import os

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.http import FileResponse
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from .. import approvals, audit, refs
from ..models import (CAPABILITIES, Access, ApprovalRequest, ArchivedDocument, ArchivePolicy, AuditLog,
                      ReconException, StaffRole, StaffRoleAssignment)
from .common import ControlView, bad, body

User = get_user_model()


def _approval_error(exc: approvals.ApprovalError):
    if exc.code in ("forbidden", "same_person", "conflict"):
        raise PermissionDenied({"detail": str(exc), "code": exc.code})
    raise ValidationError({"detail": str(exc), "code": exc.code})


def _uuid_get(qs, pk):
    try:
        obj = qs.filter(pk=pk).first()
    except (ValueError, DjangoValidationError):
        obj = None
    if obj is None:
        raise NotFound()
    return obj


# --------------------------------------------------------------------------- #
# Approvals
# --------------------------------------------------------------------------- #
KINDS = {
    "balance_adjustment": ("Balance adjustment", "تعديل رصيد"),
    "manual_settlement": ("Manual settlement", "تسوية يدوية"),
    "distribution": ("Distribution approval", "اعتماد توزيع"),
    "commission_payout": ("Commission approval", "اعتماد عمولة"),
}


def approval_json(req: ApprovalRequest, grant, user):
    show_people = grant.column_mode("personal") == "raw"
    show_numbers = grant.column_mode("numbers") == "raw"
    can_decide = (grant.level("approve") == Access.FULL and show_numbers
                  and req.status == ApprovalRequest.Status.PENDING and req.maker_id != user.pk)
    data = {
        "id": str(req.pk), "ref": refs.ref(req), "kind": req.kind, "status": req.status,
        "kind_en": KINDS.get(req.kind, (req.kind,))[0], "kind_ar": KINDS.get(req.kind, ("", req.kind))[1],
        "target": {"type": req.target_type, "id": req.target_id, "ref": req.target_ref,
                   # the description can carry an amount (a deposit's own label): only with figures too
                   "label": req.target_label if show_people and show_numbers else ""},
        # free text written by staff can name people or amounts: shown to roles that see people raw
        "reason": req.reason if show_people else ("•••" if req.reason else ""),
        "decision_note": req.decision_note if show_people else ("•••" if req.decision_note else ""),
        "maker": req.maker.email if show_people else "", "checker": (req.checker.email if req.checker_id else "")
        if show_people else "",
        "created_at": req.created_at, "decided_at": req.decided_at,
        "is_mine": req.maker_id == user.pk, "can_decide": can_decide,
        "can_cancel": req.maker_id == user.pk and req.status == ApprovalRequest.Status.PENDING,
    }
    if show_numbers:
        after = dict(req.after or {})
        split = after.pop("split", None)
        after.pop("holder_ids", None)
        if split is not None and not show_people:
            split = [{k: v for k, v in r.items() if k not in ("email", "user_id")} for r in split]
        result = dict(req.result or {})
        if isinstance(result.get("error"), str):  # a stored failure reads in the reader's language
            from apps.control.datasets.base import LANG
            from apps.control.messages_ar import translate

            if LANG.get() == "ar":
                result["error"] = translate(result["error"])
        from apps.control.datasets.control import mask_fields

        data.update({"payload": mask_fields(req.payload, grant), "before": req.before, "after": after, "split": split,
                     "result": result if req.result is not None else None})
    return data


class ApprovalKindsView(ControlView):
    def get(self, request):
        return Response({"kinds": [{"kind": k, "en": en, "ar": ar} for k, (en, ar) in KINDS.items()],
                         "settlement_actions": list(approvals.SETTLEMENT_ACTIONS),
                         "maker_checker": approvals.maker_checker_enabled()})


class ApprovalListView(ControlView):
    def get(self, request):
        qs = ApprovalRequest.objects.select_related("maker", "checker")
        st = request.query_params.get("status")
        if st:
            qs = qs.filter(status=st)
        if request.query_params.get("mine"):
            qs = qs.filter(maker=request.user)
        g = self.grant
        return Response([approval_json(r, g, request.user) for r in qs[:300]])

    def post(self, request):
        p = body(request)
        try:
            req = approvals.request_approval(p.get("kind"), maker=request.user, payload=p.get("payload") or {},
                                             reason=p.get("reason") or "")
        except approvals.ApprovalError as exc:
            _approval_error(exc)
        return Response(approval_json(req, self.grant, request.user), status=201)


class ApprovalDetailView(ControlView):
    def get(self, request, pk):
        req = _uuid_get(ApprovalRequest.objects.select_related("maker", "checker"), pk)
        return Response(approval_json(req, self.grant, request.user))


class ApprovalDecisionView(ControlView):
    action = ""

    def post(self, request, pk):
        _uuid_get(ApprovalRequest.objects.all(), pk)
        note = body(request).get("note") or ""
        try:
            if self.action == "approve":
                req = approvals.approve(pk, checker=request.user, note=note)
            elif self.action == "reject":
                req = approvals.reject(pk, checker=request.user, note=note)
            else:
                req = approvals.cancel(pk, maker=request.user)
        except approvals.ApprovalError as exc:
            _approval_error(exc)
        req.refresh_from_db()
        return Response(approval_json(req, self.grant, request.user))


class DistributionPreviewView(ControlView):
    """The exact split a distribution would credit, before anyone files it (no money moves)."""

    required = ("numbers", Access.VIEW)

    def post(self, request):
        p = body(request)
        if self.grant.level("edit") != Access.FULL:   # §08: preparing a money request is making, not checking
            raise PermissionDenied("Your role cannot prepare distributions.")
        try:
            pool = approvals._money(p.get("pool_amount_usd"), "pool_amount_usd")
            res = approvals.preview_distribution(p.get("property_slug"), pool)
        except approvals.ApprovalError as exc:
            _approval_error(exc)
        if self.grant.column_mode("personal") != "raw":
            res["rows"] = [{k: v for k, v in r.items() if k not in ("email", "user_id")} for r in res["rows"]]
        return Response(res)


# --------------------------------------------------------------------------- #
# Roles & staff (RL-01..09)
# --------------------------------------------------------------------------- #
def _is_gm(request, grant) -> bool:
    return request.user.is_superuser or grant.role_code == "general_manager"


def role_json(role: StaffRole):
    return {"id": str(role.pk), "code": role.code, "name_en": role.name_en, "name_ar": role.name_ar,
            "description_en": role.description_en, "description_ar": role.description_ar,
            "permissions": {c: role.level(c) for c in CAPABILITIES}, "is_builtin": role.is_builtin,
            "members": _members(role)}


def _members(role: StaffRole) -> int:
    """Staff who act with this role: its active assignments — and, for the general manager, every active
    superuser too (a superuser acts as the general manager whatever role row they hold)."""
    from django.contrib.auth import get_user_model
    from django.db.models import Q

    if role.code != "general_manager":
        # a superuser on another role still acts as the general manager — not counted here
        return role.assignments.filter(is_active=True, user__is_active=True, user__is_superuser=False,
                                       user__is_staff=True).count()
    return get_user_model().objects.filter(is_active=True).filter(
        Q(is_superuser=True) | Q(is_staff=True, control_role__is_active=True, control_role__role=role)).count()


def _clean_permissions(raw) -> dict:
    if not isinstance(raw, dict):
        bad("permissions must be an object.", "permissions")
    from apps.control.permissions import ALLOWED_LEVELS

    out = {}
    for c in CAPABILITIES:
        v = str(raw.get(c, Access.NONE))
        if v not in ALLOWED_LEVELS[c]:
            # M15-C1: only a level the code enforces — e.g. approving is full or none, never "view"
            bad(f"{c}: unknown level {v}.", "permissions")
        out[c] = v
    return out


class RoleListView(ControlView):
    def get(self, request):
        from apps.control.permissions import ALLOWED_LEVELS

        return Response({"capabilities": list(CAPABILITIES), "levels": [a.value for a in Access],
                         "allowed": {c: [str(x) for x in ALLOWED_LEVELS[c]] for c in CAPABILITIES},
                         "can_manage": _is_gm(request, self.grant),
                         "roles": [role_json(r) for r in StaffRole.objects.all()]})

    def post(self, request):
        if not _is_gm(request, self.grant):
            raise PermissionDenied("Only the general manager can manage roles.")
        p = body(request)
        from django.utils.text import slugify

        name_en, name_ar = (p.get("name_en") or "").strip(), (p.get("name_ar") or "").strip()
        if not name_en or not name_ar:
            bad("Both the English and Arabic names are required.")
        code = slugify(p.get("code") or name_en).replace("-", "_")[:40]
        if not code or StaffRole.objects.filter(code=code).exists():
            bad("A role with this code already exists.", "code")
        role = StaffRole.objects.create(code=code, name_en=name_en[:80], name_ar=name_ar[:80],
                                        description_en=(p.get("description_en") or "")[:255],
                                        description_ar=(p.get("description_ar") or "")[:255],
                                        permissions=_clean_permissions(p.get("permissions") or {}))
        return Response(role_json(role), status=201)


class RoleDetailView(ControlView):
    def patch(self, request, pk):
        if not _is_gm(request, self.grant):
            raise PermissionDenied("Only the general manager can manage roles.")
        role = _uuid_get(StaffRole.objects.all(), pk)
        p = body(request)
        if role.code == "general_manager" and "permissions" in p:
            bad("The general manager always has full access.", "permissions")
        for f in ("name_en", "name_ar"):
            if f in p:
                v = (p.get(f) or "").strip()
                if not v:
                    bad("The name cannot be empty.", f)
                setattr(role, f, v[:80])
        for f in ("description_en", "description_ar"):
            if f in p:
                setattr(role, f, (p.get(f) or "")[:255])
        if "permissions" in p:
            role.permissions = _clean_permissions(p["permissions"])
        role.save()
        return Response(role_json(role))

    def delete(self, request, pk):
        if not _is_gm(request, self.grant):
            raise PermissionDenied("Only the general manager can manage roles.")
        role = _uuid_get(StaffRole.objects.all(), pk)
        if role.is_builtin:
            bad("Built-in roles can be edited but not deleted.")
        if role.assignments.exists():
            bad("Move the staff members on this role to another role first.")
        role.delete()
        return Response(status=204)


def staff_json(u, a):
    return {"id": str(u.pk), "email": u.email, "name": getattr(getattr(u, "profile", None), "full_name", "") or "",
            "is_superuser": u.is_superuser, "is_active": u.is_active, "last_login": u.last_login,
            # a superuser acts as the general manager whatever role row they hold (grant_for) — shown as such
            "role": "general_manager" if u.is_superuser else (a.role.code if a else None),
            "role_name_en": "General manager" if u.is_superuser else (a.role.name_en if a else ""),
            "role_name_ar": "المدير العام" if u.is_superuser else (a.role.name_ar if a else ""),
            "assignment_active": bool(a and a.is_active) or u.is_superuser}


class StaffListView(ControlView):
    """Staff accounts (is_staff) and their Control Center role. Staff accounts themselves are
    created in the Django admin; here the general manager gives or removes access."""

    def get(self, request):
        if not _is_gm(request, self.grant):
            raise PermissionDenied("Only the general manager can manage staff access.")
        out = []
        for u in User.objects.filter(is_staff=True).select_related("profile").order_by("email"):
            a = StaffRoleAssignment.objects.select_related("role").filter(user=u).first()
            out.append(staff_json(u, a))
        return Response(out)


class StaffAssignView(ControlView):
    def put(self, request, pk):
        if not _is_gm(request, self.grant):
            raise PermissionDenied("Only the general manager can manage staff access.")
        u = _uuid_get(User.objects.filter(is_staff=True), pk)
        p = body(request)
        code = p.get("role")
        with transaction.atomic():
            a = StaffRoleAssignment.objects.select_for_update().filter(user=u).first()
            if not code:  # remove access
                if u.pk == request.user.pk:
                    bad("You cannot remove your own access.")
                if a:
                    a.is_active = False
                    a.save(update_fields=["is_active", "updated_at"])
            else:
                role = StaffRole.objects.filter(code=code).first()
                if role is None:
                    bad("Unknown role.", "role")
                if u.pk == request.user.pk and not request.user.is_superuser and role.code != "general_manager":
                    bad("You cannot lower your own access.")
                if a:
                    a.role, a.is_active, a.assigned_by = role, True, request.user
                    a.save()
                else:
                    a = StaffRoleAssignment.objects.create(user=u, role=role, assigned_by=request.user)
        a = StaffRoleAssignment.objects.select_related("role").filter(user=u).first()
        return Response(staff_json(u, a))


# --------------------------------------------------------------------------- #
# Exceptions (M12-S4 / M09-S5)
# --------------------------------------------------------------------------- #
class ExceptionActionView(ControlView):
    """Assign, start, resolve, dismiss or reopen an exception — every change is audited."""

    def post(self, request, pk):
        g = self.grant
        if g.level("edit") != Access.FULL:   # §08: working an exception is an edit
            raise PermissionDenied("Your role cannot work on exceptions.")
        exc = _uuid_get(ReconException.objects.all(), pk)
        p = body(request)
        action = p.get("action")
        note = (p.get("note") or "").strip()
        S = ReconException.Status
        if action == "assign":
            uid = p.get("assignee_id")
            if uid:
                exc.assignee = _uuid_get(User.objects.filter(is_staff=True), uid)
            else:
                exc.assignee = None
            if exc.status == S.OPEN and exc.assignee:
                exc.status = S.IN_PROGRESS
        elif action == "start":
            exc.status = S.IN_PROGRESS
            if not exc.assignee_id:
                exc.assignee = request.user
        elif action in ("resolve", "dismiss"):
            if len(note) < 5:
                bad("Please describe what was done (at least a few words).", "note")
            exc.status = S.RESOLVED if action == "resolve" else S.DISMISSED
            exc.resolution = note
            exc.resolved_at, exc.resolved_by = timezone.now(), request.user
        elif action == "note":
            if not note:
                bad("Write the action taken.", "note")
            stamp = timezone.localtime().strftime("%Y-%m-%d %H:%M")
            exc.action_taken = (exc.action_taken + "\n" if exc.action_taken else "") + f"[{stamp} {request.user.email}] {note}"
        elif action == "reopen":
            exc.status, exc.resolved_at, exc.resolved_by = S.OPEN, None, None
        else:
            bad("Unknown action.", "action")
        exc.save()
        return Response({"id": str(exc.pk), "status": exc.status,
                         "assignee": exc.assignee.email if exc.assignee_id else "",
                         "action_taken": exc.action_taken, "resolution": exc.resolution})


class StaffDirectoryView(ControlView):
    """Staff members work can be assigned to (names only)."""

    def get(self, request):
        # only staff who can assign work (edit) need the directory; e-mails follow the personal-data rule
        if self.grant.level("edit") != Access.FULL:
            raise PermissionDenied("Your role cannot assign work.")
        from apps.control.permissions import mask_text

        raw = self.grant.column_mode("personal") == "raw"
        rows = User.objects.filter(is_staff=True, is_active=True).order_by("email").values("id", "email")
        return Response([{"id": str(r["id"]), "email": r["email"] if raw else mask_text(r["email"])} for r in rows])


# --------------------------------------------------------------------------- #
# Documents (M03) — preview / download, permission-checked and audited
# --------------------------------------------------------------------------- #
class DocumentFileView(ControlView):
    download = False

    def get(self, request, pk):
        need = Access.FULL if self.download else Access.VIEW
        if not self.grant.at_least("id_documents", need):
            raise PermissionDenied("Your role cannot open identity documents." if not self.download
                                   else "Your role can view documents but not download them.")
        doc = _uuid_get(ArchivedDocument.objects.select_related("party_user"), pk)
        if not doc.file:
            raise NotFound("This document is not kept at Capimax (see its archive status).")
        path = doc.file.path
        if not os.path.exists(path):
            raise NotFound("The archived file is missing.")
        audit.log_event(AuditLog.Action.DOWNLOAD_DOCUMENT if self.download else AuditLog.Action.VIEW_DOCUMENT,
                        target=doc, actor=request.user,
                        meta={"party": doc.party_user.email, "document_type": doc.document_type})
        ctype = doc.content_type or mimetypes.guess_type(doc.file_name or path)[0] or "application/octet-stream"
        resp = FileResponse(open(path, "rb"), as_attachment=self.download,
                            filename=doc.file_name or os.path.basename(path), content_type=ctype)
        resp["Cache-Control"] = "no-store"
        resp["X-Content-Type-Options"] = "nosniff"
        resp["Content-Security-Policy"] = "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; sandbox"
        return resp


POLICY_FIELDS = ("retention_years", "legal_basis", "archive_sumsub", "archive_local_uploads", "auto_archive_new",
                 "expiry_warning_days")


def policy_json(p: ArchivePolicy):
    return {**{f: getattr(p, f) for f in POLICY_FIELDS},
            "updated_by": p.updated_by.email if p.updated_by_id else "", "updated_at": p.updated_at}


class ArchivePolicyView(ControlView):
    def get(self, request):
        return Response(policy_json(ArchivePolicy.get()))

    def put(self, request):
        g = self.grant
        if not (_is_gm(request, g) or (g.level("id_documents") == Access.FULL and g.level("edit") == Access.FULL)):
            raise PermissionDenied("Your role cannot change the archive policy.")
        pol = ArchivePolicy.get()
        p = body(request)
        for f in POLICY_FIELDS:
            if f not in p:
                continue
            v = p[f]
            if f in ("retention_years", "expiry_warning_days"):
                try:
                    v = int(v)
                except (TypeError, ValueError):
                    bad("Must be a whole number.", f)
                if not (1 <= v <= (50 if f == "retention_years" else 365)):
                    bad("Out of range.", f)
            elif f == "legal_basis":
                v = str(v or "")[:4000]
            else:
                v = bool(v)
            setattr(pol, f, v)
        pol.updated_by = request.user
        pol.save()
        return Response(policy_json(pol))


class ArchiveRunView(ControlView):
    """Start the archiving job now (it also runs on its schedule)."""

    def post(self, request):
        g = self.grant
        if not g.at_least("id_documents", Access.FULL):
            raise PermissionDenied("Your role cannot run the archive.")
        from .. import jobs
        from .core import job_json

        job = jobs.enqueue("archive_documents", user=request.user, title="Document archiving")
        return Response(job_json(job), status=201)


# --------------------------------------------------------------------------- #
# Support requests (M12 — D13)
# --------------------------------------------------------------------------- #
class TicketActionView(ControlView):
    """Assign a support request to a staff member, link it to the transaction it is about (by
    its reference), unlink it, or change its status. Every change is audited (global audit)."""

    def post(self, request, pk):
        from apps.support.models import SupportTicket

        if self.grant.level("edit") != Access.FULL:
            raise PermissionDenied("Your role cannot work on support requests.")
        t = _uuid_get(SupportTicket.objects.all(), pk)
        p = body(request)
        action = p.get("action")
        if action == "assign":
            uid = p.get("assignee_id")
            t.assignee = _uuid_get(User.objects.filter(is_staff=True), uid) if uid else None
        elif action == "link":
            found = refs.resolve(str(p.get("ref") or ""))
            if not found:
                bad("No record has this reference.", "ref")
            label, qs = found
            if qs.count() != 1:
                bad("This reference matches more than one record — use the full reference.", "ref")
            obj = qs.first()
            t.linked_type, t.linked_id, t.linked_ref = label, str(obj.pk), refs.ref(obj)
        elif action == "unlink":
            t.linked_type, t.linked_id, t.linked_ref = "", "", ""
        elif action == "status":
            st = p.get("status")
            if st not in SupportTicket.Status.values:
                bad("Unknown status.", "status")
            t.status = st
        else:
            bad("Unknown action.", "action")
        t.save()
        return Response({"id": str(t.pk), "reference": t.reference, "status": t.status,
                         "assignee": t.assignee.email if t.assignee_id else "",
                         "linked": {"type": t.linked_type, "id": t.linked_id, "ref": t.linked_ref}})

