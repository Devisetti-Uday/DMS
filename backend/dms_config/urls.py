"""Root URL configuration for DMS."""

from django.conf import settings
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path


def health_check(request):
    return JsonResponse({"status": "ok", "service": "dms-backend", "timezone": settings.TIME_ZONE})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/health/", health_check, name="health-check"),
    path("api/v1/auth/", include("accounts.urls_auth")),
    path("api/v1/employees/", include("accounts.urls_employees")),
    path("api/v1/organizations/", include("accounts.urls_organizations")),
    path("api/v1/attendance/", include("attendance.urls")),
]
