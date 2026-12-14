"""M15-C1/C2/C4 for the platform's own back office (the Django admin): the Control Center role decides what a
staff member reads there too. Bank details follow the role's bank level (full → editable, view → read-only,
masked or none → not shown), every opening of them is in the Control Center access log, and only a superuser
grants superuser status, groups or Django permissions (a superuser acts as the general manager)."""
from __future__ import annotations

from apps.control.models import Access


def level(user, capability: str) -> str:
    """The staff member's Control Center level for a capability; no Control Center role → none."""
    from apps.control.permissions import grant_for

    g = grant_for(user)
    return g.level(capability) if g else Access.NONE


def sees(user, capability: str) -> bool:
    return level(user, capability) in (Access.FULL, Access.VIEW)


def log_view(user, obj, what: str, fields=()):
    """The Control Center access log (M15-S4) records the view — not only Django's own admin history."""
    from apps.control import audit
    from apps.control.models import AuditLog

    audit.log_event(AuditLog.Action.VIEW_SENSITIVE, target=obj, actor=user,
                    meta={"what": what, "screen": "admin", "fields": list(fields)})


class BankFieldsByRole:
    """Mixin for a ModelAdmin with bank fields (`bank_fields`): shown, read-only or left out by the role's
    bank level, and the change page logged when it shows them."""

    bank_fields: tuple = ()

    def get_exclude(self, request, obj=None):
        base = list(super().get_exclude(request, obj) or ())
        if not sees(request.user, "bank"):
            base += [f for f in self.bank_fields if f not in base]
        return base

    def get_fields(self, request, obj=None):
        fields = super().get_fields(request, obj)
        if sees(request.user, "bank"):
            return fields
        return [f for f in fields if f not in self.bank_fields]

    def get_readonly_fields(self, request, obj=None):
        ro = list(super().get_readonly_fields(request, obj))
        if level(request.user, "bank") == Access.VIEW:
            ro += [f for f in self.bank_fields if f not in ro]
        return ro

    def get_search_fields(self, request):
        # typing an account number would otherwise tell which record holds it (P-05 "in search")
        fields = super().get_search_fields(request)
        if sees(request.user, "bank"):
            return fields
        return tuple(f for f in fields if f not in self.bank_fields)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        if request.method == "GET" and sees(request.user, "bank"):
            obj = self.get_object(request, object_id)
            filled = [f for f in self.bank_fields if obj is not None and getattr(obj, f, None)]
            if filled:
                log_view(request.user, obj, "bank details (admin)", filled)
        return super().change_view(request, object_id, form_url, extra_context)
