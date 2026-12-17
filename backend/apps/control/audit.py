"""
DF-14 — comprehensive audit log.

Who did what and when, with field values before and after, plus explicit events for
document preview/download, sensitive-data views and exports.

How it works
------------
* `AuditContextMiddleware` remembers the current request in a context variable. DRF sets the
  authenticated (JWT) user back onto the underlying HttpRequest, so by the time a model is
  saved inside a view `request.user` is the real actor.
* Global `pre_save` / `post_save` / `post_delete` receivers (connected in `signals.py`) write
  one `AuditLog` row per create / update / delete of every model in `apps.*`, except the
  log-like models listed in `EXCLUDED`. Updates record only the fields that actually changed.
* The audit row is written inside the same database transaction as the change, so a change
  that rolls back leaves no audit row and a committed change always has one.
* Secrets (passwords, encrypted keys, one-time-code secrets, access tokens) are never copied
  into the log — only the fact that they changed. Raw bank numbers are stored masked.
* Writing the audit row can never break the business operation: it runs in its own savepoint;
  if it fails (bad data) a minimal row is written instead and the error is logged.
* `QuerySet.update()` bypasses signals — code that changes money fields that way records the
  change explicitly with `log_update()`.
* Work outside a request (cron, management commands, background jobs) is logged with source
  "system". `suspended()` turns logging off for bulk backfills that only derive data.
"""
from __future__ import annotations

import contextlib
import contextvars
import datetime as dt
import decimal
import ipaddress
import logging
import uuid

from django.db.models.fields.files import FieldFile

_request_var: contextvars.ContextVar = contextvars.ContextVar("control_audit_request", default=None)
_suspended_var: contextvars.ContextVar = contextvars.ContextVar("control_audit_suspended", default=False)
_actor_var: contextvars.ContextVar = contextvars.ContextVar("control_audit_actor", default=None)

# Models whose rows are themselves logs, queues or derived copies — auditing them would only
# duplicate data (or recurse).
EXCLUDED = {
    "control.auditlog",
    "control.controljob",
    "control.snapshot",
    "control.snapshotrow",
    "control.qualityrun",
    "control.qualityresult",
    "control.paymentevent",
    "control.reconciliationrun",
    "control.datadictionaryentry",
    "notifications.notification",
}

# Fields that never matter for "what changed".
IGNORED_FIELDS = {"updated_at", "modified_at", "last_updated"}

logger = logging.getLogger(__name__)

# Secrets: listed by exact name (a substring rule would also hide business fields such as
# token_price / token_amount, whose before/after the audit trail exists to keep).
SECRET_FIELDS = {"password", "totp_secret", "encrypted_private_key", "auth_token", "api_key",
                 "client_secret", "webhook_secret", "mnemonic", "seed_phrase", "private_key",
                 # a technical asset: where its secrets are kept and who may open them (M18)
                 "secrets_location", "secrets_access"}
# Full bank identifiers held in clear on some models — logged masked (last 4).
BANK_FIELDS = {"bank_account_number", "bank_iban", "bank_routing_code"}
REDACTED = "[redacted]"
MAX_VALUE_LEN = 2000


def is_sensitive(field_name: str) -> bool:
    n = field_name.lower()
    return n in SECRET_FIELDS or n.endswith("_encrypted") or n.startswith("encrypted_")


def _logged(name, value):
    if is_sensitive(name):
        return REDACTED
    if name.lower() in BANK_FIELDS and value:
        v = str(value)
        return "•••• " + v[-4:] if len(v) > 4 else "••••"
    return jsonable(value)


# --------------------------------------------------------------------------- #
# Context
# --------------------------------------------------------------------------- #
class AuditContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _request_var.set(request)
        try:
            return self.get_response(request)
        finally:
            _request_var.reset(token)


@contextlib.contextmanager
def suspended():
    token = _suspended_var.set(True)
    try:
        yield
    finally:
        _suspended_var.reset(token)


@contextlib.contextmanager
def acting_as(user, source: str = "system"):
    """Attribute changes made outside a request (e.g. a job run for a staff member)."""
    token = _actor_var.set((user, source))
    try:
        yield
    finally:
        _actor_var.reset(token)


def current_request():
    return _request_var.get()


def _source_for(request) -> str:
    path = getattr(request, "path", "") or ""
    if path.startswith("/api/control/"):
        return "control"
    if path.startswith("/admin/") or "/admin/" in path[:20]:
        return "admin"
    return "api"


def _valid_ip(value):
    try:
        return str(ipaddress.ip_address((value or "").strip()))
    except ValueError:
        return None


def _client_ip(request):
    """The client address as seen by our own reverse proxy. nginx appends the peer address as
    the LAST X-Forwarded-For entry (earlier entries are client-supplied and spoofable); every
    candidate is validated so a malformed header can never reach the inet column."""
    if request is None:
        return None
    meta = request.META
    fwd = [p for p in (meta.get("HTTP_X_FORWARDED_FOR") or "").split(",") if p.strip()]
    for candidate in (fwd[-1] if fwd else None, meta.get("HTTP_X_REAL_IP"), meta.get("REMOTE_ADDR")):
        ip = _valid_ip(candidate)
        if ip:
            return ip
    return None


