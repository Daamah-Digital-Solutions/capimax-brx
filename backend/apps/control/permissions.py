"""
DF-15 / §08 — roles & the permission matrix, enforced server-side.

Seven capabilities × four access levels (full · view · masked · none), exactly the
proposal's table. The same `Grant` object decides what a staff member sees on a screen,
in search and in exports (principle P-05): datasets ask it which columns to show raw,
which to mask and which to drop.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from rest_framework.permissions import BasePermission

from .models import CAPABILITIES, Access, StaffRole, StaffRoleAssignment

LEVEL_RANK = {Access.NONE: 0, Access.MASKED: 1, Access.VIEW: 2, Access.FULL: 3}

F, V, M, N = Access.FULL, Access.VIEW, Access.MASKED, Access.NONE

# code, EN, AR, (numbers, personal, id_documents, bank, edit, approve, export)
BUILTIN_ROLES = (
    ("general_manager", "General manager", "المدير العام", (F, F, F, F, F, F, F)),
    ("executive", "Executive management", "الإدارة التنفيذية", (F, V, N, M, N, F, F)),
    ("finance", "Finance", "المالية", (F, V, N, F, F, F, F)),
    ("compliance", "Compliance & verification", "الامتثال والتحقق", (F, F, F, V, F, F, F)),
    ("operations", "Operations", "العمليات", (F, V, N, M, F, N, F)),
    ("customer_service", "Customer service", "خدمة العملاء", (N, V, N, M, F, N, N)),
    ("auditor", "Auditor", "المدقق", (F, V, V, V, N, N, F)),
    ("external_dd", "External due-diligence party", "جهة الفحص الخارجية", (M, M, N, N, N, N, M)),
)

# M15-C1: the levels that mean something for each capability — the matrix offers only these, so it says
# exactly what is enforced. Acting and approving are all-or-nothing; a file is full, masked
# (aggregated, identity hidden) or refused. Each data category reads full · view · masked · hidden.
ALLOWED_LEVELS = {
    "numbers": (F, V, M, N), "personal": (F, V, M, N), "id_documents": (F, V, M, N), "bank": (F, V, M, N),
    "edit": (F, N), "approve": (F, N), "export": (F, M, N),
}


def effective_level(capability: str, level: str) -> str:
    """A stored level as enforced: a level the capability does not offer reads as what the code does with it
    (edit / approve below full → none; export view → full)."""
    if level in ALLOWED_LEVELS.get(capability, (level,)):
        return level
    if capability == "export" and level == V:
        return F
    return N


ROLE_DESCRIPTIONS = {
    "general_manager": ("Full access to every number, record, document and action.",
                        "وصول كامل لكل رقم وسجل ومستند وإجراء."),
    "executive": ("Numbers, reports and approvals; personal data read-only, bank data masked.",
                  "الأرقام والتقارير والاعتمادات؛ البيانات الشخصية اطلاع فقط والبنكية محجوبة."),
    "finance": ("Full financial data, settlements, reconciliation and approvals.",
                "البيانات المالية الكاملة والتسويات والمطابقة والاعتمادات."),
    "compliance": ("Verification, identity documents, archive and approvals.",
                   "التحقق والمستندات التعريفية والأرشيف والاعتمادات."),
    "operations": ("Day-to-day operations and records; bank data masked.",
                   "العمليات اليومية والسجلات؛ البيانات البنكية محجوبة."),
    "customer_service": ("Investor records for service and support requests.",
                         "سجلات المستثمرين لخدمة العملاء وطلبات الدعم."),
    "auditor": ("Read-only access to numbers, records, documents and the audit trail.",
                "اطلاع فقط على الأرقام والسجلات والمستندات وسجل التدقيق."),
    "external_dd": ("Aggregated, identity-hidden figures for due diligence.",
                    "أرقام مجمّعة ومخفية الهوية لجهات الفحص."),
}


def seed_builtin_roles(apps=None):
    """Create/update the 8 built-in roles (idempotent; never overwrites a role edited later
    unless it is still exactly at its defaults — edits made in the panel are kept)."""
    Role = apps.get_model("control", "StaffRole") if apps else StaffRole
    for code, en, ar, levels in BUILTIN_ROLES:
        perms = dict(zip(CAPABILITIES, [str(x) for x in levels]))
        desc_en, desc_ar = ROLE_DESCRIPTIONS[code]
        role, created = Role.objects.get_or_create(
            code=code,
            defaults=dict(name_en=en, name_ar=ar, permissions=perms, is_builtin=True,
                          description_en=desc_en, description_ar=desc_ar),
        )
        if not created and not role.permissions:
            role.permissions = perms
            role.save(update_fields=["permissions"])


@dataclass(frozen=True)
class Grant:
    user_id: object
    role_code: str
    role_name_en: str
    role_name_ar: str
    levels: dict
    # the registers' matrix (apps/registers/access.py): {section: [actions]}
    registers: dict = field(default_factory=dict)

    def level(self, capability: str) -> str:
        return self.levels.get(capability, Access.NONE)

    def at_least(self, capability: str, minimum: str) -> bool:
        return LEVEL_RANK[self.level(capability)] >= LEVEL_RANK[minimum]

    def can(self, capability: str) -> bool:
        return self.level(capability) != Access.NONE

    # Column categories used by datasets: None (figures), "personal", "id_documents", "bank".
    def column_mode(self, category: str | None) -> str:
        """'raw' | 'masked' | 'hidden' for a column of the given data category."""
        if category == "general":   # references, dates, statuses — every role sees them
            return "raw"
        cap = category or "numbers"
        lvl = self.level(cap)
        if lvl in (Access.FULL, Access.VIEW):
            return "raw"
        if lvl == Access.MASKED:
            return "masked"
        return "hidden"

    def reg(self, section: str, action: str = "view") -> bool:
        """May this role do `action` in the register `section` (fees · assets · expenses · rights)?"""
        return action in (self.registers or {}).get(section, [])

    def as_dict(self):
        return {"role": self.role_code, "role_name_en": self.role_name_en,
                "role_name_ar": self.role_name_ar, "permissions": dict(self.levels),
                "registers": {k: list(v) for k, v in (self.registers or {}).items()}}


GENERAL_MANAGER_LEVELS = {c: Access.FULL for c in CAPABILITIES}


def grant_for(user) -> Grant | None:
    """The staff member's Control Center grant, or None (no access at all)."""
    if not user or not user.is_authenticated or not user.is_active:
        return None
    if user.is_superuser:
        role = StaffRole.objects.filter(code="general_manager").first()
        from apps.registers.access import ALL as ALL_REGISTERS

        return Grant(user.pk, "general_manager",
                     role.name_en if role else "General manager",
                     role.name_ar if role else "المدير العام",
                     GENERAL_MANAGER_LEVELS, {k: list(v) for k, v in ALL_REGISTERS.items()})
    if not user.is_staff:
        return None
    a = (StaffRoleAssignment.objects.select_related("role")
         .filter(user=user, is_active=True).first())
    if not a:
        return None
    from apps.registers.access import matrix_for_role

    levels = {c: a.role.level(c) for c in CAPABILITIES}
    return Grant(user.pk, a.role.code, a.role.name_en, a.role.name_ar, levels, matrix_for_role(a.role))


