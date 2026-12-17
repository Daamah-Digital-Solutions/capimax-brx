"""
Dataset engine — every list, statement, drill-down, report and export in the Control Center
is a *dataset*: a base queryset + typed columns + filters. One generic engine answers
list / count / aggregate / group / export for any dataset with any filters and columns, and
applies the staff member's permission grant to every column (raw / masked / hidden) — the
same code path for the screen, the search results and the exported file (P-05).

Column kinds
------------
* `field`  — an ORM path ("user__email"): sortable, filterable, groupable, aggregatable.
* `annot`  — an ORM expression added with .annotate(): same abilities as a field.
* `value`  — a Python function of the row object (display only; not sortable).

Data categories (`category`) map columns to the permission matrix: None/"numbers" (figures),
"personal", "id_documents", "bank". Masked figures are hidden per row but still counted in
totals (aggregated, identity hidden — the §08 meaning of "masked").
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable

from django.core.exceptions import EmptyResultSet
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import F, Q
from django.db.models.functions import TruncDay, TruncMonth, TruncQuarter, TruncWeek, TruncYear
from django.utils import timezone
from django.utils.dateparse import parse_date

REGISTRY: dict[str, "Dataset"] = {}

# The language of the request being served ("en" | "ar"): set by every Control Center API view so
# free-text columns that have a translation (Col.localize) come back in the reader's language.
from contextvars import ContextVar  # noqa: E402

LANG: ContextVar[str] = ContextVar("control_lang", default="en")

NUMERIC_TYPES = ("money", "number", "int", "percent")
# Text-like column types where an empty string means "not set" (grouped with NULL).
BLANKABLE_TYPES = ("text", "country", "email", "status", "ref")


MAX_IDS = 5000   # rows picked by id (a selection or the records behind a figure)

def _blank_is_null(ds, c) -> bool:
    """True when the column is a plain character field — there an empty string and NULL both
    mean "not set". Checked against the real model field, never just the declared type."""
    from django.db import models as dj

    if c.type not in BLANKABLE_TYPES:
        return False
    if c.annot is not None:  # a computed column: blankable when it is declared as text
        try:
            return isinstance(c.annot.output_field, (dj.CharField, dj.TextField))
        except Exception:  # noqa: BLE001 - output type unknown until resolved: keep exact grouping
            return False
    if not c.field:
        return False

    try:
        model = ds.base_queryset().model
        field = None
        for part in c.field.split("__"):
            field = model._meta.get_field(part)
            if field.is_relation:
                model = field.related_model
        return isinstance(field, (dj.CharField, dj.TextField)) and not field.is_relation
    except Exception:  # noqa: BLE001 - an unexpected path simply keeps the exact grouping
        return False
TYPES = ("text", "ref", "money", "number", "int", "percent", "date", "datetime", "status", "bool", "email",
         "country", "address", "hash", "changes")


@dataclass
class Col:
    key: str
    en: str
    ar: str
    type: str = "text"
    field: str | None = None          # ORM path
    annot: Any = None                 # ORM expression
    value: Callable | None = None     # python fn(obj) -> value
    category: str | None = None       # None | "personal" | "id_documents" | "bank"
    link: tuple | None = None         # (entity, id-field-path) → frontend route
    default: bool = True              # in the default column set
    agg: str | None = None            # "sum" | "avg" | "count" — shown in the totals row
    total_within: str | tuple | None = None   # column key(s): total only when the rows share ONE value of each
    choices: dict | None = None       # status labels {value: (en, ar)}
    # column key holding this amount's currency (money columns default to USD): each row carries it
    # in `_ccy` so the screen never prints "$" on another currency; the total is shown only when
    # the rows share one currency (set total_within to the same key).
    currency_field: str | None = None
    # fn(obj) -> (dataset key, params) — the records a count counts (a property's unique buyers →
    # those investors); shown as a link on the figure, in lists and on the record profile
    drill: Callable | None = None
    masker: Callable | None = None    # custom fn(value) used instead of mask_value when masked
    grant_value: Callable | None = None  # fn(obj, grant) -> value, for mixed-category values (audit diffs)
    localize: Callable | None = None  # fn(text, lang) → the same text in that language (free text)
    field_ar: str | None = None       # ORM path of the Arabic variant shown to an Arabic reader when set
    description_en: str = ""
    description_ar: str = ""

    @property
    def alias(self):
        return f"_a_{self.key}"

    @property
    def orm(self):
        """ORM name usable in order_by / values / filter (annotations get a private alias so
        they never clash with a model field of the same name)."""
        return self.alias if self.annot is not None else self.field

    @property
    def cap(self) -> str:
        """The permission that governs this column: its data category (personal / id_documents /
        bank), "numbers" for figures (money, quantities, rates), else "general" — references,
        dates, statuses and names of things, visible to every Control Center role."""
        if self.category:
            return self.category
        return "numbers" if self.type in NUMERIC_TYPES else "general"

    @property
    def sortable(self):
        return self.field is not None or self.annot is not None


@dataclass
class Filter:
    key: str
    en: str
    ar: str
    type: str = "choice"              # choice | multi | text | daterange | number_range | bool | search
    field: str | None = None
    lookup: str = "exact"
    choices: Any = None               # dict | callable() -> dict
    apply: Callable | None = None     # custom fn(qs, value) -> qs
    # The data category the filter reveals (like a column's): a role that does not see it raw is not
    # offered the filter, and a value sent anyway is ignored — filtering would show what it hides.
    cap: str | None = None


class Dataset:
    key: str = ""
    en: str = ""
    ar: str = ""
    description_en: str = ""
    description_ar: str = ""
    module: str = ""                  # "M02" …
    entity: str = ""                  # what one row is: "investment", "investor"… (profile route)
    id_field: str = "pk"
    # the record a row opens when it is not the row itself (several rows of one person or report): the row
    # keeps its own id, so selecting or exporting one row never takes its siblings
    open_field: str | None = None
    # M15-C1: a list only some roles may open at all, as (capability, minimum level) — e.g. the audit trail
    requires: tuple | None = None
    # a list of one of the registers (fees · assets · expenses · rights): open to a role allowed to view it
    register_section: str | None = None
    # rows a role may see when the list mixes sections (documents, alerts): fn(grant) -> Q
    row_scope: Any = None
    date_field: str | None = None     # the period filter applies to this field
    chain_field: str | None = None     # M11-C2: ORM path to the row's chain id — its explorer links open there
    property_field: str | None = None  # ORM path to Property (FK) or slug field ("slug:property_id")
    # A16: rows linked to a property only through their source record (e.g. a wallet movement):
    # a callable (properties queryset) -> Q. Used when there is no property_field.
    property_q: Any = None
    country_field: str | None = None
    party_field: str | None = None     # ORM path to the User
    test_field: Any = None             # ORM path(s) to an is_test boolean, or a callable → Q (live reports exclude)
    default_sort: str = "-pk"
    title_col: str | None = None       # the column a record's page is titled by, before the usual name/e-mail keys
    columns: list[Col] = []
    filters: list[Filter] = []
    search_fields: tuple = ()
    # a search path that also needs other categories raw, e.g. a description that carries an amount
    search_requires: dict = {}
    # Drill-down pins the dataset answers itself: {pin key: (queryset, value) → queryset}.
    pin_hooks: dict = {}
    # How a drill-down pin reads to staff: {pin key: (en, ar, fn(value) -> (name en, name ar) | None)}.
    pin_labels: dict = {}

    # ------------------------------------------------------------------ #
    def base_queryset(self):  # pragma: no cover - each dataset defines it
        raise NotImplementedError

    def col(self, key) -> Col | None:
        return next((c for c in self.columns if c.key == key), None)

    def profile_base_queryset(self):
        """Where a record profile looks a row up — the list's own scope unless a dataset needs a
        wider one (any account can be a seller or a requester even if it is not in the list)."""
        return self.base_queryset()

    def queryset(self, profile=False):
        qs = self.profile_base_queryset() if profile else self.base_queryset()
        ann = {c.alias: c.annot for c in self.columns if c.annot is not None}
        if ann:
            qs = qs.annotate(**ann)
        return qs

    # ------------------------------------------------------------------ #
    def meta(self, grant=None):
        cols = []
        for c in self.columns:
            mode = grant.column_mode(c.cap) if grant else "raw"
            if mode == "hidden":
                continue
            cols.append({
                "key": c.key, "en": c.en, "ar": c.ar, "type": c.type, "sortable": c.sortable,
                "default": c.default, "agg": c.agg,
                # a per-row record type (callable) is named on each row's own link
                "link": ["row" if callable(c.link[0]) else c.link[0], c.link[1]] if c.link else None,
                "masked": mode == "masked", "category": c.cap,
                "choices": {k: list(v) for k, v in (c.choices or {}).items()},
                "groupable": c.sortable and c.type not in ("money", "number", "percent"),
                "description_en": c.description_en, "description_ar": c.description_ar,
            })
        flt = []
        for f in self.filters:
            if not filter_usable(f, grant):
                continue
            ch = f.choices() if callable(f.choices) else f.choices
            flt.append({"key": f.key, "en": f.en, "ar": f.ar, "type": f.type,
                        "choices": {k: (list(v) if isinstance(v, (list, tuple)) else [v, v]) for k, v in (ch or {}).items()}})
        return {"key": self.key, "en": self.en, "ar": self.ar, "module": self.module, "entity": self.entity,
                "description_en": self.description_en, "description_ar": self.description_ar,
                "columns": cols, "filters": flt, "default_sort": self.default_sort,
                "has_period": bool(self.date_field), "searchable": bool(self.search_fields),
                "has_test": bool(self.test_field)}


def register(cls):
    inst = cls()
    # A status column without its own labels takes them from the filter on the same field, so the
    # list, the record page and every file show the same words as the filter (e.g. "Plan split").
    for c in inst.columns:
        if c.choices or not c.field:
            continue
        f = next((f for f in inst.filters if f.field == c.field and isinstance(f.choices, dict) and f.choices), None)
        if f is not None:
            c.choices = {k: (tuple(v) if isinstance(v, (list, tuple)) else (v, v)) for k, v in f.choices.items()}
    # A property is named in the reader's language wherever it appears: through the relation
    # (…property__name → …property__name_ar) or, for the stored copy of its name, by looking it up.
    for c in inst.columns:
        if not c.field:
            # a property's name computed for the row (a wallet entry's property, a blockchain read's): the
            # English name it reads → the Arabic one, like the stored copies below
            if c.key == "property" and c.localize is None and c.type == "text" and (c.annot is not None
                                                                                   or c.value is not None):
                c.localize = property_name_in
            continue
        if c.field.endswith("property__name"):
            # The Arabic field for rows; `localize` for grouped figures, which bucket on the English name.
            c.field_ar = c.field_ar or c.field + "_ar"
            c.localize = c.localize or property_name_in
        elif c.field_ar:
            continue
        elif c.key == "property" and c.field.endswith("property_name") and c.localize is None:
            c.localize = property_name_in
    REGISTRY[inst.key] = inst
    return cls


_PROPERTY_NAMES = {"at": -1e9, "ar": {}}


def forget_property_names():
    """Drop the cached Arabic names (a property was saved)."""
    _PROPERTY_NAMES["at"] = -1e9


def property_name_in(text, lang: str):
    """A property's stored English name → the Arabic name its admin entered (refreshed every minute)."""
    if lang != "ar" or not isinstance(text, str) or not text:
        return text
    import time

    if time.monotonic() - _PROPERTY_NAMES["at"] > 60:
        from apps.properties.models import Property

        _PROPERTY_NAMES["ar"] = {n: a for n, a in Property.objects.exclude(name_ar="").exclude(name_ar__isnull=True)
                                 .values_list("name", "name_ar") if n}
        _PROPERTY_NAMES["at"] = time.monotonic()
    return _PROPERTY_NAMES["ar"].get(text, text)


