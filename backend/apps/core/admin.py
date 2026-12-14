"""
Django admin for the user/profile foundation. SPEC §3.0 — admin is the product's
sole back-office surface, and (GOVERNING PRINCIPLES) an exception handler, not a
required step in any flow.
"""
from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin as DjangoGroupAdmin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.models import Group
from django.utils.translation import gettext_lazy as _

from .models import Profile, User


class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False
    verbose_name_plural = "Profile"
    # role + role_status ARE editable here — admin is the only place they may change
    # (SPEC §5). Flipping role_status to "active" is the manual exception path that
    # verification webhooks automate in a later phase (DECISIONS.md: automation-first).
    fields = (
        "full_name",
        "phone",
        "avatar_url",
        "is_us_citizen",
        "role",
        "role_status",
        "role_verified_at",
    )
    # Audit stamp — auto-set when role_status becomes active (see Profile.save).
    readonly_fields = ("role_verified_at",)


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    """Email-login user admin (no username). SPEC §3.13."""

    inlines = [ProfileInline]
    ordering = ("-date_joined",)
    list_display = ("email", "is_email_verified", "is_staff", "is_active", "date_joined")
    list_filter = ("is_staff", "is_active", "is_email_verified", "is_superuser")
    search_fields = ("email",)
    readonly_fields = ("date_joined", "last_login")

    # M15-C5: a superuser acts as the general manager (full access, approves anything). Only a superuser
    # grants superuser status, groups or Django permissions — otherwise any staff member allowed to change
    # users could make themselves (or a colleague) a superuser and approve their own requests.
    PRIVILEGE_FIELDS = ("is_superuser", "groups", "user_permissions")

    def get_readonly_fields(self, request, obj=None):
        ro = list(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            ro += [f for f in (*self.PRIVILEGE_FIELDS, "is_staff") if f not in ro]
        return ro

    # ...nor changes a superuser's account: setting its password or its e-mail (the login) would be signing
    # in as the general manager. The password form checks this same permission.
    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.is_superuser and not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.is_superuser and not request.user.is_superuser:
            return False
        return super().has_delete_permission(request, obj)

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (_("Status"), {"fields": ("is_email_verified",)}),
        (
            _("Permissions"),
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        (_("Important dates"), {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "password1", "password2", "is_staff", "is_active"),
            },
        ),
    )


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    """SPEC §3.0: list_display / list_filter / search_fields for profiles."""

    list_display = ("user", "full_name", "role", "role_status", "phone")
    list_filter = ("role", "role_status")
    search_fields = ("full_name", "user__email", "phone")
    autocomplete_fields = ("user",)
    readonly_fields = ("role_verified_at",)


# M15-C5: a group's permissions are granted to all its members — only a superuser manages groups, so no
# staff member can give themselves (through a group they belong to) a permission their role does not hold.
admin.site.unregister(Group)


@admin.register(Group)
class GroupAdmin(DjangoGroupAdmin):
    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
