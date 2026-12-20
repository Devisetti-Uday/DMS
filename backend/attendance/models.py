
"""Attendance, Work Outside Requests, Daily Status, and Organization Holidays Models."""

from django.db import models
from django.db.models import Q

from accounts.models import Employee, Organization


class AttendanceEventType(models.TextChoices):
    WORK_START = "WORK_START", "Work Start"
    LUNCH_START = "LUNCH_START", "Lunch Start"
    LUNCH_END = "LUNCH_END", "Lunch End"
    WORK_END = "WORK_END", "Work End"


class AttendanceRecord(models.Model):
    """Official timestamped attendance event (never stores GPS coordinates)."""

    class SourceChoices(models.TextChoices):
        QR = "QR", "QR Scan"
        WORK_OUTSIDE = "WORK_OUTSIDE", "Work Outside"
        MANUAL_OWNER = "MANUAL_OWNER", "Manual (Owner)"

    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="attendance_records",
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="attendance_records",
    )
    attendance_date = models.DateField(db_index=True)
    event_type = models.CharField(max_length=20, choices=AttendanceEventType.choices)
    source = models.CharField(max_length=20, choices=SourceChoices.choices, default=SourceChoices.QR)
    recorded_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["attendance_date", "recorded_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "attendance_date", "event_type"],
                name="uniq_attendance_employee_date_event",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "attendance_date"]),
            models.Index(fields=["employee", "attendance_date"]),
        ]

    def __str__(self):
        return f"{self.employee.name} - {self.attendance_date} - {self.event_type}"


class AttendanceDailyStatus(models.Model):
    """Daily present/half-day/full-absent state (auto or Owner manual override)."""

    class StatusChoices(models.TextChoices):
        PRESENT = "PRESENT", "Present"
        HALF_DAY = "HALF_DAY", "Half Day Absent"
        FULL_ABSENT = "FULL_ABSENT", "Full Day Absent"

    class SourceChoices(models.TextChoices):
        AUTO_EVENT = "AUTO_EVENT", "Attendance Recorded"
        MANUAL_OWNER = "MANUAL_OWNER", "Marked by Owner"
        AUTO_ABSENCE = "AUTO_ABSENCE", "Automatic Absence"

    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="daily_attendance_statuses",
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="daily_attendance_statuses",
    )
    attendance_date = models.DateField(db_index=True)
    status = models.CharField(max_length=20, choices=StatusChoices.choices)
    source = models.CharField(max_length=20, choices=SourceChoices.choices)
    marked_by = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="manual_attendance_marks",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-attendance_date", "employee__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "attendance_date"],
                name="uniq_daily_status_employee_date",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "attendance_date", "status"]),
        ]

    def __str__(self):
        return f"{self.employee.name} - {self.attendance_date} - {self.status}"


class WorkOutsideRequest(models.Model):
    """Pending/Approved/Rejected Work Outside attendance request."""

    class StatusChoices(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="work_outside_requests",
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="work_outside_requests",
    )
    attendance_date = models.DateField(db_index=True)
    event_type = models.CharField(max_length=20, choices=AttendanceEventType.choices)
    status = models.CharField(
        max_length=20,
        choices=StatusChoices.choices,
        default=StatusChoices.PENDING,
        db_index=True,
    )
    requested_at = models.DateTimeField()
    reason = models.CharField(max_length=255, blank=True, default="")
    reviewed_by = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_work_outside_requests",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-requested_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "attendance_date", "event_type"],
                condition=Q(status="PENDING"),
                name="uniq_pending_work_outside_employee_date_event",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "status", "-requested_at"]),
            models.Index(fields=["employee", "attendance_date"]),
        ]

    def __str__(self):
        return f"WorkOutside({self.employee.name}, {self.attendance_date}, {self.event_type}, {self.status})"


