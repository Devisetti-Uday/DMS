"""Serializers for Attendance, QR/Location Verification, Work Outside, Monitoring, and Holidays."""

from django.utils import timezone
from rest_framework import serializers

from attendance.models import (
    AttendanceDailyStatus,
    AttendanceEventType,
    AttendanceRecord,
    ManualAttendanceAudit,
    OrganizationHoliday,
    WorkOutsideRequest,
)
from attendance.services import format_ist_time


class LocationCheckSerializer(serializers.Serializer):
    latitude = serializers.FloatField(min_value=-90.0, max_value=90.0)
    longitude = serializers.FloatField(min_value=-180.0, max_value=180.0)


class QRVerifySerializer(LocationCheckSerializer):
    qr_token = serializers.CharField(max_length=128)


class QRSubmitSerializer(QRVerifySerializer):
    event_type = serializers.ChoiceField(choices=AttendanceEventType.choices)


class WorkOutsideCreateSerializer(serializers.Serializer):
    event_type = serializers.ChoiceField(choices=AttendanceEventType.choices)


class WorkOutsideRequestSerializer(serializers.ModelSerializer):
    employee_id = serializers.IntegerField(source="employee.id", read_only=True)
    employee_name = serializers.CharField(source="employee.name", read_only=True)
    event_type_display = serializers.CharField(source="get_event_type_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    requested_time_ist = serializers.SerializerMethodField()
    requested_date_ist = serializers.SerializerMethodField()

    class Meta:
        model = WorkOutsideRequest
        fields = [
            "id",
            "employee_id",
            "employee_name",
            "attendance_date",
            "event_type",
            "event_type_display",
            "status",
            "status_display",
            "requested_at",
            "requested_date_ist",
            "requested_time_ist",
            "reviewed_at",
        ]

    def get_requested_time_ist(self, obj):
        return format_ist_time(obj.requested_at)

    def get_requested_date_ist(self, obj):
        return timezone.localtime(obj.requested_at).strftime("%Y-%m-%d")


class AttendanceRecordSerializer(serializers.ModelSerializer):
    event_type_display = serializers.CharField(source="get_event_type_display", read_only=True)
    recorded_time_ist = serializers.SerializerMethodField()

    class Meta:
        model = AttendanceRecord
        fields = [
            "id",
            "attendance_date",
            "event_type",
            "event_type_display",
            "source",
            "recorded_at",
            "recorded_time_ist",
        ]

    def get_recorded_time_ist(self, obj):
        return format_ist_time(obj.recorded_at)


class ManualAbsenceSerializer(serializers.Serializer):
    employee_id = serializers.IntegerField()
    date = serializers.DateField(required=False)
    status = serializers.ChoiceField(
        choices=[
            AttendanceDailyStatus.StatusChoices.FULL_ABSENT,
            AttendanceDailyStatus.StatusChoices.HALF_DAY,
        ]
    )


class OrganizationHolidaySerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(source="created_by.name", read_only=True, default=None)

    class Meta:
        model = OrganizationHoliday
        fields = ["id", "holiday_date", "title", "created_by_name", "created_at"]


class OrganizationHolidayCreateSerializer(serializers.Serializer):
    holiday_date = serializers.DateField()
    title = serializers.CharField(max_length=150, required=False, allow_blank=True, default="Organization Holiday")

    def validate_title(self, value):
        cleaned = (value or "").strip()
        return cleaned or "Organization Holiday"


class ManualAttendanceEntrySerializer(serializers.Serializer):
    employee_id = serializers.IntegerField()
    date = serializers.DateField()
    attendance_status = serializers.ChoiceField(
        choices=[
            ("NORMAL", "Normal Attendance"),
            (AttendanceDailyStatus.StatusChoices.FULL_ABSENT, "Full-Day Absent"),
            (AttendanceDailyStatus.StatusChoices.HALF_DAY, "Half-Day Absent"),
        ]
    )
    work_start = serializers.TimeField(
        required=False, allow_null=True, input_formats=["%H:%M", "%H:%M:%S"]
    )
    lunch_start = serializers.TimeField(
        required=False, allow_null=True, input_formats=["%H:%M", "%H:%M:%S"]
    )
    lunch_end = serializers.TimeField(
        required=False, allow_null=True, input_formats=["%H:%M", "%H:%M:%S"]
    )
    work_end = serializers.TimeField(
        required=False, allow_null=True, input_formats=["%H:%M", "%H:%M:%S"]
    )
    confirm = serializers.BooleanField(required=False, default=False)
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class ManualAttendanceAuditSerializer(serializers.ModelSerializer):
    employee_id = serializers.IntegerField(source="employee.id", read_only=True)
    employee_name = serializers.CharField(source="employee.name", read_only=True)
    modified_by_name = serializers.CharField(source="modified_by.name", read_only=True, default=None)
    operation_type_display = serializers.CharField(source="get_operation_type_display", read_only=True)
    modified_at_ist = serializers.SerializerMethodField()

    class Meta:
        model = ManualAttendanceAudit
        fields = [
            "id",
            "employee_id",
            "employee_name",
            "attendance_date",
            "modified_by_name",
            "modified_at",
            "modified_at_ist",
            "operation_type",
            "operation_type_display",
            "previous_status",
            "new_status",
            "previous_timings",
            "new_timings",
            "notes",
        ]

    def get_modified_at_ist(self, obj):
        return timezone.localtime(obj.modified_at).strftime("%Y-%m-%d %I:%M %p")
