"""
M14-C1 / DF-20 — the written meaning of every data source and field in the dictionary.

One module per dataset file (``datasets/<file>.py`` → ``dictionary_text/<file>.py``), each with:

- ``DATASETS``: ``{dataset_key: (meaning_en, meaning_ar)}`` — what one row of the source is and
  what the source holds;
- ``FIELDS``: ``{"<dataset_key>.<column_key>": (meaning_en, meaning_ar)}`` or
  ``(meaning_en, meaning_ar, calculation_en, calculation_ar)`` — what the value means for the
  reader (unit, currency, what a blank means) and, for a value worked out from other records, how
  it is calculated.

A column or dataset that carries its own ``description_en`` / ``description_ar`` in its definition
keeps that text; this registry covers the rest. ``tests/test_m14_review`` fails when a source or
column has no meaning in both languages, or when an entry here names one that no longer exists.
"""
from __future__ import annotations

from importlib import import_module

MODULES = ("parties", "properties", "transactions", "markets", "control", "history", "refs", "registers")

DATASETS: dict[str, tuple[str, str]] = {}
FIELDS: dict[str, tuple] = {}

for _name in MODULES:
    try:
        _m = import_module(f"{__name__}.{_name}")
    except ModuleNotFoundError as _e:   # a module not written yet
        if _e.name != f"{__name__}.{_name}":
            raise
        continue
    DATASETS.update(getattr(_m, "DATASETS", {}))
    FIELDS.update(getattr(_m, "FIELDS", {}))


def dataset_text(key: str):
    return DATASETS.get(key)


def field_text(dataset_key: str, column_key: str):
    """(meaning_en, meaning_ar, calculation_en | None, calculation_ar | None) or None."""
    t = FIELDS.get(f"{dataset_key}.{column_key}")
    if t is None:
        from . import registers
        t = registers.field(dataset_key, column_key)
    if t is None:
        return None
    return (t[0], t[1], t[2], t[3]) if len(t) >= 4 else (t[0], t[1], None, None)
