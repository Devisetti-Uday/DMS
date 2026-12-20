"""Root URL configuration for DMS."""

from django.conf import settings
from django.contrib import admin
from django.db import connection
from django.http import JsonResponse
from django.urls import include, path


def health_check(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        return JsonResponse(
            {"status": "error", "service": "dms-backend", "database": "unavailable"},
            status=503,
        )
    return JsonResponse(
        {
            "status": "ok",
            "service": "dms-backend",
            "database": "ok",
            "timezone": settings.TIME_ZONE,
        }
    )


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/health/", health_check, name="health-check"),
    path("api/v1/auth/", include("accounts.urls_auth")),
    path("api/v1/employees/", include("accounts.urls_employees")),
    path("api/v1/organizations/", include("accounts.urls_organizations")),
    path("api/v1/attendance/", include("attendance.urls")),
    path("api/v1/app/", include("accounts.urls_app")),
]
