"""Control Center signal wiring: the audit log (DF-14) listens to every model save/delete."""
from django.db.models.signals import post_delete, post_save, pre_save

from . import audit

pre_save.connect(audit.on_pre_save, dispatch_uid="control_audit_pre_save")
post_save.connect(audit.on_post_save, dispatch_uid="control_audit_post_save")
post_delete.connect(audit.on_post_delete, dispatch_uid="control_audit_post_delete")

# DF-04: keep the platform ledger (revenue · client money · payables) in step with its sources.
from django.db.models.signals import post_delete as _post_delete  # noqa: E402

from . import platform_ledger  # noqa: E402

post_save.connect(platform_ledger.on_saved, dispatch_uid="control_platform_ledger_saved")
_post_delete.connect(platform_ledger.on_saved, dispatch_uid="control_platform_ledger_deleted")

# DF-07: USD value, rate and rate date stamped on every completed payment.
from . import fx  # noqa: E402

post_save.connect(fx.on_payment_saved, sender="payments.Payment", dispatch_uid="control_fx_payment")

# DF-03/05/08/11/12 record linking (apps/control/linking.py).
from . import linking  # noqa: E402

pre_save.connect(linking.certificate_pre_save, sender="certificates.Certificate", dispatch_uid="control_cert_link")
pre_save.connect(linking.ticket_pre_save, sender="support.SupportTicket", dispatch_uid="control_ticket_close")
post_save.connect(linking.ticket_message_saved, sender="support.SupportTicketMessage", dispatch_uid="control_ticket_first_response")
for _m in ("wallets.Deposit", "wallets.Withdrawal", "lp.LPTransaction"):
    pre_save.connect(linking.bank_money_pre_save, sender=_m, dispatch_uid=f"control_bank_account_{_m}")
post_save.connect(linking.withdrawal_saved, sender="wallets.Withdrawal", dispatch_uid="control_withdrawal_saved")
post_save.connect(linking.commission_saved, sender="broker.BrokerCommission", dispatch_uid="control_commission_saved")
pre_save.connect(linking.price_pre_save, sender="properties.PropertyPrice", dispatch_uid="control_price_effective")
post_save.connect(linking.property_saved, sender="properties.Property", dispatch_uid="control_property_parties")

# C13 — retention: archived documents are never deleted inside the retention period.
from django.db.models.signals import pre_delete as _pre_delete  # noqa: E402

from .archive import guard_retention  # noqa: E402

_pre_delete.connect(guard_retention, sender="control.ArchivedDocument", dispatch_uid="control_archive_retention")
pre_save.connect(linking.user_pre_save, sender="core.User", dispatch_uid="control_user_is_test")

# A property renamed (English or Arabic) is named correctly at once, not after the name cache expires.
from .datasets import base as _ds_base  # noqa: E402


def _property_names_changed(sender, **kwargs):
    _ds_base.forget_property_names()


post_save.connect(_property_names_changed, sender="properties.Property", dispatch_uid="control_property_names")
post_delete.connect(_property_names_changed, sender="properties.Property", dispatch_uid="control_property_names_del")


# M15-C3: a user's groups and Django permissions are many-to-many — a save never carries them, so their
# changes are audited here (who gained or lost which group or permission, before and after).
from django.db.models.signals import m2m_changed  # noqa: E402


def _user_privileges_changed(sender, instance, action, pk_set, model, reverse, **kwargs):
    if action not in ("post_add", "post_remove", "post_clear") or reverse:
        return
    from django.contrib.auth.models import Group, Permission

    from .models import AuditLog

    field = _M2M_FIELD.get(sender)
    if field is None:
        return
    def names(pks):
        if model is Group:
            return sorted(Group.objects.filter(pk__in=pks).values_list("name", flat=True))
        return sorted(f"{a}.{c}" for a, c in Permission.objects.filter(pk__in=pks)
                      .values_list("content_type__app_label", "codename"))
    now = names(getattr(instance, field).values_list("pk", flat=True))
    changed = names(pk_set or ())
    if action == "post_add":
        before = sorted(set(now) - set(changed))
    elif action == "post_remove":
        before = sorted(set(now) | set(changed))
    else:
        before = getattr(instance, "_audit_m2m_before", {}).get(field, [])
    if before == now:
        return
    audit.log_event(AuditLog.Action.UPDATE, target=instance, changes={field: {"before": before, "after": now}},
                    meta={"note": f"{field} changed"})


def _user_privileges_before_clear(sender, instance, action, model, reverse, **kwargs):
    if action != "pre_clear" or reverse:
        return
    from django.contrib.auth.models import Group, Permission

    field = _M2M_FIELD.get(sender)
    if field is None:
        return
    rel = getattr(instance, field)
    if model is Group:
        names = sorted(rel.values_list("name", flat=True))
    else:
        names = sorted(f"{a}.{c}" for a, c in rel.values_list("content_type__app_label", "codename"))
    instance._audit_m2m_before = {**getattr(instance, "_audit_m2m_before", {}), field: names}


_M2M_FIELD: dict = {}


def _wire_user_privileges():
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Group

    User = get_user_model()
    # a group's own permissions too: adding a permission to a group grants it to every member
    _M2M_FIELD.update({User.groups.through: "groups", User.user_permissions.through: "user_permissions",
                       Group.permissions.through: "permissions"})
    for through in _M2M_FIELD:
        m2m_changed.connect(_user_privileges_before_clear, sender=through,
                            dispatch_uid=f"control_audit_m2m_pre_{through._meta.label_lower}")
        m2m_changed.connect(_user_privileges_changed, sender=through,
                            dispatch_uid=f"control_audit_m2m_{through._meta.label_lower}")


_wire_user_privileges()
