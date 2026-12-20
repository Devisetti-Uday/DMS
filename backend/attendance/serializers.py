"""Serializers for Attendance, QR/Location Verification, Work Outside, Monitoring, and Holidays."""

from django.utils import timezone
from rest_framework import serializers

from attendance.models import (
    AttendanceArchiveExport,
    AttendanceDailyStatus,
    AttendanceEventType,
    AttendanceRecord,
    ManualAttendanceAudit,
    OrganizationAttendanceRule,
    OrganizationHoliday,
    OwnerNotification,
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
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")

    def validate_reason(self, value):
        return (value or "").strip()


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
            "reason",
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


class OwnerNotificationSerializer(serializers.ModelSerializer):
    request_id = serializers.IntegerField(source="work_outside_request_id", read_only=True, allow_null=True)
    event_type = serializers.SerializerMethodField()
    event_type_display = serializers.SerializerMethodField()
    request_submitted_date_ist = serializers.SerializerMethodField()
    request_submitted_time_ist = serializers.SerializerMethodField()
    created_at_ist = serializers.SerializerMethodField()

    class Meta:
        model = OwnerNotification
        fields = [
            "id",
            "notification_type",
            "title",
            "message",
            "request_id",
            "employee_name",
            "event_type",
            "event_type_display",
            "reason",
            "request_status",
            "is_read",
            "read_at",
            "is_handled",
            "handled_at",
            "request_submitted_date_ist",
            "request_submitted_time_ist",
            "created_at",
            "created_at_ist",
        ]

    def get_event_type(self, obj):
        if obj.work_outside_request:
            return obj.work_outside_request.event_type
        return None

    def get_event_type_display(self, obj):
        if obj.work_outside_request:
            return obj.work_outside_request.get_event_type_display()
        return None

    def get_request_submitted_date_ist(self, obj):
        if obj.work_outside_request and obj.work_outside_request.requested_at:
            return timezone.localtime(obj.work_outside_request.requested_at).strftime("%Y-%m-%d")
        return None

    def get_request_submitted_time_ist(self, obj):
        if obj.work_outside_request and obj.work_outside_request.requested_at:
            return format_ist_time(obj.work_outside_request.requested_at)
        return None

    def get_created_at_ist(self, obj):
        return timezone.localtime(obj.created_at).strftime("%Y-%m-%d %I:%M %p")


class AttendanceArchiveExportSerializer(serializers.ModelSerializer):
    email_status_display = serializers.CharField(source="get_email_status_display", read_only=True)
    created_at_ist = serializers.SerializerMethodField()

    class Meta:
        model = AttendanceArchiveExport
        fields = [
            "id",
            "report_year",
            "report_month",
            "file_name",
            "file_size_bytes",
            "employee_count",
            "attendance_record_count",
            "email_destination",
            "email_status",
            "email_status_display",
            "email_sent_at",
            "archive_verified",
            "db_deleted",
            "db_deleted_at",
            "failure_details",
            "created_at_ist",
        ]

    def get_created_at_ist(self, obj):
        return timezone.localtime(obj.created_at).strftime("%Y-%m-%d %I:%M %p")


class OrganizationAttendanceRuleSerializer(serializers.ModelSerializer):
    rules = serializers.SerializerMethodField()
    updated_by_name = serializers.CharField(source="updated_by.name", read_only=True, default=None)

    class Meta:
        model = OrganizationAttendanceRule
        fields = [
            "rules",
            "monday",
            "tuesday",
            "wednesday",
            "thursday",
            "friday",
            "saturday",
            "sunday",
            "updated_by_name",
            "updated_at",
        ]

    def get_rules(self, obj):
        return obj.as_rules_dict()


class OrganizationAttendanceRuleUpdateSerializer(serializers.Serializer):
    """Validates weekday names (monday..sunday) and rule choices (NORMAL / DOUBLE)."""

    rules = serializers.DictField(child=serializers.CharField(), required=False)

    def validate(self, attrs):
        raw_input = self.initial_data
        if not isinstance(raw_input, dict):
            raise serializers.ValidationError("Request body must be a JSON object.")

        if "rules" in raw_input:
            raw_rules = raw_input.get("rules")
            if not isinstance(raw_rules, dict) or not raw_rules:
                raise serializers.ValidationError({"rules": "Provide a non-empty dictionary of weekday rules."})
        else:
            raw_rules = {
                k: v for k, v in raw_input.items() if k != "csrfmiddlewaretoken"
            }
            if not raw_rules:
                raise serializers.ValidationError("Provide at least one weekday rule to update.")

        valid_weekdays = set(OrganizationAttendanceRule.WEEKDAY_FIELDS)
        valid_rules = set(OrganizationAttendanceRule.RuleChoices.values)
        normalized: dict[str, str] = {}

        for raw_day, raw_rule in raw_rules.items():
            if not isinstance(raw_day, str):
                raise serializers.ValidationError("Weekday names must be strings.")
            day_key = raw_day.strip().lower()
            if day_key not in valid_weekdays:
                raise serializers.ValidationError(
                    {day_key or "weekday": f"Invalid weekday '{raw_day}'. Expected one of monday..sunday."}
                )
            if not isinstance(raw_rule, str):
                raise serializers.ValidationError({day_key: "Rule value must be 'NORMAL' or 'DOUBLE'."})
            rule_val = raw_rule.strip().upper()
            if rule_val not in valid_rules:
                raise serializers.ValidationError(
                    {day_key: f"Invalid rule '{raw_rule}'. Allowed values are NORMAL and DOUBLE."}
                )
            if day_key in normalized and normalized[day_key] != rule_val:
                raise serializers.ValidationError({day_key: "Conflicting duplicate weekday entries."})
            normalized[day_key] = rule_val

        return {"rules": normalized}
