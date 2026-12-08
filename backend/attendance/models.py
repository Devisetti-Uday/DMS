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
