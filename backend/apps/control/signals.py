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
