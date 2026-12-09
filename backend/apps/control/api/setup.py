"""Master data kept in the Control Center: projects (DF-02), the developer and owner accounts of
each property (real accounts, not free text), and rent periods — collected vs distributed
(DF-09). Every change is in the audit trail (model signals, or log_update for queryset updates)."""
from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal, InvalidOperation

from django.apps import apps
from django.db import IntegrityError, transaction
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from .. import audit
from ..models import Access, Project, PropertyOwnerLink, RentPeriod
from .common import ControlView, bad, body


def _uuid(v, field="id"):
    try:
        return uuid.UUID(str(v))
    except (ValueError, TypeError):
        bad("Unknown record.", field)


def _date(v, field, required=False):
    if v in (None, ""):
        if required:
            bad("Choose a date (YYYY-MM-DD).", field)
        return None
    try:
        return dt.date.fromisoformat(str(v))
    except ValueError:
        bad("Use the date format YYYY-MM-DD.", field)


def _money(v, field, allow_none=False):
    if v in (None, ""):
        if allow_none:
            return None
        return Decimal("0")
    try:
        d = Decimal(str(v))
    except (InvalidOperation, TypeError):
        bad("Enter a number.", field)
    return d


def _property(slug_or_id):
    Property = apps.get_model("properties", "Property")
    p = Property.objects.filter(slug=str(slug_or_id)).first()
    if p is None:
        try:
            p = Property.objects.filter(pk=uuid.UUID(str(slug_or_id))).first()
        except ValueError:
            p = None
    if p is None:
        raise NotFound("Unknown property.")
    return p


def _owner_label(o) -> str:
    """How an owner is named everywhere in the Control Center: company, else contact, else e-mail."""
    if o is None:
        return ""
    user = getattr(o, "user", None)
    return (o.company_name or o.contact_name or (user.email if user else "") or str(o.pk)).strip()


class _Setup(ControlView):
    def need_edit(self):
        self.need("edit", Access.FULL)


# --------------------------------------------------------------------------- #
# Projects
# --------------------------------------------------------------------------- #
def project_json(p: Project):
    return {"id": str(p.pk), "name": p.name, "name_ar": p.name_ar, "country": p.country, "city": p.city,
            "status": p.status, "status_label": p.get_status_display(),
            "total_value_usd": str(p.total_value_usd) if p.total_value_usd is not None else None,
            "start_date": p.start_date, "expected_completion": p.expected_completion,
            "completion_percent": p.completion_percent, "notes": p.notes, "is_test": p.is_test,
            "developer": str(p.developer_id) if p.developer_id else None,
            "developer_brand": str(p.developer_brand_id) if p.developer_brand_id else None,
            "properties": [{"id": str(x.pk), "slug": x.slug, "name": x.name, "name_ar": x.name_ar or ""}
                           for x in p.properties.all()]}


def _apply_project(p: Project, data: dict, creating: bool):
    if creating or "name" in data:
        name = str(data.get("name") or "").strip()
        if not name:
            bad("Name the project.", "name")
        p.name = name[:160]
    for f, n in (("name_ar", 160), ("country", 80), ("city", 80), ("notes", 4000)):
        if f in data:
            setattr(p, f, str(data[f] or "").strip()[:n])
    if "status" in data:
        if data["status"] not in Project.Status.values:
            bad("Unknown status.", "status")
        p.status = data["status"]
    if "total_value_usd" in data:
        v = _money(data["total_value_usd"], "total_value_usd", allow_none=True)
        if v is not None and v < 0:
            bad("The value cannot be negative.", "total_value_usd")
        p.total_value_usd = v
    for f in ("start_date", "expected_completion"):
        if f in data:
            setattr(p, f, _date(data[f], f))
    if "completion_percent" in data:
        try:
            pct = int(data["completion_percent"])
        except (TypeError, ValueError):
            bad("Enter a percentage from 0 to 100.", "completion_percent")
        if not 0 <= pct <= 100:
            bad("Enter a percentage from 0 to 100.", "completion_percent")
        p.completion_percent = pct
    fill = None
    if "developer" in data:
        Dev = apps.get_model("developer", "DeveloperProfile")
        if data["developer"]:
            dev = Dev.objects.filter(pk=_uuid(data["developer"], "developer")).first()
            if dev is None:
                bad("Unknown developer account.", "developer")
            if not creating:
                other = p.properties.exclude(developer_account__isnull=True).exclude(developer_account=dev)
                if other.exists():
                    bad("Some of its properties are linked to another developer account: "
                        + ", ".join(other.values_list("name", flat=True)[:5])
                        + ". Change them first, or choose that developer.", "developer")
                fill = dev
            p.developer = dev
        else:
            p.developer = None
    if "is_test" in data:
        p.is_test = bool(data["is_test"])
    with transaction.atomic():
        p.save()
        if fill is not None:
            # its properties with no developer account take the project's developer
            Prop = apps.get_model("properties", "Property")
            for pk in list(Prop.objects.filter(project=p, developer_account__isnull=True).values_list("pk", flat=True)):
                Prop.objects.filter(pk=pk).update(developer_account_id=fill.pk)
                audit.log_update(Prop, pk, {"developer_account_id": ("", str(fill.pk))},
                                 note="Took the developer of its project in the Control Center")
    return p


