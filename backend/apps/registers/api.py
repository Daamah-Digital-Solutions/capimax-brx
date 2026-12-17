"""
The registers' API (/api/control/registers/): what the four new Control Center sections do beyond
their lists (which are datasets — /datasets/<key>/…). Every view checks the role's register matrix
(view · preview · download · edit · approve, per section); every change is in the audit trail
(model signals), and opening a document or the secrets fields of an asset is logged as access.
"""
from __future__ import annotations

import datetime as dt
import io
import mimetypes
import os
import zipfile

from django.contrib.auth import get_user_model
from django.db import models as djm
from django.db import transaction
from django.http import FileResponse, HttpResponse
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from apps.control import audit
from apps.control.api.common import ControlView, bad, body
from apps.control.models import AuditLog, StaffRole
from apps.control.permissions import mask_text

from . import access, labels
from . import services as S
from .models import (ApprovalRule, AssetEvent, DocType, Expense, ExpensePayment, Option, Provider, ProviderFee,
                     ProviderService, RecurringExpense, RegisterAlert, RegisterDocument, RegisterSettings, RightRecord,
                     ServiceRate, TechAsset)

User = get_user_model()


# --------------------------------------------------------------------------- #
# Plumbing
# --------------------------------------------------------------------------- #
class RegView(ControlView):
    def reg(self, section, action="view"):
        if not self.grant.reg(section, action):
            names = access.ACTION_NAMES[action]
            sec = access.SECTION_NAMES[section]
            raise PermissionDenied(f"Your role has no '{names[0]}' permission in {sec[0]}.")

    def is_gm(self):
        return self.request.user.is_superuser or self.grant.role_code == "general_manager"

    def staff(self, u):
        if u is None:
            return None
        raw = self.grant.column_mode("personal") == "raw"
        return {"id": str(u.pk), "email": u.email if raw else mask_text(u.email)}


def _get(model, pk, qs=None):
    import uuid

    try:
        key = uuid.UUID(str(pk))
    except (TypeError, ValueError):
        raise NotFound()
    obj = (qs if qs is not None else model.objects).filter(pk=key).first()
    if obj is None:
        raise NotFound()
    return obj


def _val(v):
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    if v is None or isinstance(v, (bool, int, float, str, list, dict)):
        return v
    return str(v)


def as_json(view, obj, skip=()):
    """Every field of a record: values as text, a link as its id plus a readable label, people by e-mail
    (masked unless the role sees personal data), many-to-many as lists of ids."""
    out = {"id": str(obj.pk)}
    for f in obj._meta.concrete_fields:
        if f.name in skip or f.name == "id":
            continue
        if isinstance(f, djm.ForeignKey):
            rel = getattr(obj, f.name)
            out[f.name] = str(rel.pk) if rel is not None else None
            if rel is None:
                out[f"{f.name}_label"] = ""
            elif isinstance(rel, User):
                out[f"{f.name}_label"] = (view.staff(rel) or {}).get("email", "")
            elif isinstance(rel, Option):
                out[f"{f.name}_label"] = rel.name_en
                out[f"{f.name}_label_ar"] = rel.name_ar or rel.name_en
            elif isinstance(rel, Expense):
                out[f"{f.name}_label"] = rel.number
            else:
                out[f"{f.name}_label"] = getattr(rel, "name", None) or getattr(rel, "title", None) or str(rel)
                if getattr(rel, "name_ar", None) is not None:
                    out[f"{f.name}_label_ar"] = rel.name_ar or out[f"{f.name}_label"]
        elif isinstance(f, djm.FileField):
            continue
        else:
            out[f.name] = _val(getattr(obj, f.attname))
    for f in obj._meta.many_to_many:
        if f.name not in skip:
            out[f.name] = [str(x.pk) for x in getattr(obj, f.name).all()]
    ref = _ref(obj)
    if ref:
        out["ref"] = ref
    return out


def _ref(obj):
    from apps.control import refs

    try:
        return refs.ref(obj)
    except Exception:  # noqa: BLE001
        return ""


