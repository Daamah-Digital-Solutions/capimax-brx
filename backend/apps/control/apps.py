from django.apps import AppConfig


class ControlConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.control"
    label = "control"
    verbose_name = "Control Center"

    def ready(self):
        from . import signals  # noqa: F401 — audit + ledger projectors
