from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.db import transaction
from django.utils import timezone
from accounts.models import (
    AppRelease,
    AuthSession,
    DeviceInstallation,
    Employee,
    Organization,
    OrganizationEmailConfig,
    OrganizationLocation,
    OrganizationQR,
)


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "code", "is_active", "created_at")
    search_fields = ("name", "code")
    prepopulated_fields = {"code": ("name",)}


@admin.register(OrganizationLocation)
class OrganizationLocationAdmin(admin.ModelAdmin):
    list_display = ("organization", "latitude", "longitude", "radius_meters", "updated_at")


@admin.register(OrganizationQR)
class OrganizationQRAdmin(admin.ModelAdmin):
    list_display = ("organization", "version", "qr_token", "updated_at")


@admin.action(description="Reset device binding and revoke active sessions")
def reset_device_binding_action(modeladmin, request, queryset):
    now = timezone.now()
    total_sessions = 0
    total_devices = 0
    with transaction.atomic():
        for employee in queryset:
            total_sessions += AuthSession.objects.filter(employee=employee, is_active=True).update(
                is_active=False,
                logged_out_at=now,
            )
            deleted_count, _ = DeviceInstallation.objects.filter(employee=employee).delete()
            total_devices += deleted_count
    modeladmin.message_user(
        request,
        f"Revoked {total_sessions} active session(s) and released {total_devices} device binding(s).",
        level=messages.SUCCESS,
    )


@admin.register(Employee)
class EmployeeAdmin(BaseUserAdmin):
    actions = [reset_device_binding_action]
    list_display = ("id", "name", "mobile_number", "organization", "category", "is_active")
    list_filter = ("organization", "category", "is_active")
    search_fields = ("name", "mobile_number", "username")
    ordering = ("organization", "name")
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Personal Info", {"fields": ("organization", "name", "mobile_number", "category")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("username", "organization", "name", "mobile_number", "category", "password1", "password2"),
            },
        ),
    )


@admin.register(DeviceInstallation)
class DeviceInstallationAdmin(admin.ModelAdmin):
    list_display = ("employee", "organization", "installation_uuid", "device_name", "last_seen_at")
    search_fields = ("employee__name", "installation_uuid")


@admin.register(AuthSession)
class AuthSessionAdmin(admin.ModelAdmin):
    list_display = ("employee", "organization", "is_active", "created_at", "expires_at")
    list_filter = ("is_active", "organization")


@admin.register(OrganizationEmailConfig)
class OrganizationEmailConfigAdmin(admin.ModelAdmin):
    list_display = ("organization", "email", "is_verified", "verified_at", "updated_at")
    list_filter = ("is_verified",)


@admin.register(AppRelease)
class AppReleaseAdmin(admin.ModelAdmin):
    list_display = ("version_name", "version_code", "minimum_supported_version_code", "is_mandatory", "is_active", "released_at")
    list_filter = ("is_mandatory", "is_active")
