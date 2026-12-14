"""
Private uploads (KYC / KYB documents, deposit receipts, certificates, death certificates…).

Two protections:

  names   `PrivateUpload(prefix)` stores each file as <prefix>/<random 64 hex><ext> — the
          original file name is never part of the path, so a link can't be guessed.
  access  nginx serves only public media (property images / documents) itself; requests for
          a PRIVATE_PREFIXES folder are passed to Django, where `private_media` serves the
          file to a signed-in admin only (the Django admin links to it). Investors, owners and
          partners get their own files through the authenticated download endpoints of each
          app, never through /media/.

Keep PRIVATE_PREFIXES in sync with the nginx `location ~ ^/media/(…)/` of the API site.
"""
from __future__ import annotations

import mimetypes
import os
import uuid

from django.conf import settings
from django.http import FileResponse, Http404
from django.utils.deconstruct import deconstructible

PRIVATE_PREFIXES = (
    "broker_leads",
    "broker_licenses",
    "certificates",
    "control_archive",
    "control_exports",
    "deliverable_documents",
    "deposit_proofs",
    "developer_kyb_documents",
    "estate_claims",
    "kyc_documents",
    "lp_documents",
    "lp_kyb_documents",
    "owner_documents",
    "owner_kyb_documents",
    "partner_kyb_documents",
    "role_applications",
    "submission_documents",
    "sukuk_certificates",
)


@deconstructible
class PrivateUpload:
    """upload_to for private files: <prefix>/<YYYY>/<MM>/<random><ext>."""

    def __init__(self, prefix: str):
        assert prefix in PRIVATE_PREFIXES, prefix
        self.prefix = prefix

    def __call__(self, instance, filename):
        from django.utils import timezone

        ext = os.path.splitext(filename or "")[1].lower()[:8]
        now = timezone.now()
        return f"{self.prefix}/{now:%Y/%m}/{uuid.uuid4().hex}{uuid.uuid4().hex}{ext}"

    def __eq__(self, other):
        return isinstance(other, PrivateUpload) and other.prefix == self.prefix


CONTROL_ONLY_PREFIXES = ("control_archive", "control_exports")

# Folders holding identity / business-verification documents: only staff whose Control Center role
# may view identity documents can open them (the same rule as the Control Center archive), and every
# opening is written to the audit log. Deposit receipts carry bank details: bank-data permission.
ID_DOCUMENT_PREFIXES = (
    "broker_licenses", "developer_kyb_documents", "estate_claims", "kyc_documents", "lp_documents",
    "lp_kyb_documents", "owner_documents", "owner_kyb_documents", "partner_kyb_documents", "role_applications",
)
BANK_PREFIXES = ("deposit_proofs",)


def _allowed(user, folder: str) -> bool:
    if user.is_superuser:
        return True
    from apps.control.permissions import Access, grant_for

    # M15-C2: every other private folder (broker leads, certificates, deliverables, submissions, sukuk
    # certificates) names people — a role that sees personal data, never a staff account with no
    # Control Center role at all
    need = "id_documents" if folder in ID_DOCUMENT_PREFIXES else "bank" if folder in BANK_PREFIXES else "personal"
    g = grant_for(user)
    return bool(g and g.at_least(need, Access.VIEW))


def private_media(request, path: str):
    """Serve a private upload to a signed-in admin (Django admin session) whose role may see that kind
    of file — 404 otherwise. Every opening is audited."""
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated and user.is_active and user.is_staff):
        raise Http404()
    root = os.path.realpath(settings.MEDIA_ROOT)
    full = os.path.realpath(os.path.join(root, path))
    if not full.startswith(root + os.sep) or path.split("/", 1)[0] not in PRIVATE_PREFIXES:
        raise Http404()
    if path.split("/", 1)[0] in CONTROL_ONLY_PREFIXES:
        # Archived identity documents and Control Center exports are served ONLY by the Control
        # Center endpoints, which check the staff role's document / export permission and
        # write the access to the audit log — never by this generic staff view.
        raise Http404()
    folder = path.split("/", 1)[0]
    if not _allowed(user, folder):
        raise Http404()
    if not os.path.isfile(full):
        raise Http404()
    from apps.control import audit
    from apps.control.models import AuditLog

    audit.log_event(AuditLog.Action.VIEW_DOCUMENT, target_type="private_file", target_id=path[-64:],
                    target_label=folder, actor=user, meta={"folder": folder, "via": "admin media link"})
    ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
    resp = FileResponse(open(full, "rb"), content_type=ctype)
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, no-store"
    return resp