def get(key) -> Dataset:
    from . import load_all

    load_all()
    if key not in REGISTRY:
        raise KeyError(key)
    return REGISTRY[key]


# --------------------------------------------------------------------------- #
# Query engine
# --------------------------------------------------------------------------- #
def _parse_dt(value, end=False):
    if not value:
        return None
    d = parse_date(str(value)[:10])
    if d is None:
        return None
    t = dt.time.max if end else dt.time.min
    return timezone.make_aware(dt.datetime.combine(d, t))


# Search paths that identify a person. A role that sees personal data only masked cannot use
# them to find someone (typing an email would otherwise reveal that the person exists).
PERSONAL_SEARCH_HINTS = ("email", "full_name", "first_name", "last_name", "contact_name", "phone", "holder",
                         "counterparty", "wallet_address", "pay_address", "recipient", "company_name", "license")


BANK_SEARCH_HINTS = ("iban", "swift", "routing", "account_number", "bank", "counterparty", "payout_reference")
ID_SEARCH_HINTS = ("verification_ref", "document", "applicant", "passport", "file_name")


def filter_usable(f: Filter, grant) -> bool:
    """A capped filter works only for a role that sees that data unmasked; for anyone else it is
    neither offered, applied, nor named in a file's header."""
    return not (f.cap and grant is not None and grant.column_mode(f.cap) != "raw")


