"""Core Control Center endpoints: who am I, datasets (list / totals / grouping / export),
the jobs & downloads centre and the unified search."""
from __future__ import annotations

import re

import mimetypes
import os

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import FileResponse
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from .. import audit, jobs, refs
from ..datasets import all_datasets
from ..datasets import base as ds_base
from ..exports import FORMATS, ExportError, export_grant
from ..field_names import FIELD_NAMES
from ..models import CAPABILITIES, AuditLog, ControlJob
from ..permissions import grant_for
from .common import ControlView, bad, body

MODULES = (  # the 16 modules exactly as named in the approved proposal (§04), then the client's registers (M17–M20)
    ("M01", "Executive management dashboard", "لوحة الإدارة التنفيذية"),
    ("M02", "Unified search & 360° investor profile", "البحث الموحّد وملف المستثمر الشامل"),
    ("M03", "Verification & document archive", "التحقق وأرشيف المستندات"),
    ("M04", "Properties, offering & projects", "العقارات والطرح والمشاريع"),
    ("M05", "Developers & owners", "المطورون والملاك"),
    ("M06", "Brokers, referrals & commissions", "الوسطاء والإحالات والعمولات"),
    ("M07", "Secondary market", "السوق الثانوي"),
    ("M08", "Liquidity providers & liquidity market", "مزودو السيولة وسوق السيولة"),
    ("M09", "Banks, payments & financial reconciliation", "البنوك والمدفوعات والمطابقة المالية"),
    ("M10", "Client wallets", "محافظ العملاء"),
    ("M11", "Smart contracts, digital ownership & certificates", "العقود الذكية والملكية الرقمية والشهادات"),
    ("M12", "After-sales, requests & customer service", "ما بعد البيع والطلبات وخدمة العملاء"),
    ("M13", "Reports centre", "مركز التقارير"),
    ("M14", "Data quality & history", "جودة البيانات والتاريخ"),
    ("M15", "Permissions, audit & approvals", "الصلاحيات والتدقيق والاعتمادات"),
    ("M16", "Funding & acquisition pack", "حزمة التمويل والاستحواذ"),
    ("M17", "Provider fees & subscriptions", "رسوم مزودي الخدمات والاشتراكات"),
    ("M18", "Technical assets & renewals", "سجل الأصول التقنية والتجديدات"),
    ("M19", "Expenses & documents", "المصروفات ومستنداتها"),
    ("M20", "Ownership, rights & documents", "سجل الملكية والحقوق والمستندات"),
)

# Which dataset is "the" list of a model (search results and record profiles open it).
PRIMARY_DATASET = {"investments.investment": "purchases", "core.user": "investors",
                   "control.auditlog": "audit"}


def dataset_for_label(label: str):
    key = PRIMARY_DATASET.get(label)
    datasets = all_datasets()
    if key:
        return datasets[key]
    for ds in datasets.values():
        if ds.base_queryset().model._meta.label_lower == label:
            return ds
    return None


def dataset_or_404(key, grant=None):
    try:
        ds = ds_base.get(key)
    except KeyError:
        raise NotFound("Unknown dataset.")
    if not ds_base.allowed(ds, grant):
        raise PermissionDenied("Your role cannot open this list.")
    return ds


def query_params(request) -> dict:
    """A dataset query arrives as JSON (POST) — columns, filters, period, pins, sort, page."""
    p = body(request)
    allowed = ("columns", "filters", "period", "pin", "q", "sort", "page", "page_size",
               "include_test", "group_by", "measures", "ids", "where", "dq")
    return {k: p[k] for k in allowed if k in p}


class MeView(ControlView):
    def get(self, request):
        g = self.grant
        u = request.user
        return Response({
            "user": {"id": str(u.pk), "email": u.email,
                     "name": (getattr(getattr(u, "profile", None), "full_name", "") or u.email)},
            "grant": g.as_dict(), "capabilities": list(CAPABILITIES),
            "modules": [{"code": c, "en": en, "ar": ar} for c, en, ar in MODULES],
            "maker_checker": getattr(settings, "CONTROL_MAKER_CHECKER", True),
            "explorer": _explorer_base(),
            "labels": _value_labels(),
            # M15-C3: the names of the fields an audit diff or access detail names, in both languages
            "field_labels": {k: list(v) for k, v in FIELD_NAMES.items()},
        })


def _value_labels():
    """English / Arabic for stored values (statuses, methods, kinds) that a column has no labels for —
    the same words the exported files use, so the screen and the files never disagree."""
    from apps.control.datasets.helpers import AR, value_en

    from apps.control.field_names import team_names

    out = {k: [value_en(k), ar] for k, ar in AR.items()}
    for code, (en, ar) in team_names().items():
        out.setdefault(code, [en, ar])
    return out


def _explorer_base() -> str:
    """The block explorer for the network the platform runs on (contracts, transactions, wallets)."""
    try:
        from apps.chain.client import is_mainnet

        return "https://bscscan.com" if is_mainnet() else "https://testnet.bscscan.com"
    except Exception:  # the chain client is optional in some environments
        return "https://testnet.bscscan.com"