def _actor_context():
    """(user|None, label, role_code, source, ip)."""
    forced = _actor_var.get()
    if forced:
        user, source = forced
        return user, _label(user), _role_code(user), source, None
    request = _request_var.get()
    if request is None:
        return None, "system", "", "system", None
    user = getattr(request, "user", None)
    if user is not None and not getattr(user, "is_authenticated", False):
        user = None
    role = ""
    if user is not None:
        from .permissions import request_grant

        g = request_grant(request)
        role = g.role_code if g else ""
    return user, _label(user) if user else "anonymous", role, _source_for(request), _client_ip(request)


def _label(user) -> str:
    if user is None:
        return "system"
    return (getattr(user, "email", "") or str(user.pk))[:254]


def _role_code(user) -> str:
    if user is None:
        return ""
    from .permissions import grant_for

    g = grant_for(user)
    return g.role_code if g else ""


# --------------------------------------------------------------------------- #
# Values
# --------------------------------------------------------------------------- #
def jsonable(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        if isinstance(value, str) and len(value) > MAX_VALUE_LEN:
            return value[:MAX_VALUE_LEN] + "…"
        return value
    if isinstance(value, decimal.Decimal):
        return str(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, FieldFile):
        return value.name or ""
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value][:200]
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in list(value.items())[:200]}
    if isinstance(value, (bytes, memoryview)):
        return f"<{len(bytes(value))} bytes>"
    return str(value)[:MAX_VALUE_LEN]


def _field_values(instance) -> dict:
    """Loaded field values only — a deferred (.only()) field is skipped instead of being
    fetched (which costs a query, and fails outright after a delete)."""
    deferred = instance.get_deferred_fields()
    out = {}
    for f in instance._meta.concrete_fields:
        if f.attname in deferred:
            continue
        out[f.attname] = getattr(instance, f.attname, None)
    return out


def _normalise(value):
    """Compare DB values and in-memory values on equal terms (e.g. '10.50' vs Decimal)."""
    if isinstance(value, FieldFile):
        return value.name or ""
    if isinstance(value, decimal.Decimal):
        return value.normalize()
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


def _equal(a, b) -> bool:
    a, b = _normalise(a), _normalise(b)
    if isinstance(a, decimal.Decimal) or isinstance(b, decimal.Decimal):
        try:
            return decimal.Decimal(str(a)) == decimal.Decimal(str(b))
        except (decimal.InvalidOperation, TypeError, ValueError):
            return False
    if isinstance(a, uuid.UUID) or isinstance(b, uuid.UUID):
        return str(a) == str(b)
    return a == b


def _should_audit(sender, instance=None) -> bool:
    if _suspended_var.get():
        return False
    meta = sender._meta
    if meta.proxy and meta.concrete_model is not sender:
        sender = meta.concrete_model
        meta = sender._meta
    if not getattr(meta.app_config, "name", "").startswith("apps."):
        return False
    return meta.label_lower not in EXCLUDED


def _target(instance):
    from .record_types import default_label
    from .refs import ref

    try:
        label = str(instance)[:255]
    except Exception:  # __str__ must never break a save
        label = ""
    try:
        reference = ref(instance)[:40]
    except Exception:
        reference = ""
    if default_label(instance):  # Django's "X object (pk)" says nothing — the record type column names
        label = reference                # the kind of record, in the reader's language; this is its ref
    return instance._meta.label_lower, str(instance.pk), reference, label


def _create_row(**row):
    """Insert an audit row in its own savepoint. A failure never propagates into the caller's
    transaction: a minimal row (no changes / IP) is attempted instead and the error is logged."""
    from django.db import transaction

    from .models import AuditLog

    try:
        with transaction.atomic():
            return AuditLog.objects.create(**row)
    except Exception:  # pragma: no cover - defensive
        logger.exception("audit row could not be written for %s %s", row.get("target_type"), row.get("target_id"))
        try:
            with transaction.atomic():
                return AuditLog.objects.create(**{
                    **row, "changes": {}, "ip_address": None,
                    "meta": {"note": "audit details could not be stored"},
                    "target_label": str(row.get("target_label", ""))[:255],
                })
        except Exception:
            logger.exception("minimal audit row also failed")
            return None


def _write(action, instance, changes, meta=None):
    user, label, role, source, ip = _actor_context()
    t_type, t_id, t_ref, t_label = _target(instance)
    _create_row(
        actor=user, actor_label=label, actor_role=role, action=action,
        target_type=t_type, target_id=t_id, target_ref=t_ref, target_label=t_label,
        changes=changes, meta=meta or {}, source=source, ip_address=ip,
    )


