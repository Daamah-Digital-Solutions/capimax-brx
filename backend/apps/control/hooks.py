"""Post-commit work of the Control Center (ledger projection, links, FX) must never disturb
the platform's own post-commit actions (payouts, deliveries, e-mails) or turn a committed
operation into an error: every hook is registered robust and wrapped, failures are logged.
The nightly re-projection (`platform_ledger.backfill` in the reconciliation job) heals any
record whose live projection failed."""
from __future__ import annotations

import logging

from django.db import transaction

logger = logging.getLogger("apps.control")


def after_commit(fn, what: str = "") -> None:
    def safe():
        try:
            fn()
        except Exception:  # pragma: no cover - defensive
            logger.exception("control post-commit hook failed: %s", what)
    transaction.on_commit(safe, robust=True)


def bulk_created(model, objs) -> None:
    """`bulk_create` sends no signals — give rows created that way the same treatment as a
    normal save: an audit "created" row and their ledger projection."""
    from . import audit, platform_ledger

    for obj in objs:
        try:
            audit.on_post_save(model, obj, created=True)
        except Exception:  # pragma: no cover - defensive
            logger.exception("audit of bulk-created %s failed", model._meta.label_lower)
        platform_ledger.on_saved(model, obj)
