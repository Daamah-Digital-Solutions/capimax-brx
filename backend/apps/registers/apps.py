from django.apps import AppConfig


class RegistersConfig(AppConfig):
    """The Control Center's financial, technical and ownership registers (client request 2026-12):
    provider fees & subscriptions, technical assets & renewals, expenses & their documents, and the
    ownership & rights register — with their documents, approvals, alerts and reports."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.registers"
    label = "registers"
    verbose_name = "Control Center registers"