class DatasetListView(ControlView):
    def get(self, request):
        g = self.grant
        out = []
        for ds in all_datasets().values():
            if not ds_base.allowed(ds, g):
                continue
            out.append({"key": ds.key, "en": ds.en, "ar": ds.ar, "module": ds.module, "entity": ds.entity,
                        "description_en": ds.description_en, "description_ar": ds.description_ar,
                        "has_period": bool(ds.date_field),
                        "columns": len([c for c in ds.columns if g.column_mode(c.cap) != "hidden"])})
        return Response(sorted(out, key=lambda d: (d["module"], d["en"])))


class DatasetMetaView(ControlView):
    def get(self, request, key):
        return Response(dataset_or_404(key, self.grant).meta(self.grant))


class DatasetQueryView(ControlView):
    def post(self, request, key):
        ds = dataset_or_404(key, self.grant)
        try:
            return Response(ds_base.query(ds, query_params(request), self.grant))
        except (ValueError, TypeError) as e:
            bad(str(e))
        except DjangoValidationError:
            bad("A value in this link is not valid.")


class DatasetGroupView(ControlView):
    def post(self, request, key):
        # Counts and sums by group are statistics: a role with no access to figures (§08 customer
        # service) works on records one by one, it gets no breakdowns.
        if not self.grant.can("numbers"):
            raise PermissionDenied("Your role has no access to figures and statistics.")
        ds = dataset_or_404(key, self.grant)
        try:
            return Response(ds_base.group(ds, query_params(request), self.grant))
        except (ValueError, TypeError) as e:
            bad(str(e))
        except DjangoValidationError:
            bad("A value in this link is not valid.")


def job_json(job: ControlJob, lang="en"):
    # The reason in one line — the technical trace stays on the job (Django admin / logs), never on screen.
    error = (job.error or "").strip().split("\n")[0][:300] if job.status == ControlJob.Status.FAILED else ""
    if error:
        # "SomeError: reason" / "DoesNotExist: reason" → "reason" (a plain "Stopped: …" keeps its word)
        error = re.sub(r"^(?:[A-Za-z_]\w*\.)*(?:[A-Z][a-z0-9]+){2,}: ?|^[A-Za-z_]\w*(?:Error|Exception): ?", "", error)
        error = error.strip() or "The file could not be prepared."

    if error and ds_base.LANG.get() == "ar":
        from apps.control.messages_ar import translate

        error = translate(error)
    return {"id": str(job.pk), "ref": refs.ref(job), "kind": job.kind, "status": job.status, "title": job.title,
            "progress": job.progress, "file_name": job.file_name, "row_count": job.row_count,
            "has_file": bool(job.file), "error": error,
            "result": job.result,
            # a template's own settings stay on the server (its search may be someone else's personal data)
            "params": {k: v for k, v in (job.params or {}).items() if k != "template_config"},
            "requested_by": job.requested_by.email if job.requested_by_id else "",
            "created_at": job.created_at, "started_at": job.started_at, "finished_at": job.finished_at}


class DatasetExportView(ControlView):
    """Queue an export (the panel never blocks on a big file — DF-19). The file is built for the
    requester with the masking of their role (P-05) and appears in the downloads centre."""

    def post(self, request, key):
        ds = dataset_or_404(key, self.grant)
        p = body(request)
        fmt = (p.get("format") or "xlsx").lower()
        if fmt not in FORMATS:
            bad("Unknown file format.", "format")
        try:
            eg = export_grant(self.grant)
        except ExportError as e:
            raise PermissionDenied(str(e))
        if not ds_base.allowed(ds, eg):
            # M15-C1: a list that needs figures in view (the audit trail) is not built masked — refused
            # here rather than a file with no rows
            raise PermissionDenied("Your role cannot download this list.")
        lang = "ar" if str(p.get("lang", self.lang())).startswith("ar") else "en"
        title = (p.get("title") or (ds.ar if lang == "ar" else ds.en))[:200]
        query = query_params(request)
        if len(query.get("ids") or ()) > ds_base.MAX_IDS:
            # never a file that says "Selected rows: N" while holding fewer
            bad("Select at most 5,000 rows — or download all the filtered results.", "ids")
        job = jobs.enqueue("export", user=request.user, title=title,
                           params={"dataset": ds.key, "format": fmt, "lang": lang, "title": title,
                                   "query": query})
        return Response(job_json(job), status=201)


class JobListView(ControlView):
    """The downloads centre: a staff member sees their own jobs; the general manager sees all."""

    def get(self, request):
        qs = ControlJob.objects.select_related("requested_by")
        if not (request.query_params.get("all") and (request.user.is_superuser or self.grant.role_code == "general_manager")):
            qs = qs.filter(requested_by=request.user)
        if request.query_params.get("kind"):
            qs = qs.filter(kind=request.query_params["kind"])
        return Response([job_json(j) for j in qs[:200]])