def request_grant(request) -> Grant | None:
    cached = getattr(request, "_control_grant", "unset")
    if cached != "unset":
        return cached
    g = grant_for(getattr(request, "user", None))
    request._control_grant = g
    return g


class HasControlAccess(BasePermission):
    """Any Control Center role. Views refine with `required = (capability, minimum)`."""

    message = "You do not have access to the Control Center."

    def has_permission(self, request, view):
        g = request_grant(request)
        if g is None:
            return False
        req = getattr(view, "required", None)
        if callable(req):
            req = req(request)
        if req:
            cap, minimum = req
            if not g.at_least(cap, minimum):
                self.message = f"Your role does not allow this ({cap})."
                return False
        return True


# --------------------------------------------------------------------------- #
# Masking — "masked" = aggregated / identity hidden (§08 legend)
# --------------------------------------------------------------------------- #
def mask_text(value) -> str:
    if value in (None, ""):
        return ""
    s = str(value)
    if "@" in s:
        local, _, domain = s.partition("@")
        return (local[:1] + "•••@" + (domain[:1] + "•••" if domain else ""))
    words = s.split()
    if len(words) > 1:
        return " ".join(w[:1] + "•••" for w in words)
    if any(ch.isdigit() for ch in s) and len(s) > 4:
        return "•••• " + s[-4:]
    return s[:1] + "•••"


def mask_value(value, category: str | None):
    if category == "bank":
        s = "" if value is None else str(value)
        return ("•••• " + s[-4:]) if len(s) > 4 else "••••"
    return mask_text(value)


MODE_RANK = {"hidden": 0, "masked": 1, "raw": 2}
FILE_CATEGORIES = ("numbers", "personal", "id_documents", "bank")


def file_modes(grant) -> dict:
    """How a file built for this grant shows each data category (raw / masked / hidden)."""
    return {c: grant.column_mode(c) for c in FILE_CATEGORIES}


def sees_at_least(grant, modes: dict) -> bool:
    """True when `grant` sees every category at least as openly as a file built with `modes`."""
    return all(MODE_RANK[grant.column_mode(c)] >= MODE_RANK.get(m, 2) for c, m in (modes or {}).items())
