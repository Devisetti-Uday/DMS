from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from accounts.models import (
    AuthSession,
    DeviceInstallation,
    Employee,
    Organization,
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


@admin.register(Employee)
class EmployeeAdmin(BaseUserAdmin):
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