def search_cap(ds: Dataset, path: str) -> str:
    """The permission a search path falls under: the category of the column showing that field,
    else what the field name says (personal / bank / identity document), else general."""
    for c in ds.columns:
        if c.field == path:
            return c.cap
    n = path.lower()
    if any(h in n for h in BANK_SEARCH_HINTS):
        return "bank"
    if any(h in n for h in ID_SEARCH_HINTS):
        return "id_documents"
    if any(h in n for h in PERSONAL_SEARCH_HINTS):
        return "personal"
    return "general"


def search_fields_for(ds: Dataset, grant) -> tuple:
    """Only fields the role sees raw can be searched — typing a value would otherwise reveal which
    records hold it (P-05 "in search")."""
    if grant is None:
        return tuple(ds.search_fields)
    return tuple(f for f in ds.search_fields
                 if grant.column_mode(search_cap(ds, f)) == "raw"
                 and all(grant.column_mode(c) == "raw" for c in ds.search_requires.get(f, ()))
                 and not (any(h in f for h in PERSONAL_SEARCH_HINTS) and grant.column_mode("personal") != "raw"))


# --------------------------------------------------------------------------- #
# Report scope (E1): one property / property country / party applied to every section of a report
# whose dataset relates to it. The property link comes from the dataset's declared
# property_field, else from its own property link column — so every list that links a property
# can be scoped, and a section that cannot is reported, never silently left unfiltered.
# --------------------------------------------------------------------------- #
SCOPE_KEYS = ("property", "country", "party", "residence")