class OrganizationHoliday(models.Model):
    """Owner-managed organization-wide holiday dates."""

    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="holidays",
    )
    holiday_date = models.DateField(db_index=True)
    title = models.CharField(max_length=150, blank=True, default="Organization Holiday")
    created_by = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_holidays",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["holiday_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "holiday_date"],
                name="uniq_org_holiday_date",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "holiday_date"]),
        ]

    def __str__(self):
        return f"{self.organization.name} - {self.holiday_date} ({self.title})"


class ManualAttendanceAudit(models.Model):
    """Immutable audit log for every Owner manual attendance entry or status change."""

    class OperationChoices(models.TextChoices):
        MANUAL_TIMING = "MANUAL_TIMING", "Manual Timing Entry"
        FULL_ABSENT = "FULL_ABSENT", "Full-Day Absent"
        HALF_DAY = "HALF_DAY", "Half-Day Absent"

    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="manual_attendance_audits",
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="manual_attendance_audits",
    )
    attendance_date = models.DateField(db_index=True)
    modified_by = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="performed_attendance_audits",
    )
    modified_at = models.DateTimeField(auto_now_add=True)
    operation_type = models.CharField(max_length=20, choices=OperationChoices.choices)
    previous_status = models.CharField(max_length=20, blank=True, default="")
    new_status = models.CharField(max_length=20)
    previous_timings = models.JSONField(default=dict)
    new_timings = models.JSONField(default=dict)
    notes = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        ordering = ["-modified_at"]
        indexes = [
            models.Index(fields=["organization", "attendance_date"]),
            models.Index(fields=["employee", "attendance_date"]),
        ]

    def __str__(self):
        return f"Audit({self.employee.name}, {self.attendance_date}, {self.operation_type})"


class OwnerNotification(models.Model):
    """Persistent PostgreSQL-backed notification for organization Owners (extensible to FCM push later)."""

    class NotificationTypeChoices(models.TextChoices):
        WORK_OUTSIDE_REQUEST = "WORK_OUTSIDE_REQUEST", "Work Outside Request"

    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="owner_notifications",
    )
    recipient = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    work_outside_request = models.ForeignKey(
        WorkOutsideRequest,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
    )
    notification_type = models.CharField(
        max_length=32,
        choices=NotificationTypeChoices.choices,
        default=NotificationTypeChoices.WORK_OUTSIDE_REQUEST,
    )
    title = models.CharField(max_length=200)
    message = models.TextField(blank=True, default="")
    employee_name = models.CharField(max_length=150)
    reason = models.CharField(max_length=255, blank=True, default="")
    request_status = models.CharField(max_length=20, default=WorkOutsideRequest.StatusChoices.PENDING)
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    is_handled = models.BooleanField(default=False, db_index=True)
    handled_at = models.DateTimeField(null=True, blank=True)
    handled_by = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="handled_notifications",
    )
    push_dispatched_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["recipient", "work_outside_request"],
                condition=Q(work_outside_request__isnull=False),
                name="uniq_owner_notif_recipient_request",
            ),
        ]
        indexes = [
            models.Index(fields=["recipient", "is_read", "-created_at"]),
            models.Index(fields=["organization", "-created_at"]),
        ]

    def __str__(self):
        return f"Notification({self.recipient.name}, {self.title}, read={self.is_read})"