class ProjectListView(_Setup):
    def get(self, request):
        return Response([project_json(p) for p in Project.objects.prefetch_related("properties")])

    def post(self, request):
        self.need_edit()
        p = _apply_project(Project(), body(request), creating=True)
        return Response(project_json(p), status=201)


class ProjectDetailView(_Setup):
    def get_project(self, pk):
        p = Project.objects.filter(pk=_uuid(pk)).first()
        if p is None:
            raise NotFound()
        return p

    def get(self, request, pk):
        return Response(project_json(self.get_project(pk)))

    def patch(self, request, pk):
        self.need_edit()
        return Response(project_json(_apply_project(self.get_project(pk), body(request), creating=False)))

    def delete(self, request, pk):
        self.need_edit()
        p = self.get_project(pk)
        if p.properties.exists():
            bad("Move its properties to another project first.", "properties")
        p.delete()
        return Response(status=204)


# --------------------------------------------------------------------------- #
# Property → project / developer account / owner accounts
# --------------------------------------------------------------------------- #
class PropertyLinksView(_Setup):
    def get(self, request, slug):
        prop = _property(slug)
        return Response({
            "property": {"id": str(prop.pk), "slug": prop.slug, "name": prop.name},
            "project": str(prop.project_id) if prop.project_id else None,
            "developer_account": str(prop.developer_account_id) if prop.developer_account_id else None,
            "owners": [{"id": str(l.pk), "owner": str(l.owner_id), "owner_name": _owner_label(l.owner), "share_percent": str(l.share_percent),
                        "role": l.role, "since": l.since} for l in prop.owner_links.select_related("owner", "owner__user")],
        })

    def patch(self, request, slug):
        self.need_edit()
        prop = _property(slug)
        data = body(request)
        changes = {}
        if "project" in data:
            new = None
            if data["project"]:
                new = Project.objects.filter(pk=_uuid(data["project"], "project")).first()
                if new is None:
                    bad("Unknown project.", "project")
            changes["project_id"] = (str(prop.project_id or ""), str(new.pk) if new else "")
            prop.project_id = new.pk if new else None
        if "developer_account" in data:
            Dev = apps.get_model("developer", "DeveloperProfile")
            new = None
            if data["developer_account"]:
                new = Dev.objects.filter(pk=_uuid(data["developer_account"], "developer_account")).first()
                if new is None:
                    bad("Unknown developer account.", "developer_account")
            changes["developer_account_id"] = (str(prop.developer_account_id or ""), str(new.pk) if new else "")
            prop.developer_account_id = new.pk if new else None
        # A property's developer account is its project's developer: an empty one takes the project's
        # developer; two different developers for one property are refused.
        proj_dev = (Project.objects.filter(pk=prop.project_id).values_list("developer_id", flat=True).first()
                    if prop.project_id else None)
        if proj_dev:
            if prop.developer_account_id is None and "developer_account" not in data:
                changes["developer_account_id"] = ("", str(proj_dev))
                prop.developer_account_id = proj_dev
            elif prop.developer_account_id != proj_dev:
                bad("A property in a project is linked to that project's developer account. Choose the "
                    "project's developer, or move the property to one of this developer's projects.",
                    "developer_account")
        if changes:
            # A targeted update (a full save would re-run the listing's publishing hooks).
            type(prop).objects.filter(pk=prop.pk).update(project_id=prop.project_id,
                                                         developer_account_id=prop.developer_account_id)
            audit.log_update(type(prop), prop.pk, changes, note="Linked in the Control Center")
        return self.get(request, slug)