def _paths(v) -> tuple:
    return tuple(v) if isinstance(v, (tuple, list)) else ((v,) if v else ())


def property_path(ds: Dataset):
    """("fk", path) — path to the Property FK ("pk" for the properties list itself) — or
    ("slug", path) for a property slug field, or None."""
    if ds.property_field:
        if isinstance(ds.property_field, (tuple, list)):
            return "fk", tuple(ds.property_field)          # any of several FKs (e.g. a payment)
        if ds.property_field.startswith("slug:"):
            return "slug", ds.property_field[5:]
        return "fk", ds.property_field
    if ds.entity == "property":
        return "fk", "pk"
    if ds.property_q is not None:
        return "custom", ds.property_q
    for c in ds.columns:
        if c.link and c.link[0] == "property" and c.link[1] != "pk":
            path = c.link[1]
            return "fk", path[:-3] if path.endswith("_id") else path
        if c.link and c.link[0] == "property_slug":
            return "slug", c.link[1]
    return None


def scope_supported(ds: Dataset) -> dict:
    prop = property_path(ds)
    return {"property": prop is not None, "country": bool(ds.country_field) or prop is not None,
            "party": bool(ds.party_field), "residence": bool(ds.party_field)}


def _property_q(ds, prop_value=None, country=None):
    from apps.properties.models import Property

    kind, path = property_path(ds)
    props = Property.objects.all()
    if prop_value not in (None, ""):
        try:
            props = props.filter(Q(pk=prop_value) | Q(slug=str(prop_value)))
        except (ValueError, TypeError, DjangoValidationError):
            props = props.filter(slug=str(prop_value))
    if country:
        props = props.filter(country=country)
    if kind == "slug":
        return Q(**{f"{path}__in": props.values("slug")})
    if kind == "custom":
        return path(props)
    cond = Q()
    for one in _paths(path):
        cond |= Q(**{f"{one}__in": props.values("pk")})
    return cond


def _party_q(ds, user_id=None, residence=None):
    """Rows of one person (party) and/or of people residing in a country (KYC country, else the
    profile country — the investors list's own residence rule)."""
    cond = Q()
    for one in _paths(ds.party_field):
        pre = "" if one == "pk" else f"{one}__"
        part = Q()
        if user_id not in (None, ""):
            part &= Q(**{"pk" if one == "pk" else one: user_id})
        if residence:
            part &= (Q(**{f"{pre}kyc__country": residence}) |
                     (Q(**{f"{pre}kyc__country__in": ["", None]}) | Q(**{f"{pre}kyc__isnull": True}))
                     & Q(**{f"{pre}profile__country": residence}))
        cond |= part
    return cond


def apply_scope(ds: Dataset, qs, scope: dict):
    """(queryset, keys applied, keys this dataset cannot be scoped by)."""
    applied, unsupported = [], []
    scope = {k: v for k, v in (scope or {}).items() if k in SCOPE_KEYS and v not in (None, "", [])}
    sup = scope_supported(ds)
    for k in scope:
        (applied if sup[k] else unsupported).append(k)
    if "property" in applied or ("country" in applied and not ds.country_field):
        qs = qs.filter(_property_q(ds, scope.get("property"),
                                   scope.get("country") if not ds.country_field else None))
    if "country" in applied and ds.country_field:
        qs = qs.filter(**{ds.country_field: scope["country"]})
    if "party" in applied or "residence" in applied:
        try:
            qs = qs.filter(_party_q(ds, scope.get("party"), scope.get("residence")))   # FK paths: no duplicates
        except (ValueError, TypeError, DjangoValidationError):
            qs = qs.none()
    return qs, applied, unsupported


def test_q(ds: Dataset) -> Q:
    """The rows that are test data (B6): one is_test path, several (any of them), or a callable
    returning a Q (e.g. a property referenced by slug)."""
    tf = ds.test_field
    if callable(tf):
        return tf()
    cond = Q()
    for p in _paths(tf):
        cond |= Q(**{p: True})
    return cond


def allowed(ds: Dataset, grant) -> bool:
    """Whether the role may open this list at all (M15-C1); every list without `requires` is open to all."""
    if grant is not None and ds.register_section and not grant.reg(ds.register_section, "view"):
        return False
    if grant is None or not ds.requires:
        return True
    from apps.control.permissions import LEVEL_RANK

    cap, minimum = ds.requires
    return LEVEL_RANK[grant.level(cap)] >= LEVEL_RANK[minimum]


