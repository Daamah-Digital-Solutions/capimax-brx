"""
Who may do what in the four registers — a second matrix beside the proposal's seven capabilities,
kept on each role (`StaffRole.register_permissions`) so the approved table stays exactly as it was.

    sections: fees · assets · expenses · rights
    actions:  view (lists, search, profiles, exports subject to the export capability)
              preview (open a document in the browser) · download (save a document)
              edit (create and change records, upload documents) · approve (approve expenses,
              documents and rights records)

Entering and approving are separate actions, so a role can enter expenses without approving them
(separation of duties), and a reviewer can approve rights documents without editing them.
"""
from __future__ import annotations

SECTIONS = ("fees", "assets", "expenses", "rights")
ACTIONS = ("view", "preview", "download", "edit", "approve")

SECTION_NAMES = {
    "fees": ("Provider fees & subscriptions", "رسوم مزودي الخدمات والاشتراكات"),
    "assets": ("Technical assets & renewals", "الأصول التقنية والتجديدات"),
    "expenses": ("Expenses & documents", "المصروفات ومستنداتها"),
    "rights": ("Ownership & rights", "الملكية والحقوق"),
}
ACTION_NAMES = {
    "view": ("View & search", "العرض والبحث"),
    "preview": ("Preview documents", "معاينة المستندات"),
    "download": ("Download documents", "تنزيل المستندات"),
    "edit": ("Enter & edit", "الإدخال والتعديل"),
    "approve": ("Approve", "الاعتماد"),
}

ALL = {s: list(ACTIONS) for s in SECTIONS}
READ = ["view", "preview", "download"]

# The defaults of each built-in role (and of the two roles added for these registers). A role edited
# in the panel keeps its own matrix.
DEFAULTS = {
    "general_manager": ALL,
    "executive": {s: READ + ["approve"] for s in SECTIONS},
    "finance": {"fees": list(ACTIONS), "expenses": list(ACTIONS), "assets": READ, "rights": ["view"]},
    "compliance": {"rights": READ + ["approve"], "assets": ["view"], "fees": ["view"], "expenses": ["view"]},
    "operations": {"assets": READ + ["edit"], "expenses": READ + ["edit"], "fees": ["view"], "rights": ["view"]},
    "customer_service": {},
    # the auditor reads and previews everything; saving copies is granted by the general manager when needed
    "auditor": {s: ["view", "preview"] for s in SECTIONS},
    "external_dd": {},
    "technical": {"assets": READ + ["edit"], "rights": READ + ["edit"], "fees": READ, "expenses": ["view", "edit"]},
    "rights_review": {"rights": READ + ["approve"], "assets": READ},
}

# The two roles the client named that the approved table did not have: technology and rights review.
# (code, EN, AR, levels of the seven capabilities, description EN, description AR)
EXTRA_ROLES = (
    ("technical", "Technology", "التقنية",
     {"numbers": "view", "personal": "none", "id_documents": "none", "bank": "none", "edit": "full",
      "approve": "none", "export": "full"},
     "Technical assets, renewals and code / platform rights; enters technical expenses.",
     "الأصول التقنية والتجديدات وحقوق الأكواد والمنصات؛ ويُدخل المصروفات التقنية."),
    ("rights_review", "Rights documents review", "مراجعة مستندات الحقوق",
     {"numbers": "none", "personal": "none", "id_documents": "none", "bank": "none", "edit": "none",
      "approve": "full", "export": "masked"},
     "Reviews and approves ownership and rights records and their documents.",
     "يراجع ويعتمد سجلات الملكية والحقوق ومستنداتها."),
)


def clean(matrix) -> dict:
    """A matrix as stored: known sections and actions only, in order; `view` implied by any other."""
    out = {}
    for s in SECTIONS:
        acts = [a for a in ACTIONS if a in set((matrix or {}).get(s) or [])]
        if acts and "view" not in acts:
            acts = ["view", *acts]
        out[s] = acts
    return out


def matrix_for_role(role) -> dict:
    """The register matrix a role works with: its own when set, else its code's default."""
    if role is None:
        return clean({})
    stored = getattr(role, "register_permissions", None)
    if stored:
        return clean(stored)
    return clean(DEFAULTS.get(role.code, {}))


def can(grant, section: str, action: str = "view") -> bool:
    if grant is None:
        return False
    return action in (getattr(grant, "registers", None) or {}).get(section, [])