class JobDetailView(ControlView):
    def get(self, request, pk):
        job = ControlJob.objects.filter(pk=pk).select_related("requested_by").first()
        if job is None or (job.requested_by_id != request.user.pk and not request.user.is_superuser):
            raise NotFound()
        return Response(job_json(job))


class JobDownloadView(ControlView):
    """Only the person who requested the file may download it, only while their role still
    allows exports, and every download is in the audit trail."""

    def get(self, request, pk):
        job = ControlJob.objects.filter(pk=pk).first()
        if job is None or job.requested_by_id != request.user.pk or not job.file:
            raise NotFound()
        try:  # every file is data: the role must still allow downloads
            mine = export_grant(grant_for(request.user))
        except ExportError as e:
            raise PermissionDenied(str(e))
        from apps.control.permissions import FILE_CATEGORIES, sees_at_least

        needed = (job.params or {}).get("_modes") or {c: "raw" for c in FILE_CATEGORIES}
        if not sees_at_least(mine, needed):
            raise PermissionDenied("This file contains data your role no longer sees — build it again.")
        path = job.file.path
        if not os.path.exists(path):
            raise NotFound("The file is no longer available.")
        audit.log_event(AuditLog.Action.EXPORT, target=job, actor=request.user,
                        meta={"download": True, "file": job.file_name, "kind": job.kind})
        ctype = mimetypes.guess_type(job.file_name or path)[0] or "application/octet-stream"
        resp = FileResponse(open(path, "rb"), as_attachment=True, filename=job.file_name or os.path.basename(path),
                            content_type=ctype)
        resp["Cache-Control"] = "no-store"
        return resp


# --------------------------------------------------------------------------- #
# Unified search
# --------------------------------------------------------------------------- #
SEARCH_DATASETS = ("investors", "properties", "purchases", "withdrawals", "deposits", "payments", "certificates",
                   "transfers", "tickets", "brokers", "developers", "owners", "lps", "partners", "projects",
                   "installment_plans", "commissions", "documents",
                   # A3: chain addresses and hashes — wallets, contracts, chain transactions and the
                   # settlement hash of market deals / LP account entries
                   "chain_txs", "contracts", "chain_wallets", "secondary_deals", "lp_deals", "lp_transactions",
                   # the registers (each shown only to a role that may open it)
                   "providers", "provider_fees", "tech_assets", "expenses", "rights", "register_documents")


def _hit(ds, row, lang, title_keys):
    title = next((str(row[k]) for k in title_keys if row.get(k)), row["_id"])
    fields = {k: v for k, v in row.items() if not k.startswith("_")}
    types, labels = {}, {}
    for k, v in fields.items():
        c = ds.col(k)
        if c is None:
            continue
        types[k] = c.type
        if c.choices and str(v) in c.choices:
            labels[k] = c.choices[str(v)]
    return {"dataset": ds.key, "entity": ds.entity, "id": row["_id"], "title": title,
            "dataset_name": ds.ar if lang == "ar" else ds.en, "module": ds.module,
            "fields": fields, "types": types, "labels": labels}


class SearchView(ControlView):
    """One box finds any record by its reference (INV-…, WD-…, CERT-…), email, name, wallet address,
    transaction hash… — only in the datasets and columns the staff member's role may see."""

    def get(self, request):
        text = (request.query_params.get("q") or "").strip()
        lang = self.lang()
        if len(text) < 2:
            return Response({"q": text, "exact": [], "results": []})
        g = self.grant
        exact = []
        found = refs.resolve(text)
        if found:
            label, qs = found
            ds = dataset_for_label(label)
            if ds is not None and ds_base.allowed(ds, g):     # M15-C1: never a hit in a list the role cannot open
                pks = list(qs.values_list("pk", flat=True)[:5])
                cols = ds_base.visible_columns(ds, g)
                base = ds.queryset(profile=True)
                if ds.row_scope is not None:    # rows the role may open (register documents / alerts)
                    base = base.filter(ds.row_scope(g))
                for obj in base.filter(pk__in=pks):
                    row = ds_base.render_row(ds, obj, cols)
                    hit = _hit(ds, row, lang, [c.key for c, _m in cols])
                    hit["ref"] = refs.ref(obj)
                    exact.append(hit)
        results = []
        datasets = all_datasets()
        for key in SEARCH_DATASETS:
            ds = datasets.get(key)
            if ds is None or not ds.search_fields:
                continue
            res = ds_base.query(ds, {"q": text, "page_size": 5, "include_test": True}, g)
            if not res["rows"]:
                continue
            results.append({"dataset": ds.key, "en": ds.en, "ar": ds.ar, "module": ds.module, "entity": ds.entity,
                            "total": res["total"],
                            "hits": [_hit(ds, r, lang, res["columns"]) for r in res["rows"]]})
        return Response({"q": text, "exact": exact, "results": results})