def apply_filters(ds: Dataset, qs, params: dict, grant=None):
    params = params or {}
    if not allowed(ds, grant):
        return qs.none()   # never its records, whatever path reads it (screens, files, reports)
    if ds.row_scope is not None and grant is not None:
        qs = qs.filter(ds.row_scope(grant))
    if params.get("scope"):
        qs, _a, _u = apply_scope(ds, qs, params["scope"])
    # Period
    period = params.get("period") or {}
    if ds.date_field and (period.get("from") or period.get("to")):
        start, end = _parse_dt(period.get("from")), _parse_dt(period.get("to"), end=True)
        if start:
            qs = qs.filter(**{f"{ds.date_field}__gte": start})
        if end:
            qs = qs.filter(**{f"{ds.date_field}__lte": end})
    # Live vs test data (DF-18): live by default.
    if ds.test_field and not params.get("include_test"):
        qs = qs.exclude(test_q(ds))
    # Free-text search
    q = (params.get("q") or "").strip()
    fields = search_fields_for(ds, grant)
    if q and not fields:
        qs = qs.none()
    elif q:
        cond = Q()
        for f in fields:
            cond |= Q(**{f"{f}__icontains": q})
        qs = qs.filter(cond)
    # Declared filters
    values = params.get("filters") or {}
    for f in ds.filters:
        if f.key not in values:
            continue
        v = values[f.key]
        if v in (None, "", [], {}):
            continue
        if not filter_usable(f, grant):
            continue
        if f.apply:
            qs = f.apply(qs, v)
        elif f.type == "multi":
            qs = qs.filter(**{f"{f.field}__in": list(v) if isinstance(v, (list, tuple)) else [v]})
        elif f.type == "daterange":
            if isinstance(v, dict):
                if v.get("from"):
                    qs = qs.filter(**{f"{f.field}__gte": _parse_dt(v["from"])})
                if v.get("to"):
                    qs = qs.filter(**{f"{f.field}__lte": _parse_dt(v["to"], end=True)})
        elif f.type == "number_range":
            if isinstance(v, dict):
                if v.get("min") not in (None, ""):
                    qs = qs.filter(**{f"{f.field}__gte": Decimal(str(v["min"]))})
                if v.get("max") not in (None, ""):
                    qs = qs.filter(**{f"{f.field}__lte": Decimal(str(v["max"]))})
        elif f.type == "bool":
            qs = qs.filter(**{f.field: v in (True, "true", "1", 1, "yes")})
        elif f.type == "text":
            hides_people = grant is not None and grant.column_mode("personal") != "raw"
            if hides_people and any(h in (f.field or "") for h in PERSONAL_SEARCH_HINTS):
                continue
            qs = qs.filter(**{f"{f.field}__icontains": str(v)})
        else:
            qs = qs.filter(**{f"{f.field}__{f.lookup}": v})
    # Drill-down from a chart bucket: {column key: value} on groupable columns the role sees raw,
    # or {"period:<unit>[@<date column>]": bucket start} for one bar of a time series.
    for key, val in (params.get("where") or {}).items():
        if key.startswith("period:"):
            unit, _, on = key.split(":", 1)[1].partition("@")
            col = ds.col(on) if on else None
            path = col.orm if col is not None and col.type in ("date", "datetime") and col.sortable else                 (ds.date_field if not on else None)
            if path is not None and val is None:   # the "no date" bucket (e.g. not paid yet)
                qs = qs.filter(**{f"{path}__isnull": True})
                continue
            start = _parse_dt(val)
            if path is None or start is None or unit not in TRUNC:
                qs = qs.none()
                continue
            qs = qs.filter(**{f"{path}__gte": start, f"{path}__lt": _bucket_end(start, unit)})
            continue
        c = ds.col(key)
        if c is None or not c.sortable or (grant is not None and grant.column_mode(c.cap) != "raw"):
            qs = qs.none()
            continue
        if val is None and _blank_is_null(ds, c):
            qs = qs.filter(Q(**{f"{c.orm}__isnull": True}) | Q(**{c.orm: ""}))  # the "not set" bucket
        else:
            qs = qs.filter(**({f"{c.orm}__isnull": True} if val is None else {c.orm: val}))
    # Drill-down: exact id list (records behind a KPI) or a field=value pin from a profile.
    ids = params.get("ids")
    if ids:
        qs = qs.filter(**{f"{ds.id_field}__in": list(ids)[:MAX_IDS]})
    if params.get("dq"):  # data-quality drill-down: only the records failing that check
        from ..quality import apply_check

        qs = apply_check(ds, qs, params["dq"])
    pins = params.get("pin") or {}
    for path, val in pins.items():
        try:
            if path in ds.pin_hooks:
                qs = ds.pin_hooks[path](qs, val)
            elif path in ALLOWED_PIN_SUFFIXES or path.endswith(ALLOWED_PIN_SUFFIXES):
                qs = qs.filter(**{path: val})
        except (ValueError, TypeError, DjangoValidationError):
            qs = qs.none()  # a malformed id (an edited link) matches nothing — never a server error
    return qs