class PropertyOwnerView(_Setup):
    def post(self, request, slug):
        self.need_edit()
        prop = _property(slug)
        data = body(request)
        Owner = apps.get_model("owner", "OwnerProfile")
        owner = Owner.objects.filter(pk=_uuid(data.get("owner"), "owner")).first()
        if owner is None:
            bad("Unknown owner account.", "owner")
        share = _money(data.get("share_percent", 100), "share_percent")
        if not (0 < share <= 100):
            bad("The share is between 0 and 100 %.", "share_percent")
        others = sum((l.share_percent for l in prop.owner_links.exclude(owner=owner)), Decimal("0"))
        if others + share > 100:
            bad(f"Owners' shares would exceed 100 % (others hold {others} %).", "share_percent")
        link, _created = PropertyOwnerLink.objects.update_or_create(
            property=prop, owner=owner,
            defaults={"share_percent": share, "role": str(data.get("role") or "owner")[:40],
                      "since": _date(data.get("since"), "since")})
        return Response({"id": str(link.pk)}, status=201)

    def delete(self, request, slug):
        self.need_edit()
        prop = _property(slug)
        link = prop.owner_links.filter(pk=_uuid(request.query_params.get("link"), "link")).first()
        if link is None:
            raise NotFound()
        link.delete()
        return Response(status=204)


# --------------------------------------------------------------------------- #
# Rent periods (DF-09)
# --------------------------------------------------------------------------- #
def rent_json(r: RentPeriod):
    distributed = str(r.distribution.pool_amount_usd) if r.distribution_id else None
    return {"id": str(r.pk), "property": r.property.slug, "property_name": r.property.name,
            "period_start": r.period_start, "period_end": r.period_end, "label": r.label,
            "rent_collected_usd": str(r.rent_collected_usd), "expenses_usd": str(r.expenses_usd),
            "expected_yield_percent": str(r.expected_yield_percent) if r.expected_yield_percent is not None else None,
            "entitlement_start": r.entitlement_start, "entitlement_end": r.entitlement_end,
            "distribution": str(r.distribution_id) if r.distribution_id else None, "distributed": distributed,
            "notes": r.notes}


def _apply_rent(r: RentPeriod, data: dict, creating: bool, user):
    if creating:
        r.property = _property(data.get("property"))
        r.created_by = user
    if creating or "period_start" in data:
        r.period_start = _date(data.get("period_start"), "period_start", required=True)
    if creating or "period_end" in data:
        r.period_end = _date(data.get("period_end"), "period_end", required=True)
    if r.period_start > r.period_end:
        bad("The period starts after it ends.", "period_end")
    for f in ("rent_collected_usd", "expenses_usd"):
        if f in data or creating:
            v = _money(data.get(f), f)
            if v < 0:
                bad("Amounts cannot be negative.", f)
            setattr(r, f, v)
    if "expected_yield_percent" in data:
        r.expected_yield_percent = _money(data["expected_yield_percent"], "expected_yield_percent", allow_none=True)
    for f in ("entitlement_start", "entitlement_end"):
        if f in data:
            setattr(r, f, _date(data[f], f))
    if "label" in data:
        r.label = str(data["label"] or "")[:40]
    if "notes" in data:
        r.notes = str(data["notes"] or "")[:255]
    if "distribution" in data:
        Dist = apps.get_model("distributions", "Distribution")
        if data["distribution"]:
            d = Dist.objects.filter(pk=_uuid(data["distribution"], "distribution")).first()
            if d is None:
                bad("Unknown distribution.", "distribution")
            if d.property_id != r.property.slug:
                bad("That distribution belongs to another property.", "distribution")
            r.distribution = d
        else:
            r.distribution = None
    try:
        with transaction.atomic():
            r.save()
    except IntegrityError:
        bad("This property already has a rent period with these dates.", "period_start")
    return r


class RentPeriodListView(_Setup):
    required = ("numbers", Access.MASKED)

    def get(self, request):
        qs = RentPeriod.objects.select_related("property", "distribution")
        if request.query_params.get("property"):
            qs = qs.filter(property=_property(request.query_params["property"]))
        return Response([rent_json(r) for r in qs[:500]])

    def post(self, request):
        self.need_edit()
        self.need("numbers", Access.FULL)
        r = _apply_rent(RentPeriod(), body(request), True, request.user)
        return Response(rent_json(r), status=201)


class RentPeriodDetailView(_Setup):
    required = ("numbers", Access.MASKED)

    def get_rent(self, pk):
        r = RentPeriod.objects.select_related("property", "distribution").filter(pk=_uuid(pk)).first()
        if r is None:
            raise NotFound()
        return r

    def patch(self, request, pk):
        self.need_edit()
        self.need("numbers", Access.FULL)
        return Response(rent_json(_apply_rent(self.get_rent(pk), body(request), False, request.user)))

    def delete(self, request, pk):
        self.need_edit()
        self.need("numbers", Access.FULL)
        r = self.get_rent(pk)
        if r.distribution_id:
            bad("This period is linked to a distribution — unlink it first.", "distribution")
        r.delete()
        return Response(status=204)
