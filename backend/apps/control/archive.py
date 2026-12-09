"""
DF-13 — document archive kept at Capimax.

Every identity / verification document a party submits is copied into the private archive
(`ArchivedDocument`, files under the protected `control_archive/` prefix) with its type,
country, issue and expiry dates, review status, version and an archive status:

* archived       — a copy is held at Capimax (checksum recorded);
* provider_only  — the document exists only at the verification provider (Sumsub) — e.g. the
                   provider refused the download — so staff know exactly which ones;
* failed         — the retrieval failed; retried by the next archiving run.

Sources: Sumsub applicant images (investor KYC) and every document uploaded on the platform
itself (KYC uploads, broker licence, owner/developer/LP/partner KYB files, role applications).
Each source document is archived once (`origin` + `origin_id` unique); re-running only fills
what is missing. Viewing / downloading an archived file is permission-checked and audit-logged
(views), never public.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import logging
import mimetypes
import os

from django.apps import apps
from django.core.files.base import ContentFile
from django.utils import timezone
from django.utils.dateparse import parse_date

from . import audit
from .models import ArchivedDocument as Doc
from .models import ArchivePolicy

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Sumsub (read-only API calls)
# --------------------------------------------------------------------------- #
def _sumsub_get(path: str, *, binary=False):
    from django.conf import settings

    from apps.kyc import sumsub

    if not sumsub.is_configured():
        raise sumsub.SumsubNotConfigured("Sumsub API keys are not configured.")
    import requests

    url = settings.SUMSUB_BASE_URL.rstrip("/") + path
    resp = requests.get(url, headers=sumsub._signed_headers("GET", path, b""), timeout=30)
    if resp.status_code >= 300:
        err = sumsub.SumsubError(f"Sumsub returned HTTP {resp.status_code}.")
        err.http_status = resp.status_code
        raise err
    return (resp.content, resp.headers.get("Content-Type", "")) if binary else resp.json()


REVIEW_MAP = {"GREEN": Doc.ReviewStatus.APPROVED, "RED": Doc.ReviewStatus.REJECTED}


def _save_file(doc: Doc, content: bytes, name: str, content_type: str):
    doc.sha256 = hashlib.sha256(content).hexdigest()
    doc.content_type = content_type or mimetypes.guess_type(name)[0] or "application/octet-stream"
    doc.file_name = name[:200]
    doc.file.save(name, ContentFile(content), save=False)
    doc.archive_status = Doc.ArchiveStatus.ARCHIVED
    doc.archive_error = ""
    doc.archived_at = timezone.now()


def archive_sumsub_applicant(kyc) -> dict:
    """Archive every document image of one Sumsub applicant. Returns counts."""
    out = {"archived": 0, "provider_only": 0, "failed": 0, "skipped": 0}
    applicant_id = kyc.sumsub_applicant_id
    if not applicant_id:
        return out
    applicant = _sumsub_get(f"/resources/applicants/{applicant_id}/one")
    inspection_id = applicant.get("inspectionId") or ""
    id_docs = {}
    for d in ((applicant.get("info") or {}).get("idDocs") or []):
        id_docs[(d.get("idDocType"), d.get("country"))] = d
    items = (_sumsub_get(f"/resources/applicants/{applicant_id}/metadata/resources") or {}).get("items") or []
    for it in items:
        image_id = str(it.get("id") or "")
        if not image_id:
            continue
        existing = Doc.objects.filter(origin="sumsub", origin_id=image_id).first()
        kept = bool(existing and existing.archive_status == Doc.ArchiveStatus.ARCHIVED)
        before = _meta(existing) if kept else None
        d = it.get("idDocDef") or {}
        meta = id_docs.get((d.get("idDocType"), d.get("country")), {})
        doc = existing or Doc(origin="sumsub", origin_id=image_id)
        doc.party_type = Doc.PartyType.INVESTOR
        doc.party_user_id = kyc.user_id
        doc.document_type = (d.get("idDocType") or "OTHER")[:60]
        doc.document_label = " ".join(x for x in (d.get("idDocType"), d.get("idDocSubType")) if x)[:160]
        doc.country = (d.get("country") or "")[:80]
        doc.issued_on = parse_date(meta.get("issuedDate") or "") if meta.get("issuedDate") else None
        doc.expires_on = parse_date(meta.get("validUntil") or "") if meta.get("validUntil") else None
        doc.verification_ref = f"{applicant_id}/{image_id}"[:120]
        answer = ((it.get("reviewResult") or {}).get("reviewAnswer") or "").upper()
        doc.review_status = REVIEW_MAP.get(answer, Doc.ReviewStatus.PENDING)
        doc.is_approved_version = answer == "GREEN" and not it.get("deactivated")
        added = it.get("addedDate")
        if added:
            from django.utils.dateparse import parse_datetime

            dtv = parse_datetime(added.replace(" ", "T")) if isinstance(added, str) else None
            if dtv and timezone.is_naive(dtv):
                dtv = timezone.make_aware(dtv, dt.timezone.utc)
            doc.submitted_at = dtv
        _expire_if_due(doc)
        if kept:  # C6: Sumsub never changes an image's bytes (a new upload is a new image id), so
            # only what Sumsub says about it is refreshed: review answer, deactivation, expiry.
            if _meta(doc) == before:
                out["skipped"] += 1
            else:
                doc.save()
                out["refreshed"] = out.get("refreshed", 0) + 1
            continue
        insp = str(it.get("inspectionId") or inspection_id or "")
        if not insp:
            doc.archive_status = Doc.ArchiveStatus.FAILED
            doc.archive_error = "Sumsub did not return the applicant's inspection id — retried on the next run."
            out["failed"] += 1
            doc.save()
            continue
        try:
            content, ctype = _sumsub_get(f"/resources/inspections/{insp}/resources/{image_id}", binary=True)
            fm = it.get("fileMetadata") or {}
            name = fm.get("fileName") or f"{doc.document_type}-{image_id}"
            _save_file(doc, content, os.path.basename(name), ctype or fm.get("fileType", ""))
            out["archived"] += 1
        except Exception as exc:
            msg = str(exc)
            doc.archive_status = (Doc.ArchiveStatus.PROVIDER_ONLY if getattr(exc, "http_status", None) in (403, 404)
                                  else Doc.ArchiveStatus.FAILED)
            doc.archive_error = msg[:255]
            out["provider_only" if doc.archive_status == Doc.ArchiveStatus.PROVIDER_ONLY else "failed"] += 1
        doc.save()
    return out


# --------------------------------------------------------------------------- #
# Documents uploaded on the platform itself
# --------------------------------------------------------------------------- #
# (model label, file field, party type, how to reach the user, type field / fixed type, review field)
LOCAL_SOURCES = (
    ("kyc.KYCDocument", "file", "investor", "kyc.user", "document_type", "status"),
    ("broker.BrokerProfile", "license_document", "broker", "user", "=broker_license", "status"),
    ("owner.OwnerKYBDocument", "file", "owner", "owner.user", "document_type", "status"),
    ("developer.DeveloperKYBDocument", "file", "developer", "developer.user", "document_type", "status"),
    ("lp.LPKYBDocument", "file", "lp", "lp.user", "document_type", "status"),
    # M08-C1: files a provider uploaded itself (signed agreements …) — not the shared templates
    ("lp.LPDocument", "file", "lp", "user", "document_type", ""),
    ("partners.PartnerKYBDocument", "file", "partner", "partner.user", "document_type", "status"),
    ("roles.RoleApplicationDocument", "file", "investor", "application.user", "kind", "application.status"),
)
LOCAL_REVIEW = {"approved": "approved", "verified": "approved", "rejected": "rejected", "expired": "expired"}


def _resolve(obj, path):
    for part in path.split("."):
        obj = getattr(obj, part, None)
        if obj is None:
            return None
    return obj


def _local_model(label):
    try:
        return apps.get_model(label)
    except LookupError:
        return None


# What a refresh may change on an archived copy (C6). The file itself is never overwritten.
META_FIELDS = ("party_type", "party_user_id", "document_type", "document_label", "country", "issued_on",
               "expires_on", "review_status", "is_approved_version", "submitted_at", "verification_ref")
SUPERSEDED_MARK = "@v"  # an older file of the same upload is kept as "<origin_id>@v<version>"


def _meta(doc):
    return tuple(getattr(doc, f) for f in META_FIELDS)


def _expire_if_due(doc):
    if doc.expires_on and doc.expires_on < timezone.now().date():
        doc.review_status = Doc.ReviewStatus.EXPIRED
        doc.is_approved_version = False


def _keep_old_version(doc):
    """C6: the upload's file changed at the source. The copy already archived is kept as its own
    record (same stored file, never deleted), no longer the approved version, so the history of
    what was submitted stays complete; the main record then takes the new file as version + 1."""
    old = Doc.objects.get(pk=doc.pk)
    old.pk = None
    old.id = None
    old._state.adding = True
    old.origin_id = f"{doc.origin_id}{SUPERSEDED_MARK}{doc.version}"[:120]
    old.is_approved_version = False
    old.save()
    doc.version = (doc.version or 1) + 1


def archive_local(obj, spec) -> str:
    """Archive (or refresh) one platform upload. Returns archived | new_version | refreshed |
    skipped | failed."""
    label, ffield, party_type, user_path, type_src, review_field = spec
    f = getattr(obj, ffield, None)
    if not f or not getattr(f, "name", ""):
        return "skipped"
    origin = f"{obj._meta.label_lower}.{ffield}"
    user = _resolve(obj, user_path)
    if user is None:
        return "skipped"
    existing = Doc.objects.filter(origin=origin, origin_id=str(obj.pk)).first()
    kept = bool(existing and existing.archive_status == Doc.ArchiveStatus.ARCHIVED and existing.sha256)
    doc = existing or Doc(origin=origin, origin_id=str(obj.pk))
    before = _meta(doc) if kept else None
    if label == "roles.RoleApplicationDocument":  # the role the applicant applied for
        applied = (getattr(obj.application, "role", "") or "").lower()
        party_type = applied if applied in Doc.PartyType.values else party_type
    doc.party_type = party_type
    doc.party_user = user
    doc.document_type = (type_src[1:] if type_src.startswith("=") else (getattr(obj, type_src, "") or "document"))[:60]
    doc.document_label = doc.document_type.replace("_", " ")[:160]
    review = (str(_resolve(obj, review_field) or "")).lower() if review_field else ""
    doc.review_status = LOCAL_REVIEW.get(review, Doc.ReviewStatus.PENDING)
    doc.is_approved_version = doc.review_status == Doc.ReviewStatus.APPROVED
    # when the file was submitted: its upload time, a broker's licence submission, else the record's
    doc.submitted_at = (getattr(obj, "uploaded_at", None) or getattr(obj, "license_submitted_at", None)
                        or getattr(obj, "created_at", None))
    for fld in ("expires_on", "expiry_date", "valid_until", "license_expiry"):
        if getattr(obj, fld, None):
            doc.expires_on = getattr(obj, fld)
    _expire_if_due(doc)
    try:
        f.open("rb")
        try:
            content = f.read()
        finally:
            f.close()
    except Exception as exc:
        if kept:  # the source file is gone or unreadable: the archived copy is exactly what it is for
            if _meta(doc) == before:
                return "skipped"
            doc.save()
            return "refreshed"
        doc.archive_status = Doc.ArchiveStatus.FAILED
        doc.archive_error = f"{type(exc).__name__}: {exc}"[:255]
        doc.save()
        return "failed"
    if kept and hashlib.sha256(content).hexdigest() == doc.sha256:
        if _meta(doc) == before:
            return "skipped"
        doc.save()
        return "refreshed"
    result = "archived"
    if kept:
        _keep_old_version(doc)
        result = "new_version"
    _save_file(doc, content, os.path.basename(f.name), "")
    doc.save()
    return result


APPLICANT_ORIGIN = "sumsub_applicant"   # a stand-in row: the applicant's documents could not be read


def _applicant_failed(kyc, exc):
    Doc.objects.update_or_create(
        origin=APPLICANT_ORIGIN, origin_id=str(kyc.sumsub_applicant_id)[:120],
        defaults={"party_type": Doc.PartyType.INVESTOR, "party_user_id": kyc.user_id, "document_type": "OTHER",
                  "document_label": "Sumsub applicant — documents could not be read",
                  "verification_ref": str(kyc.sumsub_applicant_id)[:120],
                  "archive_status": Doc.ArchiveStatus.FAILED, "archive_error": f"{type(exc).__name__}: {exc}"[:255],
                  "review_status": Doc.ReviewStatus.PENDING, "is_approved_version": False})


def _applicant_read(kyc):
    # read now: its own documents are listed, so the stand-in goes (it never held a file)
    Doc.objects.filter(origin=APPLICANT_ORIGIN, origin_id=str(kyc.sumsub_applicant_id)[:120]).delete()


def run_archive(*, sumsub=True, local=True) -> dict:
    policy = ArchivePolicy.get()
    out = {"sumsub": {}, "local": {}}
    with audit.suspended():
        if local and policy.archive_local_uploads:
            for spec in LOCAL_SOURCES:
                model = _local_model(spec[0])
                if model is None or spec[1] not in {f.name for f in model._meta.fields}:
                    continue
                counts = {}
                objs = model.objects.exclude(**{spec[1]: ""}).exclude(**{f"{spec[1]}__isnull": True})
                if spec[0] == "lp.LPDocument":
                    objs = objs.filter(is_template=False)
                for obj in objs.iterator():
                    r = archive_local(obj, spec)
                    counts[r] = counts.get(r, 0) + 1
                out["local"][spec[0]] = counts
        if sumsub and policy.archive_sumsub:
            from apps.kyc import sumsub as ss

            if ss.is_configured():
                UserKYC = apps.get_model("kyc", "UserKYC")
                totals = {"archived": 0, "refreshed": 0, "provider_only": 0, "failed": 0, "skipped": 0,
                          "applicants": 0}
                for kyc in UserKYC.objects.exclude(sumsub_applicant_id__isnull=True).exclude(sumsub_applicant_id=""):
                    try:
                        r = archive_sumsub_applicant(kyc)
                    except Exception as exc:
                        log.warning("Sumsub archive failed for %s: %s", kyc.pk, type(exc).__name__)
                        r = {"failed": 1}
                        # C13: a whole applicant that could not be read is named in the job result
                        # and listed with the documents that failed, until a later run reads it.
                        failed = totals.setdefault("failed_applicants", [])
                        if len(failed) < 200:
                            failed.append({"user_id": str(kyc.user_id), "error": type(exc).__name__})
                        _applicant_failed(kyc, exc)
                    else:
                        _applicant_read(kyc)
                    totals["applicants"] += 1
                    for k, v in r.items():
                        totals[k] = totals.get(k, 0) + v
                out["sumsub"] = totals
            else:
                out["sumsub"] = {"not_configured": True}
    for d in Doc.objects.filter(expires_on__lt=timezone.now().date()).exclude(review_status=Doc.ReviewStatus.EXPIRED):
        Doc.objects.filter(pk=d.pk).update(review_status=Doc.ReviewStatus.EXPIRED, is_approved_version=False)
    return out


# --------------------------------------------------------------------------- #
# Jobs + schedule (nightly, after the reconciliation)
# --------------------------------------------------------------------------- #
from .jobs import enqueue, handler  # noqa: E402
from .schedules import RECURRING  # noqa: E402


class RetentionError(Exception):
    pass


def guard_retention(sender, instance, **kwargs):
    """C13: an archived document is kept for the whole retention period (archiving settings) —
    deleting it, or the account it belongs to, is refused until then."""
    import datetime as _dt

    if instance.origin == APPLICANT_ORIGIN and not instance.file and not instance.sha256:
        return   # a failed-read stand-in holds no document
    kept_since = instance.archived_at or instance.created_at
    if kept_since is None:
        return
    years = int(ArchivePolicy.get().retention_years or 7)
    if timezone.now() < kept_since + _dt.timedelta(days=365 * years):
        raise RetentionError(
            f"Document {instance.pk} is within its {years}-year retention period and cannot be deleted.")


@handler("archive_documents")
def _job(job):
    res = run_archive(sumsub=job.params.get("sumsub", True), local=job.params.get("local", True))
    job.result = res
    job.row_count = Doc.objects.count()


def _due(now):
    from .models import ControlJob

    if now.hour < 3 or not ArchivePolicy.get().auto_archive_new:
        return False
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return not ControlJob.objects.filter(kind="archive_documents", created_at__gte=start,
                                         title="Nightly archiving").exists()


RECURRING.append(("nightly_archive", _due,
                  lambda now: enqueue("archive_documents", title="Nightly archiving", start_now=False)))