def _bucket_end(start, unit):
    if unit == "day":
        return start + dt.timedelta(days=1)
    if unit == "week":
        return start + dt.timedelta(days=7)
    months = {"month": 1, "quarter": 3, "year": 12}[unit]
    m = start.month - 1 + months
    return start.replace(year=start.year + m // 12, month=m % 12 + 1, day=1)


# A drill-down pin must target an id/slug-like path (never an arbitrary lookup).
ALLOWED_PIN_SUFFIXES = ("_id", "__id", "pk", "__slug", "slug", "__pk", "property_id", "status",
                        "source_type", "source_id", "kind", "book", "category", "subject", "entry_type",
                        "provider", "method", "payment_method", "tx_type", "party_type", "archive_status",
                        "review_status", "action", "target_type", "target_id", "subject_type", "matched_type")


def _sort(ds, qs, sort, grant=None):
    sort = sort or ds.default_sort
    key = sort.lstrip("-")
    c = ds.col(key)
    # Sorting by a masked or hidden column would reveal the order of values the role may not see.
    if c is not None and grant is not None and grant.column_mode(c.cap) != "raw":
        c, key, sort = None, "", ds.default_sort
    if c is not None and c.sortable:
        path = c.orm
    elif key in ("pk", "id") or key == ds.default_sort.lstrip("-"):
        path = key
    else:
        path = ds.default_sort.lstrip("-")
        sort = ds.default_sort
    desc = sort.startswith("-")
    expr = F(path)
    if c is not None and c.sortable and c.field_ar and LANG.get() == "ar":
        # Arabic readers see the Arabic name, so the list is in that order (English where none).
        from django.db.models import Value
        from django.db.models.functions import Coalesce, NullIf

        expr = Coalesce(NullIf(F(c.field_ar), Value("")), F(path))
    return qs.order_by(expr.desc(nulls_last=True) if desc else expr.asc(nulls_last=True), "-pk")


def _raw_value(c: Col, obj):
    if c.value is not None:
        return c.value(obj)
    if c.annot is not None:
        return getattr(obj, c.alias, None)
    cur = obj
    for part in c.field.split("__"):
        cur = getattr(cur, part, None)
        if cur is None:
            return None
    return cur


def _json(v):
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (dt.datetime, dt.date)):
        return v.isoformat()
    if hasattr(v, "pk") and hasattr(v, "_meta"):
        return str(v)
    if isinstance(v, (list, tuple)):
        return [_json(x) for x in v]
    if v is not None and not isinstance(v, (str, int, float, bool, dict)):
        return str(v)
    return v


def visible_columns(ds: Dataset, grant, requested=None):
    from apps.control.permissions import mask_value  # noqa: F401  (import check)

    out = []
    if not allowed(ds, grant):
        return out
    keys = requested or [c.key for c in ds.columns if c.default]
    for k in keys:
        c = ds.col(k)
        if c is None:
            continue
        mode = grant.column_mode(c.cap) if grant else "raw"
        if mode == "hidden":
            continue
        if c.grant_value is not None:
            import dataclasses

            c = dataclasses.replace(c, value=lambda o, _f=c.grant_value, _g=grant: _f(o, _g))
        out.append((c, mode))
    return out


def render_row(ds, obj, cols):
    from apps.control.permissions import mask_value

    rid = obj.pk if ds.id_field == "pk" else _raw_value(Col(key="_", en="", ar="", field=ds.id_field), obj)
    row = {"_id": str(rid)}
    if ds.open_field:
        opened = _raw_value(Col(key="_", en="", ar="", field=ds.open_field), obj)
        row["_open"] = str(opened) if opened is not None else None
    links = {}
    drills = {}
    for c, mode in cols:
        v = _raw_value(c, obj)
        if mode == "masked":
            if c.masker is not None:
                v = c.masker(v)
            elif c.type in ("money", "number", "int", "percent") and (c.category in (None, "numbers")):
                v = None  # aggregated only
            else:
                v = mask_value(v, c.category)
        elif c.localize is not None and isinstance(v, str) and v:
            v = c.localize(v, LANG.get())
        if c.field_ar and mode != "masked" and LANG.get() == "ar":
            v_ar = _raw_value(Col(key="_", en="", ar="", field=c.field_ar), obj)
            if v_ar:
                v = v_ar
        row[c.key] = _json(v)
        if c.drill is not None and mode == "raw" and v not in (None, 0, ""):
            d = c.drill(obj)
            if d:
                drills[c.key] = {"dataset": d[0], "params": d[1]}
        if c.link and mode == "raw":
            entity, path = c.link
            if callable(entity):   # the record type depends on the row (e.g. a document's party)
                entity = entity(obj)
            lid = _raw_value(Col(key="_", en="", ar="", field=path), obj) if path != "pk" else obj.pk
            if entity and lid not in (None, ""):
                links[c.key] = {"entity": entity, "id": str(lid)}
    row["_links"] = links
    if ds.chain_field:
        row["_chain"] = _json(_raw_value(Col(key="_", en="", ar="", field=ds.chain_field), obj))
    if drills:
        row["_drills"] = drills
    ccy = {}
    for c, mode in cols:
        if c.currency_field and mode != "hidden":
            cc = ds.col(c.currency_field)
            code = _raw_value(cc, obj) if cc is not None else None
            if code:
                ccy[c.key] = str(code).upper()
    if ccy:
        row["_ccy"] = ccy
    return row