# --------------------------------------------------------------------------- #
# Meta — everything the screens need to draw their forms
# --------------------------------------------------------------------------- #
class MetaView(RegView):
    def get(self, request):
        g = self.grant
        if not any(g.reg(s, "view") for s in access.SECTIONS):
            raise PermissionDenied("Your role has no access to the registers.")
        opts = {}
        for o in Option.objects.all().order_by("kind", "sort", "name_en"):
            opts.setdefault(o.kind, []).append({"id": str(o.pk), "code": o.code, "name_en": o.name_en,
                                                "name_ar": o.name_ar or o.name_en, "is_active": o.is_active})
        providers = [{"id": str(p.pk), "name": p.name, "name_ar": p.name_ar or p.name, "integration": p.integration,
                      "is_active": p.is_active,
                      "services": [{"id": str(s.pk), "name": s.name, "name_ar": s.name_ar or s.name, "basis": s.basis,
                                    "is_active": s.is_active} for s in p.services.all()]}
                     for p in Provider.objects.prefetch_related("services").order_by("name")]
        can_pick_staff = any(g.reg(s, "edit") or g.reg(s, "approve") for s in access.SECTIONS)
        staff = ([self.staff(u) for u in User.objects.filter(is_staff=True, is_active=True).order_by("email")]
                 if can_pick_staff else [])
        rs = RegisterSettings.get()
        return Response({
            "matrix": {s: [a for a in access.ACTIONS if g.reg(s, a)] for s in access.SECTIONS},
            "sections": {s: {"en": v[0], "ar": v[1]} for s, v in access.SECTION_NAMES.items()},
            "actions": {a: {"en": v[0], "ar": v[1]} for a, v in access.ACTION_NAMES.items()},
            "labels": {k: {c: {"en": v[0], "ar": v[1]} for c, v in table.items()} for k, table in labels.ALL.items()},
            "options": opts, "providers": providers, "staff": staff,
            "accounts": [{"id": str(a.pk), "label": a.label} for a in _bank_accounts()] if g.reg("expenses", "edit") else [],
            "assets": [{"id": str(a.pk), "name": a.name, "name_ar": a.name_ar or a.name}
                       for a in TechAsset.objects.order_by("name")] if g.reg("assets", "view") or g.reg("rights", "view") else [],
            "properties": _properties() if g.reg("expenses", "view") else [],
            "projects": _projects() if g.reg("expenses", "view") else [],
            "alert_days": rs.alert_days or RegisterSettings.DEFAULT_ALERT_DAYS,
            "upload": {"max_mb": S.MAX_BYTES // (1024 * 1024), "extensions": sorted(S.ALLOWED)},
            "import_columns": list(S.IMPORT_COLUMNS),
            "is_gm": self.is_gm(),
        })


def _properties():
    from apps.properties.models import Property

    return [{"id": p.slug, "name": p.name, "name_ar": p.name_ar or p.name}
            for p in Property.objects.only("slug", "name", "name_ar").order_by("name")]


def _projects():
    from apps.control.models import Project

    return [{"id": str(p.pk), "name": p.name, "name_ar": p.name_ar or p.name} for p in Project.objects.order_by("name")]


def _bank_accounts():
    from apps.control.models import PlatformBankAccount

    return PlatformBankAccount.objects.all().order_by("label")


# --------------------------------------------------------------------------- #
# Editable lists (platforms, entities, departments, categories)
# --------------------------------------------------------------------------- #
OPTION_SECTION = {"platform": None, "legal_entity": None, "department": "expenses", "expense_category": "expenses",
                  "provider_category": "fees", "asset_category": "assets"}


class OptionListView(RegView):
    def post(self, request):
        data = body(request)
        sec = OPTION_SECTION.get(str(data.get("kind")))
        self._need(sec)
        return Response(as_json(self, S.save_option(data)), status=201)

    def _need(self, sec):
        if sec is None:
            if not any(self.grant.reg(s, "edit") for s in access.SECTIONS):
                raise PermissionDenied("Your role cannot edit the registers' lists.")
        else:
            self.reg(sec, "edit")


class OptionDetailView(OptionListView):
    def patch(self, request, pk):
        o = _get(Option, pk)
        self._need(OPTION_SECTION.get(o.kind))
        return Response(as_json(self, S.save_option(body(request), o)))


# --------------------------------------------------------------------------- #
# 1 — providers, services, prices, fees
# --------------------------------------------------------------------------- #
def provider_json(view, p):
    d = as_json(view, p)
    if view.grant.column_mode("personal") != "raw":
        for f in ("contact_name", "contact_email", "contact_phone"):
            d[f] = mask_text(d.get(f))
    d["services"] = []
    for s in p.services.all().order_by("name"):
        sd = as_json(view, s, skip=("provider",))
        sd["rates"] = [as_json(view, r, skip=("service", "created_by")) for r in s.rates.order_by("-effective_from")]
        cur = s.rate_on(S.today())
        sd["current_rate"] = str(cur.pk) if cur else None
        d["services"].append(sd)
    return d


class ProviderListView(RegView):
    def post(self, request):
        self.reg("fees", "edit")
        p = S.save_provider(body(request), by=request.user)
        return Response(provider_json(self, p), status=201)


class ProviderDetailView(RegView):
    def get(self, request, pk):
        self.reg("fees")
        return Response(provider_json(self, _get(Provider, pk)))

    def patch(self, request, pk):
        self.reg("fees", "edit")
        return Response(provider_json(self, S.save_provider(body(request), _get(Provider, pk), by=request.user)))


class ServiceCreateView(RegView):
    def post(self, request, pk):
        self.reg("fees", "edit")
        p = _get(Provider, pk)
        S.save_service(body(request), p)
        return Response(provider_json(self, p), status=201)


class ServiceDetailView(RegView):
    def patch(self, request, pk):
        self.reg("fees", "edit")
        s = _get(ProviderService, pk)
        S.save_service(body(request), s.provider, s)
        return Response(provider_json(self, s.provider))


class RateCreateView(RegView):
    def post(self, request, pk):
        self.reg("fees", "edit")
        s = _get(ProviderService, pk)
        S.add_rate(body(request), s, by=request.user)
        return Response(provider_json(self, s.provider), status=201)


class RateDetailView(RegView):
    def delete(self, request, pk):
        self.reg("fees", "edit")
        r = _get(ServiceRate, pk)
        if ProviderFee.objects.filter(service=r.service, occurred_on__gte=r.effective_from).exists() and \
                r.effective_from <= S.today():
            bad("This price is in force for recorded fees — add a new price with a later date instead.")
        prov = r.service.provider
        r.delete()
        return Response(provider_json(self, prov))


class UsageEstimateView(RegView):
    def get(self, request, pk):
        self.reg("fees")
        s = _get(ProviderService, pk)
        q = request.query_params
        start, end = S.date(q, "from", required=True), S.date(q, "to", required=True)
        if end < start:
            bad("The end of the period is before its start.", "to")
        return Response(S.estimate_usage(s, start, end))


def fee_json(view, f):
    d = as_json(view, f)
    d["documents"] = docs_json(view, "fee", f.pk)
    if f.reverses_id:
        d["reverses_ref"] = _ref(f.reverses)
    d["reversed_by"] = [{"id": str(x.pk), "ref": _ref(x), "total": str(x.total), "kind": x.kind}
                        for x in ProviderFee.objects.filter(reverses=f)]
    if view.grant.column_mode("personal") != "raw":
        d["investor_label"] = mask_text(d.get("investor_label"))
    return d


class FeeListView(RegView):
    def post(self, request):
        self.reg("fees", "edit")
        f = S.save_fee(body(request), by=request.user)
        return Response(fee_json(self, f), status=201)


class FeeDetailView(RegView):
    def get(self, request, pk):
        self.reg("fees")
        return Response(fee_json(self, _get(ProviderFee, pk)))

    def patch(self, request, pk):
        self.reg("fees", "edit")
        f = _get(ProviderFee, pk)
        if f.origin == ProviderFee.Origin.AUTO:
            allowed = {"invoice_no", "invoice_date", "due_date", "paid_date", "payment_status", "payment_reference",
                       "platform", "legal_entity", "notes", "borne_by"}
            extra = set(body(request)) - allowed
            if extra:
                bad("A fee read from the gateway keeps its amounts; record a refund or a reversal instead.")
        return Response(fee_json(self, S.save_fee(body(request), f, by=request.user)))


class FeeBookExpenseView(RegView):
    def post(self, request, pk):
        self.reg("fees", "edit")
        self.reg("expenses", "edit")
        f = _get(ProviderFee, pk)
        S.fee_as_expense(f, request.user)
        f.refresh_from_db()
        return Response(fee_json(self, f))


class FeeImportView(RegView):
    def post(self, request):
        self.reg("fees", "edit")
        up = request.FILES.get("file")
        if up is None:
            bad("Choose a CSV file.", "file")
        if up.size > 5 * 1024 * 1024:
            bad("The file is larger than 5 MB.", "file")
        res = S.import_fees(up.read(), request.user, dry_run=S.bool_of(request.data, "dry_run"))
        return Response(res)


class FeeImportTemplateView(RegView):
    def get(self, request):
        self.reg("fees")
        resp = HttpResponse(S.import_template(), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="provider-fees-template.csv"'
        return resp


class FeeGatewayImportView(RegView):
    def post(self, request):
        self.reg("fees", "edit")
        data = body(request)
        return Response(S.import_from_gateways(by=request.user, since=S.date(data, "since")))


# --------------------------------------------------------------------------- #
# 2 — technical assets
# --------------------------------------------------------------------------- #
SECRET_FIELDS = ("secrets_location", "secrets_access")


def asset_json(view, a, reveal=False):
    d = as_json(view, a)
    d["renewal_state"] = S.renewal_state(a)
    m = S.monthly_cost_usd(a)
    d["monthly_usd"] = str(m) if m is not None else None
    d["events"] = [as_json(view, e, skip=("asset",)) for e in a.events.select_related("expense", "responsible", "created_by")
                   .order_by("-happened_on", "-created_at")]
    d["documents"] = docs_json(view, "asset", a.pk)
    d["rights"] = [{"id": str(r.pk), "title": r.title, "title_ar": r.title_ar, "status": r.status,
                    "right_type": r.right_type} for r in RightRecord.objects.filter(asset=a)]
    d["alerts"] = [as_json(view, x) for x in RegisterAlert.objects.filter(record_type="asset", record_id=str(a.pk),
                                                                          status="open").order_by("due_on")]
    d["secrets_shown"] = bool(reveal)
    if not reveal:
        for f in SECRET_FIELDS:
            d[f] = "••••" if d.get(f) else ""
    return d


class AssetListView(RegView):
    def post(self, request):
        self.reg("assets", "edit")
        a = S.save_asset(body(request), by=request.user)
        return Response(asset_json(self, a, reveal=True), status=201)


class AssetDetailView(RegView):
    def get(self, request, pk):
        self.reg("assets")
        a = _get(TechAsset, pk)
        reveal = request.query_params.get("reveal") in ("1", "true")
        if reveal:
            # where the secrets are kept is itself sensitive: shown on request to the roles that edit assets, logged
            self.reg("assets", "edit")
            audit.log_event(AuditLog.Action.VIEW_SENSITIVE, target=a, actor=request.user,
                            meta={"fields": list(SECRET_FIELDS)})
        return Response(asset_json(self, a, reveal=reveal))

    def patch(self, request, pk):
        self.reg("assets", "edit")
        data = body(request)
        a = _get(TechAsset, pk)
        if any(data.get(f) == "••••" for f in SECRET_FIELDS):
            data = {k: v for k, v in data.items() if not (k in SECRET_FIELDS and v == "••••")}
        return Response(asset_json(self, S.save_asset(data, a, by=request.user), reveal=True))


class AssetEventView(RegView):
    def post(self, request, pk):
        self.reg("assets", "edit")
        a = _get(TechAsset, pk)
        data = body(request)
        if S.bool_of(data, "book_expense"):
            self.reg("expenses", "edit")
        S.add_event(a, data, request.user)
        a.refresh_from_db()
        return Response(asset_json(self, a), status=201)


class CommitmentsView(RegView):
    def get(self, request):
        self.reg("assets")
        return Response(S.commitments())


# --------------------------------------------------------------------------- #
# 3 — expenses
# --------------------------------------------------------------------------- #
def expense_json(view, e):
    d = as_json(view, e)
    d["property"] = e.property.slug if e.property_id else None   # the form picks a property by its slug
    d["remaining"] = str(e.remaining)
    d["allocations"] = [{"platform": str(a.platform_id) if a.platform_id else None,
                         "platform_label": a.platform.name_en if a.platform_id else "",
                         "platform_label_ar": (a.platform.name_ar or a.platform.name_en) if a.platform_id else "",
                         "legal_entity": str(a.legal_entity_id) if a.legal_entity_id else None,
                         "legal_entity_label": a.legal_entity.name_en if a.legal_entity_id else "",
                         "legal_entity_label_ar": (a.legal_entity.name_ar or a.legal_entity.name_en) if a.legal_entity_id else "",
                         "percent": str(a.percent), "amount": str(a.amount)}
                        for a in e.allocations.select_related("platform", "legal_entity").order_by("-percent")]
    d["payments"] = [as_json(view, p, skip=("expense",)) for p in e.payments.select_related("account", "recorded_by")
                     .order_by("paid_on", "created_at")]
    if view.grant.column_mode("bank") != "raw":
        for p in d["payments"]:
            p["reference"] = mask_text(p.get("reference"))
    d["decisions"] = [as_json(view, x, skip=("expense",)) for x in e.decisions.select_related("by").order_by("at")]
    d["corrections"] = [as_json(view, x, skip=("expense",)) for x in e.corrections.select_related("by").order_by("at")]
    d["documents"] = docs_json(view, "expense", e.pk)
    d["fees"] = [{"id": str(f.pk), "ref": _ref(f), "provider": f.provider.name, "total": str(f.total),
                  "currency": f.currency, "occurred_on": f.occurred_on.isoformat()}
                 for f in ProviderFee.objects.filter(expense=e).select_related("provider")]
    d["asset_events"] = [{"id": str(x.asset_id), "asset": x.asset.name, "kind": x.kind,
                          "happened_on": x.happened_on.isoformat()}
                         for x in AssetEvent.objects.filter(expense=e).select_related("asset")]
    ok, why = S.can_approve(e, view.request.user, view.grant) if e.status == Expense.Status.IN_REVIEW else (False, "")
    if why and view.lang() == "ar":
        from apps.control.messages_ar import translate

        why = translate(why)
    d["can_approve"], d["approve_blocked"] = ok, why
    rule = S.rule_for(e.total_usd) if e.total_usd is not None else None
    d["approval_rule"] = ({"roles": [r.name_en for r in rule.roles.all()],
                           "roles_ar": [r.name_ar for r in rule.roles.all()], "separate_maker": rule.separate_maker}
                          if rule else None)
    return d


class ExpenseListView(RegView):
    def post(self, request):
        self.reg("expenses", "edit")
        e = S.create_expense(body(request), request.user)
        if S.bool_of(body(request), "submit"):
            S.submit_expense(e, request.user)
        return Response(expense_json(self, e), status=201)


class ExpenseDetailView(RegView):
    def get(self, request, pk):
        self.reg("expenses")
        return Response(expense_json(self, _get(Expense, pk)))

    def patch(self, request, pk):
        self.reg("expenses", "edit")
        e = _get(Expense, pk)
        data = body(request)
        S.update_expense(e, data, request.user, reason=str(data.get("reason") or ""))
        e.refresh_from_db()
        return Response(expense_json(self, e))


class ExpenseActionView(RegView):
    def post(self, request, pk, action):
        e = _get(Expense, pk)
        data = body(request)
        note = str(data.get("note") or data.get("reason") or "")
        if action == "submit":
            self.reg("expenses", "edit")
            S.submit_expense(e, request.user)
        elif action == "approve":
            self.reg("expenses", "approve")
            S.approve_expense(e, request.user, self.grant, note)
        elif action == "reject":
            self.reg("expenses", "approve")
            S.reject_expense(e, request.user, self.grant, note)
        elif action == "return":
            self.reg("expenses", "approve")
            S.return_expense(e, request.user, self.grant, note)
        elif action == "cancel":
            # a draft is withdrawn by whoever enters expenses; an approved one only by an approver
            self.reg("expenses", "edit" if e.status in (Expense.Status.DRAFT, Expense.Status.IN_REVIEW) else "approve")
            S.cancel_expense(e, request.user, self.grant, note)
        else:
            raise NotFound()
        e.refresh_from_db()
        return Response(expense_json(self, e))


class ExpensePaymentView(RegView):
    def post(self, request, pk):
        self.reg("expenses", "edit")
        e = _get(Expense, pk)
        S.record_payment(e, body(request), request.user)
        e.refresh_from_db()
        return Response(expense_json(self, e), status=201)


class ExpensePaymentReverseView(RegView):
    def post(self, request, pk, pid):
        self.reg("expenses", "approve")
        e = _get(Expense, pk)
        S.reverse_payment(e, pid, request.user, self.grant, str(body(request).get("reason") or ""))
        e.refresh_from_db()
        return Response(expense_json(self, e))


class RecurringListView(RegView):
    def get(self, request):
        self.reg("expenses")
        return Response([as_json(self, r) for r in RecurringExpense.objects.select_related(
            "category", "provider", "platform", "legal_entity", "department", "created_by").order_by("next_date")])

    def post(self, request):
        self.reg("expenses", "edit")
        return Response(as_json(self, S.save_recurring(body(request), by=request.user)), status=201)


class RecurringDetailView(RegView):
    def patch(self, request, pk):
        self.reg("expenses", "edit")
        r = _get(RecurringExpense, pk)
        return Response(as_json(self, S.save_recurring(body(request), r, by=request.user)))


class RecurringRunView(RegView):
    def post(self, request):
        self.reg("expenses", "edit")
        return Response({"created": S.generate_recurring(by=request.user)})


def rule_json(r):
    return {"id": str(r.pk), "min_usd": str(r.min_usd), "max_usd": str(r.max_usd) if r.max_usd is not None else None,
            "roles": [x.code for x in r.roles.all()], "role_names": [x.name_en for x in r.roles.all()],
            "role_names_ar": [x.name_ar for x in r.roles.all()], "separate_maker": r.separate_maker, "note": r.note}


def _save_rule(data, r=None):
    from decimal import Decimal

    lo = S.money(data, "min_usd") or Decimal("0")
    hi = S.money(data, "max_usd")
    if lo < 0:
        bad("The lower limit cannot be negative.", "min_usd")
    if hi is not None and hi < lo:
        bad("The upper limit is below the lower limit.", "max_usd")
    codes = data.get("roles") or []
    roles = list(StaffRole.objects.filter(code__in=codes))
    if not roles or len(roles) != len(set(codes)):
        bad("Choose the roles that approve this range.", "roles")
    clash = ApprovalRule.objects.exclude(pk=getattr(r, "pk", None))
    for o in clash:
        o_hi = o.max_usd if o.max_usd is not None else Decimal("1e18")
        n_hi = hi if hi is not None else Decimal("1e18")
        if lo <= o_hi and o.min_usd <= n_hi:
            bad("This range overlaps another rule — each amount has one rule.", "min_usd")
    with transaction.atomic():
        r = r or ApprovalRule()
        r.min_usd, r.max_usd, r.separate_maker = lo, hi, S.bool_of(data, "separate_maker", True)
        r.note = S.text(data, "note", 255)
        r.save()
        r.roles.set(roles)
    return r


class ApprovalRuleListView(RegView):
    def get(self, request):
        self.reg("expenses")
        return Response([rule_json(r) for r in ApprovalRule.objects.prefetch_related("roles").order_by("min_usd")])

    def post(self, request):
        if not self.is_gm():
            raise PermissionDenied("Only the general manager sets the approval limits.")
        return Response(rule_json(_save_rule(body(request))), status=201)


class ApprovalRuleDetailView(RegView):
    def patch(self, request, pk):
        if not self.is_gm():
            raise PermissionDenied("Only the general manager sets the approval limits.")
        return Response(rule_json(_save_rule(body(request), _get(ApprovalRule, pk))))

    def delete(self, request, pk):
        if not self.is_gm():
            raise PermissionDenied("Only the general manager sets the approval limits.")
        _get(ApprovalRule, pk).delete()
        return Response(status=204)


# --------------------------------------------------------------------------- #
# 4 — rights
# --------------------------------------------------------------------------- #
def right_json(view, r):
    d = as_json(view, r)
    d["completeness"] = S.completeness(r)
    d["documents"] = docs_json(view, "right", r.pk)
    if r.asset_id:
        d["asset_documents"] = docs_json(view, "asset", r.asset_id)
    return d


class RightListView(RegView):
    def post(self, request):
        self.reg("rights", "edit")
        r = S.save_right(body(request), by=request.user)
        return Response(right_json(self, r), status=201)


class RightDetailView(RegView):
    def get(self, request, pk):
        self.reg("rights")
        return Response(right_json(self, _get(RightRecord, pk)))

    def patch(self, request, pk):
        self.reg("rights", "edit")
        return Response(right_json(self, S.save_right(body(request), _get(RightRecord, pk), by=request.user)))


class RightActionView(RegView):
    def post(self, request, pk, action):
        r = _get(RightRecord, pk)
        data = body(request)
        if action == "submit":
            self.reg("rights", "edit")
            S.submit_right(r, request.user)
        elif action in ("approve", "return"):
            self.reg("rights", "approve")
            S.review_right(r, request.user, self.grant, action == "approve", str(data.get("note") or ""))
        else:
            raise NotFound()
        r.refresh_from_db()
        return Response(right_json(self, r))


class RightsStatementView(RegView):
    """The statement of platforms, assets, holders and documents (JSON; the PDF / Excel come from the
    reports library)."""

    def get(self, request):
        self.reg("rights")
        rows = []
        for r in RightRecord.objects.select_related("asset", "provider").prefetch_related("platforms").order_by("title"):
            c = S.completeness(r)
            rows.append({"id": str(r.pk), "ref": _ref(r), "title": r.title, "title_ar": r.title_ar,
                         "subject": r.subject, "right_type": r.right_type, "legal_holder": r.legal_holder,
                         "asset": r.asset.name if r.asset_id else "", "status": r.status,
                         "platforms": [p.name_en for p in r.platforms.all()],
                         "expires_on": _val(r.expires_on), "completeness": c["state"],
                         "documents": S.documents_of("right", r.pk, current_only=True).count()})
        return Response(rows)


class DocumentPackView(RegView):
    """A pack of the current documents of the chosen rights records (and of their assets), as a ZIP —
    only with the download right, and logged per document."""

    def post(self, request):
        self.reg("rights", "download")
        ids = body(request).get("ids") or []
        if not isinstance(ids, list) or not ids or len(ids) > 200:
            bad("Choose the records to include (up to 200).", "ids")
        rights = [_get(RightRecord, i) for i in ids]
        approved_only = S.bool_of(body(request), "approved_only", False)
        buf = io.BytesIO()
        n = 0
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            index = ["record,document,type,version,status,file"]
            for r in rights:
                docs = list(S.documents_of("right", r.pk, current_only=True))
                if r.asset_id and self.grant.reg("assets", "download"):
                    docs += list(S.documents_of("asset", r.asset_id, current_only=True))
                folder = _safe(f"{_ref(r) or r.pk} {r.title}")[:80]
                for d in docs:
                    if approved_only and d.status != RegisterDocument.Status.APPROVED:
                        continue
                    if not d.file or not os.path.exists(d.file.path):
                        continue
                    name = f"{folder}/{_safe(d.doc_type)}-v{d.version}-{_safe(d.file_name)}"
                    z.write(d.file.path, name)
                    index.append(",".join(_csv(x) for x in (r.title, d.title, d.doc_type, d.version, d.status, name)))
                    audit.log_event(AuditLog.Action.DOWNLOAD_DOCUMENT, target=d, actor=request.user,
                                    meta={"pack": True, "record": str(r.pk)})
                    n += 1
            z.writestr("index.csv", "\n".join(index))
        if n == 0:
            bad("None of the chosen records has a document to include.")
        resp = HttpResponse(buf.getvalue(), content_type="application/zip")
        resp["Content-Disposition"] = f'attachment; filename="rights-documents-{S.today().isoformat()}.zip"'
        resp["Cache-Control"] = "no-store"
        return resp


def _safe(s):
    import re

    return re.sub(r"[^\w.\- ]+", "_", str(s or ""), flags=re.UNICODE).strip() or "file"


def _csv(v):
    s = str(v if v is not None else "")
    if s[:1] in ("=", "+", "-", "@"):
        s = "'" + s
    return '"' + s.replace('"', '""') + '"'


# --------------------------------------------------------------------------- #
# Documents
# --------------------------------------------------------------------------- #
def doc_json(view, d, linked=False):
    out = as_json(view, d, skip=("scan_detail",))
    out["linked"] = linked
    out["versions"] = []
    prev = d.supersedes
    while prev is not None:
        out["versions"].append({"id": str(prev.pk), "version": prev.version, "status": prev.status,
                                "file_name": prev.file_name, "uploaded_at": _val(prev.uploaded_at),
                                "approved_at": _val(prev.approved_at),
                                "uploaded_by_label": (view.staff(prev.uploaded_by) or {}).get("email", "")})
        prev = prev.supersedes
    out["links"] = [{"record_type": x.record_type, "record_id": x.record_id} for x in d.links.all()]
    return out


def docs_json(view, record_type, record_id):
    sec = S.SECTION_OF[record_type]
    if not view.grant.reg(sec, "view"):
        return {"items": [], "withdrawn": 0}
    own = list(RegisterDocument.objects.filter(record_type=record_type, record_id=str(record_id), is_current=True)
               .select_related("uploaded_by", "approved_by", "supersedes").order_by("doc_type", "-uploaded_at"))
    linked = list(RegisterDocument.objects.filter(links__record_type=record_type, links__record_id=str(record_id),
                                                  is_current=True).select_related("uploaded_by", "approved_by"))
    withdrawn = RegisterDocument.objects.filter(record_type=record_type, record_id=str(record_id),
                                                status=RegisterDocument.Status.WITHDRAWN).count()
    out = [doc_json(view, d) for d in own] + [doc_json(view, d, linked=True) for d in linked]
    return {"items": out, "withdrawn": withdrawn}


def _doc_section(view, d, action):
    view.reg(S.SECTION_OF[d.record_type], action)


class DocumentListView(RegView):
    def get(self, request):
        rt, rid = request.query_params.get("record_type"), request.query_params.get("record_id")
        if rt not in S.SECTION_OF:
            bad("Unknown kind of record.", "record_type")
        self.reg(S.SECTION_OF[rt])
        res = docs_json(self, rt, rid)
        if request.query_params.get("all") in ("1", "true"):
            res["history"] = [doc_json(self, d) for d in RegisterDocument.objects.filter(
                record_type=rt, record_id=str(rid), is_current=False).order_by("-uploaded_at")]
        return Response(res)

    def post(self, request):
        data = request.data
        rt = data.get("record_type")
        if rt not in S.SECTION_OF:
            bad("Unknown kind of record.", "record_type")
        self.reg(S.SECTION_OF[rt], "edit")
        target = S.record(S.MODEL_OF[rt], data.get("record_id"), "record_id")
        doc = S.add_document(rt, target.pk, request.FILES.get("file"), data, request.user)
        return Response(doc_json(self, doc), status=201)


class DocumentDetailView(RegView):
    def get(self, request, pk):
        d = _get(RegisterDocument, pk)
        _doc_section(self, d, "view")
        return Response(doc_json(self, d))

    def patch(self, request, pk):
        d = _get(RegisterDocument, pk)
        _doc_section(self, d, "edit")
        data = body(request)
        for f, n in (("title", 200), ("number", 120)):
            if f in data:
                setattr(d, f, S.text(data, f, n, required=(f == "title")))
        before = (d.doc_type, d.expires_on)
        for f in ("doc_date", "expires_on"):
            if f in data:
                setattr(d, f, S.date(data, f))
        if "doc_type" in data:
            d.doc_type = S.choice(data, "doc_type", DocType.choices, required=True)
        if (d.doc_type, d.expires_on) != before and d.status in ("approved", "rejected"):
            # what was reviewed is no longer what is recorded: the document is reviewed again
            d.status, d.approved_by, d.approved_at = "pending", None, None
        d.save()
        return Response(doc_json(self, d))


class DocumentActionView(RegView):
    def post(self, request, pk, action):
        d = _get(RegisterDocument, pk)
        data = body(request)
        if action in ("approve", "reject"):
            _doc_section(self, d, "approve")
            S.review_document(d, request.user, action == "approve", str(data.get("note") or ""))
        elif action == "withdraw":
            _doc_section(self, d, "edit")
            S.withdraw_document(d, request.user, str(data.get("reason") or ""))
        elif action == "link":
            _doc_section(self, d, "edit")
            rt = data.get("record_type")
            if rt not in S.SECTION_OF:
                bad("Unknown kind of record.", "record_type")
            self.reg(S.SECTION_OF[rt], "edit")
            S.link_document(d, rt, data.get("record_id"), request.user)
        else:
            raise NotFound()
        d.refresh_from_db()
        return Response(doc_json(self, d))


class DocumentFileView(RegView):
    download = False

    def get(self, request, pk):
        d = _get(RegisterDocument, pk)
        _doc_section(self, d, "download" if self.download else "preview")
        if not d.file:
            raise NotFound("The file is missing.")
        try:
            path = d.file.path
        except (NotImplementedError, ValueError):
            raise NotFound("The file is missing.")
        if not os.path.exists(path):
            raise NotFound("The file is missing.")
        audit.log_event(AuditLog.Action.DOWNLOAD_DOCUMENT if self.download else AuditLog.Action.VIEW_DOCUMENT,
                        target=d, actor=request.user,
                        meta={"record_type": d.record_type, "record_id": d.record_id, "document_type": d.doc_type,
                              "version": d.version})
        ctype = d.content_type or mimetypes.guess_type(d.file_name or path)[0] or "application/octet-stream"
        resp = FileResponse(open(path, "rb"), as_attachment=self.download, filename=d.file_name or os.path.basename(path),
                            content_type=ctype)
        resp["Cache-Control"] = "no-store"
        resp["X-Content-Type-Options"] = "nosniff"
        resp["Content-Security-Policy"] = "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; sandbox"
        return resp


# --------------------------------------------------------------------------- #
# Alerts, settings, the register matrix, the operating result
# --------------------------------------------------------------------------- #
class AlertDetailView(RegView):
    def patch(self, request, pk):
        a = _get(RegisterAlert, pk)
        sec = S.SECTION_OF.get(a.record_type)
        self.reg(sec, "edit")
        data = body(request)
        if "assignee" in data and data.get("status") in (None, ""):
            a.assignee = S.user_ref(data, "assignee")
            a.save(update_fields=["assignee"])
        else:
            S.resolve_alert(a, request.user, str(data.get("status") or ""), str(data.get("note") or ""))
        return Response(as_json(self, a))


class AlertRunView(RegView):
    def post(self, request):
        if not any(self.grant.reg(s, "edit") for s in access.SECTIONS):
            raise PermissionDenied("Your role cannot run the register checks.")
        return Response(S.daily())


def settings_json(view, rs):
    return as_json(view, rs)


class SettingsView(RegView):
    def get(self, request):
        if not any(self.grant.reg(s, "view") for s in access.SECTIONS):
            raise PermissionDenied("Your role has no access to the registers.")
        return Response(settings_json(self, RegisterSettings.get()))

    def patch(self, request):
        if not self.is_gm():
            raise PermissionDenied("Only the general manager changes the registers' settings.")
        rs = RegisterSettings.get()
        data = body(request)
        changed_def = False
        if "alert_days" in data:
            rs.alert_days = S._alert_days(data) or list(RegisterSettings.DEFAULT_ALERT_DAYS)
        if "operating_basis" in data:
            new = S.choice(data, "operating_basis", RegisterSettings.Basis.choices, required=True)
            changed_def = changed_def or new != rs.operating_basis
            rs.operating_basis = new
        for f in ("definition_en", "definition_ar"):
            if f in data:
                v = S.text(data, f, 4000, required=True)
                changed_def = changed_def or v != getattr(rs, f)
                setattr(rs, f, v)
        if changed_def:
            # a changed definition is a new proposal: it needs approving again
            rs.definition_approved_by, rs.definition_approved_at = None, None
        if S.bool_of(data, "approve_definition"):
            rs.definition_approved_by, rs.definition_approved_at = request.user, timezone.now()
        rs.updated_by = request.user
        rs.save()
        return Response(settings_json(self, rs))


class RegisterPermissionsView(RegView):
    def get(self, request):
        if not self.is_gm():
            raise PermissionDenied("Only the general manager manages the registers' permissions.")
        return Response({"sections": list(access.SECTIONS), "actions": list(access.ACTIONS),
                         "roles": [{"id": str(r.pk), "code": r.code, "name_en": r.name_en, "name_ar": r.name_ar,
                                    "matrix": access.matrix_for_role(r), "custom": bool(r.register_permissions)}
                                   for r in StaffRole.objects.all().order_by("name_en")]})

    def put(self, request):
        if not self.is_gm():
            raise PermissionDenied("Only the general manager manages the registers' permissions.")
        data = body(request)
        role = StaffRole.objects.filter(code=str(data.get("role") or "")).first()
        if role is None:
            bad("Unknown role.", "role")
        if role.code == "general_manager":
            bad("The general manager always has full access.", "role")
        m = data.get("matrix")
        if not isinstance(m, dict):
            bad("matrix must be an object.", "matrix")
        role.register_permissions = access.clean(m)
        role.save(update_fields=["register_permissions", "updated_at"])
        return Response({"code": role.code, "matrix": access.matrix_for_role(role)})


class OperatingResultView(RegView):
    def get(self, request):
        self.reg("expenses")
        self.reg("fees")                # it subtracts the provider costs
        self.need("numbers", "view", "Your role does not see figures.")
        q = request.query_params
        end = S.date(q, "to") or S.today()
        start = S.date(q, "from") or end.replace(day=1)
        if end < start:
            bad("The end of the period is before its start.", "to")
        basis = q.get("basis") or None
        if basis not in (None, "accrual", "cash"):
            bad("Choose accrual or cash.", "basis")
        return Response(S.operating_result(start, end, basis))
