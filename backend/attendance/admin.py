from django.contrib import admin
from attendance.models import (
    AttendanceArchiveExport,
    AttendanceDailyStatus,
    AttendanceRecord,
    ManualAttendanceAudit,
    OrganizationAttendanceRule,
    OrganizationHoliday,
    OwnerNotification,
    WorkOutsideRequest,
)


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):
    list_display = ("employee", "organization", "attendance_date", "event_type", "source", "recorded_at")
    list_filter = ("organization", "attendance_date", "event_type", "source")


@admin.register(AttendanceDailyStatus)
class AttendanceDailyStatusAdmin(admin.ModelAdmin):
    list_display = ("employee", "organization", "attendance_date", "status", "source", "marked_by")
    list_filter = ("organization", "attendance_date", "status", "source")


@admin.register(WorkOutsideRequest)
class WorkOutsideRequestAdmin(admin.ModelAdmin):
    list_display = ("employee", "organization", "attendance_date", "event_type", "status", "requested_at")
    list_filter = ("organization", "status", "attendance_date")


@admin.register(OrganizationHoliday)
class OrganizationHolidayAdmin(admin.ModelAdmin):
    list_display = ("organization", "holiday_date", "title", "created_by")
    list_filter = ("organization", "holiday_date")


@admin.register(ManualAttendanceAudit)
class ManualAttendanceAuditAdmin(admin.ModelAdmin):
    list_display = ("employee", "organization", "attendance_date", "operation_type", "previous_status", "new_status", "modified_by", "modified_at")
    list_filter = ("organization", "operation_type", "attendance_date")


@admin.register(OwnerNotification)
class OwnerNotificationAdmin(admin.ModelAdmin):
    list_display = ("recipient", "organization", "employee_name", "request_status", "is_read", "is_handled", "created_at")
    list_filter = ("organization", "is_read", "is_handled", "request_status")


@admin.register(AttendanceArchiveExport)
class AttendanceArchiveExportAdmin(admin.ModelAdmin):
    list_display = ("organization", "report_year", "report_month", "file_name", "email_status", "archive_verified", "db_deleted", "created_at")
    list_filter = ("organization", "email_status", "archive_verified", "db_deleted")


@admin.register(OrganizationAttendanceRule)
class OrganizationAttendanceRuleAdmin(admin.ModelAdmin):
    list_display = (
        "organization",
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
        "updated_by",
        "updated_at",
    )