def _sql_aggregate(qs, measures, groups=(), limit=None):
    """Aggregate over a dataset queryset robustly: the needed values are selected as an inner
    query (annotations and sub-queries included, exactly as the list shows them) and the
    SUM / AVG / COUNT / MIN / MAX + GROUP BY are computed over that result in SQL.

    measures: [(name, fn, expression-or-path)]   fn ∈ count|distinct|sum|avg|min|max
    groups:   [(name, expression-or-path[, blank_is_null])] — a text grouping treats an empty
              string as "not set", so blank and NULL fall in one bucket instead of two.
    """
    from django.db import connections

    ann = {"_pk": F("pk")}  # keeps rows distinct if the queryset itself uses .distinct()
    for i, (_n, expr, *_rest) in enumerate(groups):
        ann[f"_g{i}"] = F(expr) if isinstance(expr, str) else expr
    for i, (_n, fn, expr) in enumerate(measures):
        if fn != "count":
            ann[f"_m{i}"] = F(expr) if isinstance(expr, str) else expr
    inner = qs.order_by().annotate(**ann).values(*ann.keys())
    try:
        sql, params = inner.query.sql_with_params()
    except EmptyResultSet:  # the filters can match nothing (e.g. .none()) — nothing to add up
        if groups:
            return []
        return [{n: (0 if fn in ("count", "distinct") else None) for n, fn, _e in measures}]
    sel = []
    for i, g in enumerate(groups):
        blank_is_null = len(g) > 2 and g[2]
        sel.append(f"NULLIF(_sub.\"_g{i}\", '')" if blank_is_null else f'_sub."_g{i}"')
    for i, (_n, fn, _e) in enumerate(measures):
        col = f'_sub."_m{i}"'
        sel.append({"count": "COUNT(*)", "distinct": f"COUNT(DISTINCT {col})", "sum": f"SUM({col})",
                    "avg": f"ROUND(AVG({col})::numeric, 4)", "min": f"MIN({col})", "max": f"MAX({col})"}[fn])
    stmt = f"SELECT {', '.join(sel)} FROM ({sql}) _sub"
    if groups:
        keys = ", ".join(str(i + 1) for i in range(len(groups)))  # by position: the selected expressions
        stmt += f" GROUP BY {keys} ORDER BY {keys}"
    if limit:
        stmt += f" LIMIT {int(limit)}"
    with connections[qs.db].cursor() as cur:
        cur.execute(stmt, params)
        rows = cur.fetchall()
    out = []
    for r in rows:
        d = {g[0]: r[i] for i, g in enumerate(groups)}
        for j, m in enumerate(measures):
            d[m[0]] = r[len(groups) + j]
        out.append(d)
    return out


def _total_allowed(ds, qs, c) -> bool:
    """A total that only means something inside one bucket (e.g. ledger amounts across separate
    books) is shown only when every matching row falls in the same bucket."""
    if not c.total_within:
        return True
    keys = (c.total_within,) if isinstance(c.total_within, str) else tuple(c.total_within)
    for key in keys:
        other = next((x for x in ds.columns if x.key == key), None)
        if other is None or not other.orm:
            return False
        if qs.order_by().values(other.orm).distinct().count() > 1:
            return False
    return True


def aggregates(ds, qs, cols):
    cols = [(c, m) for c, m in cols if _total_allowed(ds, qs, c)]
    measures = [(c.key, c.agg, c.orm) for c, _mode in cols if c.agg in ("sum", "avg") and c.sortable]
    measures += [(c.key, "distinct", c.orm) for c, _mode in cols if c.agg == "count" and c.sortable]
    if not measures:
        return {}
    row = _sql_aggregate(qs, measures)[0]
    out = {k: _json(v) for k, v in row.items()}
    ccy = {}
    for c, _mode in cols:
        cc = ds.col(c.currency_field) if c.currency_field else None
        if c.key in out and cc is not None and cc.orm:
            codes = list(qs.order_by().values_list(cc.orm, flat=True).distinct()[:2])
            if len(codes) == 1 and codes[0]:
                ccy[c.key] = str(codes[0]).upper()
    if ccy:
        out["_ccy"] = ccy
    return out


