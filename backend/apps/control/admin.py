from django.contrib import admin

from .models import ContractCheck


@admin.register(ContractCheck)
class ContractCheckAdmin(admin.ModelAdmin):
    """The audit-report reference of each property contract is entered here (C14); the chain
    fields are read-only — they come from the contract itself (nightly reconciliation)."""

    list_display = ("token", "audit_report_ref", "paused", "onchain_supply", "checked_at", "check_error")
    readonly_fields = ("token", "paused", "has_pause_switch", "onchain_supply", "max_supply", "checked_at",
                       "check_error", "updated_at")
    fields = ("token", "audit_report_ref", "audit_report_url") + readonly_fields[1:]

    def has_add_permission(self, request):
        return False  # one per deployed contract, created by the reconciliation
