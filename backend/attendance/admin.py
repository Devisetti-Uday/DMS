from django.contrib import admin
from attendance.models import (
    AttendanceDailyStatus,
    AttendanceRecord,
    OrganizationHoliday,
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