def pin_text(ds, pins) -> list:
    """The drill-down pins a list is narrowed to, in words: "Bought units in Marina Bay" rather
    than a raw key and id. A pin the dataset does not describe is left out (shown as is)."""
    out = []
    for key, val in (pins or {}).items():
        spec = ds.pin_labels.get(key)
        if not spec:
            continue
        en, ar, fn = spec
        names = None
        if fn is not None:
            try:
                names = fn(val)
            except (ValueError, TypeError, DjangoValidationError):
                names = None
        out.append({"key": key, "en": en, "ar": ar,
                    "value_en": names[0] if names else "", "value_ar": names[1] if names else ""})
    return out


def query(ds: Dataset, params: dict, grant):
    qs = apply_filters(ds, ds.queryset(), params, grant)
    total = qs.count()
    cols = visible_columns(ds, grant, params.get("columns"))
    page = max(1, int(params.get("page") or 1))
    size = min(500, max(1, int(params.get("page_size") or 50)))
    rows_qs = _sort(ds, qs, params.get("sort"), grant)[(page - 1) * size: page * size]
    rows = [render_row(ds, o, cols) for o in rows_qs]
    return {"total": total, "page": page, "page_size": size, "rows": rows,
            "totals": aggregates(ds, qs, cols),
            "columns": [c.key for c, _m in cols],
            "pins": pin_text(ds, params.get("pin"))}


TRUNC = {"day": TruncDay, "week": TruncWeek, "month": TruncMonth, "quarter": TruncQuarter, "year": TruncYear}


def group(ds: Dataset, params: dict, grant):
    """Grouped figures for charts, KPIs and the report builder: group_by one or two columns
    (or the period by day/week/month/quarter/year) with count / distinct / sum / avg."""
    if ds.register_section and not allowed(ds, grant):
        return {"groups": [], "by": [], "totals": {}}   # a register the role cannot open: no figure, not zero
    qs = apply_filters(ds, ds.queryset(), params, grant)
    by = params.get("group_by") or []
    if isinstance(by, str):
        by = [by]
    groups = []
    for g in by[:2]:
        if g.startswith("period:"):
            # "period:month" groups by the dataset's date; "period:month@paid_at" by another
            # date column of the dataset (e.g. installments by the day they were paid).
            unit, _, on = g.split(":", 1)[1].partition("@")
            if unit not in TRUNC:
                continue
            if on:
                c = ds.col(on)
                if c is None or c.type not in ("date", "datetime") or not c.sortable:
                    continue
                groups.append((g, TRUNC[unit](c.orm)))
            elif ds.date_field:
                groups.append((g, TRUNC[unit](ds.date_field)))
        else:
            c = ds.col(g)
            if c is None or not c.sortable:
                continue
            mode = grant.column_mode(c.cap) if grant else "raw"
            if mode != "raw":
                continue  # never group by a masked/hidden identity
            groups.append((g, c.orm, _blank_is_null(ds, c)))
    measures = []
    for i, m in enumerate((params.get("measures") or [{"fn": "count"}])[:6]):
        fn, col = m.get("fn", "count"), m.get("column")
        name = m.get("as") or f"m{i}"
        if fn == "count":
            measures.append((name, "count", None))
            continue
        c = ds.col(col) if col else None
        if fn not in ("distinct", "sum", "avg", "min", "max") or c is None or not c.sortable:
            continue
        if grant and grant.column_mode(c.cap) == "hidden":
            continue
        measures.append((name, fn, c.orm))
    if not measures:
        measures = [("m0", "count", None)]
    totals = {k: _json(v) for k, v in _sql_aggregate(qs, measures)[0].items()}
    if not groups:
        return {"groups": [], "by": [], "totals": totals}
    rows = _sql_aggregate(qs, measures, groups, limit=2000)
    out = [{k: _json(v) for k, v in r.items()} for r in rows]
    # Values that read differently in Arabic (a property's name) get [English, Arabic] labels; the
    # value itself stays as stored so a drill-down still filters on it.
    labels = {}
    for g in groups:
        c = None if g[0].startswith("period:") else ds.col(g[0])
        if c is not None and c.localize is not None:
            vals = {r.get(g[0]) for r in out if isinstance(r.get(g[0]), str) and r.get(g[0])}
            labels[g[0]] = {v: [c.localize(v, "en"), c.localize(v, "ar")] for v in vals}
    return {"groups": out, "by": [g[0] for g in groups], "totals": totals, "labels": labels}