# --------------------------------------------------------------------------- #
# Signal receivers
# --------------------------------------------------------------------------- #
def on_pre_save(sender, instance, raw=False, update_fields=None, **kwargs):
    if raw or not _should_audit(sender, instance):
        return
    instance._audit_before = None
    if instance._state.adding or instance.pk is None:
        return
    model = sender._meta.concrete_model
    fields = [f.attname for f in model._meta.concrete_fields]
    if update_fields:
        names = set(update_fields)
        fields = [f.attname for f in model._meta.concrete_fields if f.name in names or f.attname in names]
    try:
        instance._audit_before = model._base_manager.filter(pk=instance.pk).values(*fields).first()
    except Exception:
        instance._audit_before = None


def on_post_save(sender, instance, created=False, raw=False, update_fields=None, **kwargs):
    if raw or not _should_audit(sender, instance):
        return
    from .models import AuditLog

    if created:
        changes = {}
        for name, value in _field_values(instance).items():
            if name in IGNORED_FIELDS or value in (None, ""):
                continue
            changes[name] = {"after": _logged(name, value)}
        _write(AuditLog.Action.CREATE, instance, changes)
        return

    before = getattr(instance, "_audit_before", None)
    if before is None:
        # Row not found before the save (unusual) — log the save without a diff.
        _write(AuditLog.Action.UPDATE, instance, {}, {"note": "previous values unavailable"})
        return
    after = _field_values(instance)
    by_attname = {f.attname: f for f in sender._meta.concrete_model._meta.concrete_fields}
    changes = {}
    for name, old in before.items():
        if name in IGNORED_FIELDS or name not in after:  # deferred → not part of this save
            continue
        new = after[name]
        field = by_attname.get(name)
        if field is not None and not isinstance(new, FieldFile):
            try:
                new = field.to_python(new)
            except Exception:
                pass
        if _equal(old, new):
            continue
        changes[name] = {"before": _logged(name, old), "after": _logged(name, new)}
    instance._audit_before = None
    if not changes:
        return
    if set(changes) == {"last_login"} and sender._meta.label_lower == "core.user":
        _write(AuditLog.Action.LOGIN, instance, {}, {"at": changes["last_login"]["after"]})
        return
    _write(AuditLog.Action.UPDATE, instance, changes)


def on_post_delete(sender, instance, **kwargs):
    if not _should_audit(sender, instance):
        return
    from .models import AuditLog

    changes = {}
    for name, value in _field_values(instance).items():
        if name in IGNORED_FIELDS or value in (None, ""):
            continue
        changes[name] = {"before": _logged(name, value)}
    _write(AuditLog.Action.DELETE, instance, changes)


# --------------------------------------------------------------------------- #
# Explicit events (document access, sensitive views, exports, approvals…)
# --------------------------------------------------------------------------- #
def log_event(action, *, target=None, target_type="", target_id="", target_ref="", target_label="",
              changes=None, meta=None, actor=None):
    """Record an event that is not a model save. `target` may be a model instance."""
    from .models import AuditLog

    if actor is not None:
        user, label, role = actor, _label(actor), _role_code(actor)
        request = _request_var.get()
        source = _source_for(request) if request is not None else "system"
        ip = _client_ip(request)
    else:
        user, label, role, source, ip = _actor_context()
    if target is not None:
        target_type, target_id, target_ref, target_label = _target(target)
    return _create_row(
        actor=user, actor_label=label, actor_role=role, action=action,
        target_type=target_type, target_id=str(target_id or ""), target_ref=target_ref,
        target_label=target_label, changes=changes or {}, meta=jsonable(meta or {}),
        source=source, ip_address=ip,
    )


def log_update(model, pk, changes: dict, note: str = ""):
    """Record a change made with QuerySet.update() (which sends no signals).
    `changes` = {field: (before, after)}; unchanged pairs are dropped."""
    if _suspended_var.get():
        return None
    from .models import AuditLog

    diff = {k: {"before": _logged(k, b), "after": _logged(k, a)}
            for k, (b, a) in changes.items() if not _equal(b, a)}
    if not diff:
        return None
    obj = model._base_manager.filter(pk=pk).first()
    if obj is None:
        return None
    meta = {"via": "bulk update"}
    if note:
        meta["note"] = note
    _write(AuditLog.Action.UPDATE, obj, diff, meta)
    return True


def audited_update(qs, note: str = "", **values) -> int:
    """QuerySet.update() that leaves one audit entry per changed row (B13) — for bulk status
    changes that send no model signals. Rows are read and changed under the same conditions."""
    fields = list(values)
    rows = list(qs.values("pk", *fields))
    if not rows:
        return 0
    n = qs.filter(pk__in=[r["pk"] for r in rows]).update(**values)
    after = {f: (v.pk if hasattr(v, "_meta") else v) for f, v in values.items()}   # a related object → its id
    for r in rows:
        log_update(qs.model, r["pk"], {f: (r[f], after[f]) for f in fields}, note=note)
    return n