class AttendanceArchiveExport(models.Model):
    """Tracks monthly archive verification, email delivery, and database deletion."""

    class EmailStatusChoices(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PROCESSING = "PROCESSING", "Processing"
        SENT = "SENT", "Sent"
        FAILED = "FAILED", "Failed"
        MISSING_OR_UNVERIFIED = "MISSING_OR_UNVERIFIED", "Missing or Unverified Email"

    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="archive_exports",
    )
    report_year = models.PositiveIntegerField()
    report_month = models.PositiveSmallIntegerField()
    file_name = models.CharField(max_length=255)
    file_sha256 = models.CharField(max_length=64, blank=True, default="")
    file_size_bytes = models.PositiveIntegerField(default=0)
    employee_count = models.PositiveIntegerField(default=0)
    attendance_record_count = models.PositiveIntegerField(default=0)
    daily_status_count = models.PositiveIntegerField(default=0)
    manual_audit_count = models.PositiveIntegerField(default=0)
    work_outside_request_count = models.PositiveIntegerField(default=0)
    total_present_days_sum = models.DecimalField(max_digits=10, decimal_places=1, default=0)
    total_absent_days_sum = models.DecimalField(max_digits=10, decimal_places=1, default=0)
    email_destination = models.EmailField(max_length=254, blank=True, default="")
    email_status = models.CharField(
        max_length=32,
        choices=EmailStatusChoices.choices,
        default=EmailStatusChoices.PENDING,
    )
    email_sent_at = models.DateTimeField(null=True, blank=True)
    archive_verified = models.BooleanField(default=False)
    db_deleted = models.BooleanField(default=False)
    db_deleted_at = models.DateTimeField(null=True, blank=True)
    failure_details = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-report_year", "-report_month", "organization__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "report_year", "report_month"],
                name="uniq_org_archive_year_month",
            ),
            models.CheckConstraint(
                condition=Q(report_month__gte=1, report_month__lte=12),
                name="valid_archive_report_month",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "report_year", "report_month"]),
            models.Index(fields=["email_status", "db_deleted"]),
        ]

    def __str__(self):
        return f"Archive({self.organization.name}, {self.report_year}-{self.report_month:02d}, deleted={self.db_deleted})"


class OrganizationAttendanceRule(models.Model):
    """Organization-specific weekday absence deduction multiplier rules (Normal=1x, Double=2x)."""

    class RuleChoices(models.TextChoices):
        NORMAL = "NORMAL", "Normal"
        DOUBLE = "DOUBLE", "Double"

    WEEKDAY_FIELDS = (
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
    )

    organization = models.OneToOneField(
        Organization,
        on_delete=models.CASCADE,
        related_name="attendance_rule",
    )
    monday = models.CharField(max_length=10, choices=RuleChoices.choices, default=RuleChoices.NORMAL)
    tuesday = models.CharField(max_length=10, choices=RuleChoices.choices, default=RuleChoices.NORMAL)
    wednesday = models.CharField(max_length=10, choices=RuleChoices.choices, default=RuleChoices.NORMAL)
    thursday = models.CharField(max_length=10, choices=RuleChoices.choices, default=RuleChoices.NORMAL)
    friday = models.CharField(max_length=10, choices=RuleChoices.choices, default=RuleChoices.NORMAL)
    saturday = models.CharField(max_length=10, choices=RuleChoices.choices, default=RuleChoices.NORMAL)
    sunday = models.CharField(max_length=10, choices=RuleChoices.choices, default=RuleChoices.NORMAL)
    updated_by = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_attendance_rules",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["organization__name"]

    def get_rule_for_date(self, target_date) -> str:
        """Returns RuleChoices value ('NORMAL' or 'DOUBLE') for the date's weekday (Mon=0..Sun=6)."""
        field_name = self.WEEKDAY_FIELDS[target_date.weekday()]
        return getattr(self, field_name, self.RuleChoices.NORMAL)

    def get_multiplier_for_date(self, target_date) -> int:
        return 2 if self.get_rule_for_date(target_date) == self.RuleChoices.DOUBLE else 1

    def as_rules_dict(self) -> dict[str, str]:
        return {day: getattr(self, day) for day in self.WEEKDAY_FIELDS}

    def __str__(self):
        double_days = [d.capitalize() for d in self.WEEKDAY_FIELDS if getattr(self, d) == self.RuleChoices.DOUBLE]
        summary = ", ".join(double_days) if double_days else "All Normal"
        return f"AttendanceRule({self.organization.name}: {summary})"
