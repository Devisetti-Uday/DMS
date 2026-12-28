
"""Core fixed attendance business logic, sequence validation, location check, auto-absence, and monthly summaries."""

import calendar
import hashlib
import logging
import math
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Optional
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.utils import timezone
from rest_framework import serializers

from accounts.models import Employee, Organization, OrganizationLocation
from attendance.models import (
    AttendanceDailyStatus,
    AttendanceEventType,
    AttendanceRecord,
    ManualAttendanceAudit,
    OrganizationAttendanceRule,
    OrganizationHoliday,
    OwnerNotification,
    WorkOutsideRequest,
)

IST = ZoneInfo("Asia/Kolkata")
logger = logging.getLogger(__name__)


class ConfirmationRequiredError(Exception):
    """Raised when an Owner action requires explicit user confirmation."""

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


def get_ist_now() -> datetime:
    return timezone.localtime(timezone.now())


def get_ist_today() -> date:
    return get_ist_now().date()


def get_retention_cutoff_date(today_ist: Optional[date] = None) -> date:
    """
    Calendar-month retention cutoff (exclusive):
    - On May 1 -> Feb 1 (deletes January)
    - On June 1 -> Mar 1 (deletes February)
    - On July 1 -> Apr 1 (deletes March)
    """
    d = today_ist or get_ist_today()
    total_months = d.year * 12 + (d.month - 1) - 3
    cutoff_year, cutoff_month_zero = divmod(total_months, 12)
    return date(cutoff_year, cutoff_month_zero + 1, 1)


def _month_advisory_lock_key(organization_id: int, year: int, month: int) -> int:
    """
    Deterministic signed 64-bit PostgreSQL advisory lock key scoped to
    (organization, year, month).
    """
    raw = f"dms:attendance_month:{organization_id}:{year:04d}-{month:02d}".encode("utf-8")
    return int.from_bytes(hashlib.sha256(raw).digest()[:8], "big", signed=True)


def acquire_month_attendance_lock(
    organization_id: int,
    year: int,
    month: int,
) -> None:
    """
    Acquires a PostgreSQL transaction-scoped advisory lock for
    (organization_id, year, month).

    Must be called inside transaction.atomic() and before row locks.
    On non-PostgreSQL databases, this is a no-op.
    """
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError(
            "acquire_month_attendance_lock must be called inside transaction.atomic()."
        )

    if connection.vendor == "postgresql":
        lock_key = _month_advisory_lock_key(
            organization_id,
            year,
            month,
        )
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(%s)",
                [lock_key],
            )


def format_ist_24h(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    return timezone.localtime(dt).strftime("%H:%M")


def format_ist_time(dt: Optional[datetime]) -> str:
    if dt is None:
        return "-"
    return timezone.localtime(dt).strftime("%I:%M %p")


def haversine_distance_meters(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    """Calculates great-circle distance in meters between two WGS84 coordinates."""
    earth_radius_m = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1)
        * math.cos(phi2)
        * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return earth_radius_m * c


def validate_org_location_distance(
    organization: Organization,
    latitude: float,
    longitude: float,
) -> dict:
    """Checks distance against OrganizationLocation without persisting employee GPS coordinates."""
    org_location = OrganizationLocation.objects.filter(
        organization=organization
    ).first()

    if org_location is None:
        raise serializers.ValidationError(
            "Organization reference location has not been configured by the Owner yet."
        )

    distance_m = haversine_distance_meters(
        float(latitude),
        float(longitude),
        float(org_location.latitude),
        float(org_location.longitude),
    )

    radius_m = float(
        getattr(
            settings,
            "ATTENDANCE_RADIUS_METERS",
            org_location.radius_meters or 100.0,
        )
    )

    return {
        "within_radius": distance_m <= radius_m,
        "distance_meters": round(distance_m, 2),
        "radius_meters": radius_m,
    }


def get_recorded_event_types(
    employee: Employee,
    target_date: date,
) -> set[str]:
    return set(
        AttendanceRecord.objects.filter(
            employee=employee,
            attendance_date=target_date,
        ).values_list("event_type", flat=True)
    )


def get_eligible_events(
    employee: Employee,
    target_date: date,
) -> list[str]:
    """
    Fixed sequence rules:
    1. Work Start is recorded first.
    2. Work End cannot be recorded before Work Start.
    3. Lunch End cannot be recorded before Lunch Start.
    4. Lunch Start and Lunch End are independent of Work End.
    5. Work End is allowed even if neither lunch event was recorded.
    6. Already recorded events must not be displayed again.
    """
    recorded = get_recorded_event_types(employee, target_date)

    if AttendanceEventType.WORK_START not in recorded:
        return [AttendanceEventType.WORK_START]

    eligible = []

    if AttendanceEventType.LUNCH_START not in recorded:
        eligible.append(AttendanceEventType.LUNCH_START)

    if (
        AttendanceEventType.LUNCH_START in recorded
        and AttendanceEventType.LUNCH_END not in recorded
    ):
        eligible.append(AttendanceEventType.LUNCH_END)

    if AttendanceEventType.WORK_END not in recorded:
        eligible.append(AttendanceEventType.WORK_END)

    return eligible


def validate_event_eligibility(
    employee: Employee,
    target_date: date,
    event_type: str,
) -> None:
    recorded = get_recorded_event_types(employee, target_date)

    if event_type in recorded:
        raise serializers.ValidationError(
            f"{AttendanceEventType(event_type).label} has already been recorded today."
        )

    eligible = get_eligible_events(employee, target_date)

    if event_type not in eligible:
        if (
            event_type == AttendanceEventType.WORK_END
            and AttendanceEventType.WORK_START not in recorded
        ):
            raise serializers.ValidationError(
                "Work End cannot be recorded before Work Start."
            )

        if (
            event_type == AttendanceEventType.LUNCH_END
            and AttendanceEventType.LUNCH_START not in recorded
        ):
            raise serializers.ValidationError(
                "Lunch End cannot be recorded before Lunch Start."
            )

        if (
            event_type == AttendanceEventType.LUNCH_START
            and AttendanceEventType.WORK_START not in recorded
        ):
            raise serializers.ValidationError(
                "Work Start must be recorded first."
            )

        raise serializers.ValidationError(
            "Requested attendance event is not eligible at this time."
        )


def record_official_attendance_event(
    employee: Employee,
    event_type: str,
    source: str,
    target_date: Optional[date] = None,
    recorded_at: Optional[datetime] = None,
) -> AttendanceRecord:
    """Atomically validates and inserts an official attendance record."""
    now = recorded_at or timezone.now()
    ist_date = target_date or timezone.localtime(now).date()

    with transaction.atomic():
        acquire_month_attendance_lock(
            employee.organization_id,
            ist_date.year,
            ist_date.month,
        )

        Employee.objects.select_for_update().get(pk=employee.pk)

        validate_event_eligibility(
            employee,
            ist_date,
            event_type,
        )

        try:
            record = AttendanceRecord.objects.create(
                organization=employee.organization,
                employee=employee,
                attendance_date=ist_date,
                event_type=event_type,
                source=source,
                recorded_at=now,
            )
        except IntegrityError:
            raise serializers.ValidationError(
                "Duplicate attendance event is not permitted."
            )

        if event_type == AttendanceEventType.WORK_START:
            existing_status = AttendanceDailyStatus.objects.filter(
                employee=employee,
                attendance_date=ist_date,
            ).first()

            if existing_status is None:
                AttendanceDailyStatus.objects.create(
                    organization=employee.organization,
                    employee=employee,
                    attendance_date=ist_date,
                    status=AttendanceDailyStatus.StatusChoices.PRESENT,
                    source=AttendanceDailyStatus.SourceChoices.AUTO_EVENT,
                )

            elif (
                existing_status.source
                == AttendanceDailyStatus.SourceChoices.AUTO_ABSENCE
            ):
                existing_status.status = (
                    AttendanceDailyStatus.StatusChoices.PRESENT
                )
                existing_status.source = (
                    AttendanceDailyStatus.SourceChoices.AUTO_EVENT
                )
                existing_status.marked_by = None
                existing_status.save(
                    update_fields=[
                        "status",
                        "source",
                        "marked_by",
                        "updated_at",
                    ]
                )

    return record


def process_auto_absence(
    target_date: Optional[date] = None,
    now_ist: Optional[datetime] = None,
) -> dict:
    """
    Marks employees who did not record Work Start as Full Day Absent
    after the working day ends (11:59 PM IST).

    Skips organization holidays.
    """
    current_ist = now_ist or get_ist_now()
    today_ist = current_ist.date()

    if target_date is None:
        if current_ist.time() >= time(23, 59):
            target_date = today_ist
        else:
            target_date = today_ist - timedelta(days=1)

    if target_date > today_ist:
        return {
            "target_date": str(target_date),
            "marked_absent": 0,
            "skipped_reason": "future_date",
        }

    if target_date == today_ist and current_ist.time() < time(23, 59):
        return {
            "target_date": str(target_date),
            "marked_absent": 0,
            "skipped_reason": "before_day_end_23_59_ist",
        }

    marked_count = 0
    skipped_holidays = 0

    for org in Organization.objects.filter(is_active=True):
        with transaction.atomic():
            acquire_month_attendance_lock(
                org.id,
                target_date.year,
                target_date.month,
            )

            if OrganizationHoliday.objects.filter(
                organization=org,
                holiday_date=target_date,
            ).exists():
                skipped_holidays += 1
                continue

            work_started_ids = set(
                AttendanceRecord.objects.filter(
                    organization=org,
                    attendance_date=target_date,
                    event_type=AttendanceEventType.WORK_START,
                ).values_list("employee_id", flat=True)
            )

            existing_status_ids = set(
                AttendanceDailyStatus.objects.filter(
                    organization=org,
                    attendance_date=target_date,
                ).values_list("employee_id", flat=True)
            )

            employees = (
                Employee.objects.select_for_update()
                .filter(
                    organization=org,
                    is_active=True,
                )
                .exclude(category=Employee.CategoryChoices.OWNER)
            )

            to_create = []

            for emp in employees:
                emp_created_date = timezone.localtime(emp.created_at).date()

                if emp_created_date > target_date:
                    continue

                if emp.id in work_started_ids or emp.id in existing_status_ids:
                    continue

                to_create.append(
                    AttendanceDailyStatus(
                        organization=org,
                        employee=emp,
                        attendance_date=target_date,
                        status=AttendanceDailyStatus.StatusChoices.FULL_ABSENT,
                        source=AttendanceDailyStatus.SourceChoices.AUTO_ABSENCE,
                    )
                )

            if to_create:
                AttendanceDailyStatus.objects.bulk_create(
                    to_create,
                    ignore_conflicts=True,
                )
                marked_count += len(to_create)

    return {
        "target_date": str(target_date),
        "marked_absent": marked_count,
        "skipped_holidays": skipped_holidays,
    }


def get_day_events_dict(records) -> dict:
    timings = {
        "work_start": None,
        "lunch_start": None,
        "lunch_end": None,
        "work_end": None,
    }

    key_map = {
        AttendanceEventType.WORK_START: "work_start",
        AttendanceEventType.LUNCH_START: "lunch_start",
        AttendanceEventType.LUNCH_END: "lunch_end",
        AttendanceEventType.WORK_END: "work_end",
    }

    for rec in records:
        key = key_map.get(rec.event_type)
        if key:
            timings[key] = format_ist_time(rec.recorded_at)

    return timings


def get_day_timing_sources_dict(records) -> dict:
    sources = {
        "work_start": None,
        "lunch_start": None,
        "lunch_end": None,
        "work_end": None,
    }

    key_map = {
        AttendanceEventType.WORK_START: "work_start",
        AttendanceEventType.LUNCH_START: "lunch_start",
        AttendanceEventType.LUNCH_END: "lunch_end",
        AttendanceEventType.WORK_END: "work_end",
    }

    for rec in records:
        key = key_map.get(rec.event_type)
        if key:
            sources[key] = rec.source

    return sources


def build_timings_snapshot(
    records_by_event: dict[str, AttendanceRecord],
) -> dict:
    event_keys = [
        ("work_start", AttendanceEventType.WORK_START),
        ("lunch_start", AttendanceEventType.LUNCH_START),
        ("lunch_end", AttendanceEventType.LUNCH_END),
        ("work_end", AttendanceEventType.WORK_END),
    ]

    snapshot = {}

    for key, ev in event_keys:
        rec = records_by_event.get(ev)

        if rec:
            snapshot[key] = {
                "time_24h": format_ist_24h(rec.recorded_at),
                "time_display": format_ist_time(rec.recorded_at),
                "source": rec.source,
                "source_label": rec.get_source_display(),
            }
        else:
            snapshot[key] = None

    return snapshot


def get_organization_attendance_rule(
    organization: Organization,
) -> OrganizationAttendanceRule:
    """Returns the organization's weekday deduction rules, defaulting all 7 days to Normal."""
    rule_obj, _ = OrganizationAttendanceRule.objects.get_or_create(
        organization=organization
    )
    return rule_obj


def calculate_day_attendance_values(
    *,
    day_status: Optional[AttendanceDailyStatus],
    has_work_start: bool,
    is_holiday: bool,
    deduction_multiplier: int = 1,
) -> tuple[Decimal, Decimal, str]:
    """
    Shared organization-aware calculation for monthly attendance summaries.
    Returns (present_days, absent_days, status_code):
    - Holidays -> (0.0, 0.0, "HOLIDAY") regardless of weekday double rules
    - FULL_ABSENT -> (0.0, 1.0 * deduction_multiplier, "FULL_ABSENT")
    - HALF_DAY -> (0.5, 0.5 * deduction_multiplier, "HALF_DAY")
    - PRESENT / WORK_START -> (1.0, 0.0, "PRESENT")
    - Otherwise -> (0.0, 0.0, "NONE")
    """
    if is_holiday:
        return Decimal("0.0"), Decimal("0.0"), "HOLIDAY"

    if day_status is not None:
        if day_status.status == AttendanceDailyStatus.StatusChoices.FULL_ABSENT:
            return Decimal("0.0"), Decimal("1.0") * deduction_multiplier, "FULL_ABSENT"
        if day_status.status == AttendanceDailyStatus.StatusChoices.HALF_DAY:
            return Decimal("0.5"), Decimal("0.5") * deduction_multiplier, "HALF_DAY"
        return Decimal("1.0"), Decimal("0.0"), "PRESENT"

    if has_work_start:
        return Decimal("1.0"), Decimal("0.0"), "PRESENT"

    return Decimal("0.0"), Decimal("0.0"), "NONE"


def get_monthly_attendance_summary(
    employee: Employee,
    year: int,
    month: int,
) -> dict:
    """
    Computes fixed monthly present/absent totals and detailed attendance history.

    - Full day present = 1.0
    - Half day present = 0.5; absent = 0.5 (Normal) or 1.0 (Double weekday rule)
    - Full day absent = 1.0 (Normal) or 2.0 (Double weekday rule)
    - Holidays = 0 and excluded from both totals
    """
    _, num_days = calendar.monthrange(year, month)

    start_date = date(year, month, 1)
    end_date = date(year, month, num_days)

    rule_obj = get_organization_attendance_rule(employee.organization)

    holiday_map = {
        h.holiday_date: h.title
        for h in OrganizationHoliday.objects.filter(
            organization=employee.organization,
            holiday_date__range=(start_date, end_date),
        )
    }

    records_qs = AttendanceRecord.objects.filter(
        employee=employee,
        attendance_date__range=(start_date, end_date),
    ).order_by("attendance_date", "recorded_at")

    records_by_date: dict[date, list[AttendanceRecord]] = {}

    for rec in records_qs:
        records_by_date.setdefault(rec.attendance_date, []).append(rec)

    statuses_by_date = {
        st.attendance_date: st
        for st in AttendanceDailyStatus.objects.filter(
            employee=employee,
            attendance_date__range=(start_date, end_date),
        )
    }

    all_dates = sorted(
        set(records_by_date.keys())
        | set(statuses_by_date.keys())
        | set(holiday_map.keys())
    )

    total_present = Decimal("0.0")
    total_absent = Decimal("0.0")
    history = []

    def _clean_num(val: float):
        return int(val) if val.is_integer() else round(val, 1)

    for d in all_dates:
        day_records = records_by_date.get(d, [])
        timings = get_day_events_dict(day_records)
        timing_sources = get_day_timing_sources_dict(day_records)
        st = statuses_by_date.get(d)
        is_holiday = d in holiday_map
        has_work_start = any(
            r.event_type == AttendanceEventType.WORK_START
            for r in day_records
        )
        day_rule = rule_obj.get_rule_for_date(d)
        multiplier = 2 if day_rule == OrganizationAttendanceRule.RuleChoices.DOUBLE else 1

        day_present, day_absent, day_status = calculate_day_attendance_values(
            day_status=st,
            has_work_start=has_work_start,
            is_holiday=is_holiday,
            deduction_multiplier=multiplier,
        )
        total_present += day_present
        total_absent += day_absent

        if day_status == "HOLIDAY":
            day_status_label = (
                f"Holiday ({holiday_map[d]})"
                if holiday_map[d]
                else "Holiday"
            )
            status_source = None
        elif day_status == "FULL_ABSENT":
            day_status_label = "Full Day Absent"
            status_source = st.source if st is not None else None
        elif day_status == "HALF_DAY":
            day_status_label = "Half Day"
            status_source = st.source if st is not None else None
        elif day_status == "PRESENT":
            day_status_label = "Present"
            status_source = st.source if st is not None else "AUTO_EVENT"
        else:
            day_status_label = "-"
            status_source = None

        has_manual = (
            any(
                source == AttendanceRecord.SourceChoices.MANUAL_OWNER
                for source in timing_sources.values()
            )
            or status_source == AttendanceDailyStatus.SourceChoices.MANUAL_OWNER
        )

        history.append(
            {
                "date": d.isoformat(),
                "work_start": timings["work_start"] or "-",
                "lunch_start": timings["lunch_start"] or "-",
                "lunch_end": timings["lunch_end"] or "-",
                "work_end": timings["work_end"] or "-",
                "timing_sources": timing_sources,
                "status": day_status,
                "status_label": day_status_label,
                "status_source": status_source,
                "has_manual_entries": has_manual,
                "deduction_rule": day_rule,
                "absent_days_deducted": _clean_num(float(day_absent)),
            }
        )

    return {
        "year": year,
        "month": month,
        "total_present_days": _clean_num(float(total_present)),
        "total_absent_days": _clean_num(float(total_absent)),
        "history": history,
    }


def apply_manual_attendance_entry(
    *,
    owner: Employee,
    employee: Employee,
    target_date: date,
    attendance_status: str,
    timings_input: Optional[dict[str, Optional[time]]] = None,
    confirm: bool = False,
    notes: str = "",
) -> dict:
    """
    Validates and saves Owner manual attendance timings/status for a current
    or historical date.

    Preserves QR/Work Outside records, prevents future/out-of-retention edits,
    and creates an audit trail.
    """
    if employee.is_owner:
        raise serializers.ValidationError(
            "Owner accounts are excluded from employee attendance."
        )

    if employee.organization_id != owner.organization_id:
        raise serializers.ValidationError(
            "Employee does not belong to your organization."
        )

    today_ist = get_ist_today()

    if target_date > today_ist:
        raise serializers.ValidationError(
            "Attendance cannot be recorded for future dates."
        )

    cutoff_date = get_retention_cutoff_date(today_ist)

    if target_date < cutoff_date:
        raise serializers.ValidationError(
            f"Selected date ({target_date.isoformat()}) is outside the attendance "
            f"retention window (earliest allowed date: {cutoff_date.isoformat()})."
        )

    timings_input = timings_input or {}

    event_map = {
        "work_start": AttendanceEventType.WORK_START,
        "lunch_start": AttendanceEventType.LUNCH_START,
        "lunch_end": AttendanceEventType.LUNCH_END,
        "work_end": AttendanceEventType.WORK_END,
    }

    protected_sources = {
        AttendanceRecord.SourceChoices.QR,
        AttendanceRecord.SourceChoices.WORK_OUTSIDE,
    }

    with transaction.atomic():
        acquire_month_attendance_lock(
            owner.organization_id,
            target_date.year,
            target_date.month,
        )

        if OrganizationHoliday.objects.filter(
            organization=owner.organization,
            holiday_date=target_date,
        ).exists():
            raise serializers.ValidationError(
                "Selected date is an organization holiday and cannot be marked."
            )

        Employee.objects.select_for_update().get(pk=employee.pk)

        existing_records = {
            r.event_type: r
            for r in AttendanceRecord.objects.filter(
                employee=employee,
                attendance_date=target_date,
            )
        }

        existing_status_obj = AttendanceDailyStatus.objects.filter(
            employee=employee,
            attendance_date=target_date,
        ).first()

        previous_timings = build_timings_snapshot(existing_records)

        if existing_status_obj is not None:
            previous_status = existing_status_obj.status
        elif AttendanceEventType.WORK_START in existing_records:
            previous_status = AttendanceDailyStatus.StatusChoices.PRESENT
        else:
            previous_status = "NOT_MARKED"

        target_db_status = (
            AttendanceDailyStatus.StatusChoices.PRESENT
            if attendance_status == "NORMAL"
            else attendance_status
        )

        status_changed = (
            existing_status_obj is not None
            and existing_status_obj.status != target_db_status
        )

        if attendance_status == AttendanceDailyStatus.StatusChoices.FULL_ABSENT:
            if not confirm:
                if existing_records:
                    raise ConfirmationRequiredError(
                        "Marking Full-Day Absent will clear active work timings "
                        "for this date (previous timings remain preserved in "
                        "the audit log). Confirm to continue."
                    )

                raise ConfirmationRequiredError(
                    "Please confirm marking this employee as Full-Day Absent."
                )

        elif attendance_status == AttendanceDailyStatus.StatusChoices.HALF_DAY:
            if not confirm:
                raise ConfirmationRequiredError(
                    "Please confirm marking this employee as Half-Day Absent "
                    "(0.5 present / 0.5 absent)."
                )

        elif status_changed and not confirm:
            raise ConfirmationRequiredError(
                f"Attendance status is currently "
                f"{existing_status_obj.get_status_display()}. "
                "Please confirm changing the status."
            )

        if attendance_status == AttendanceDailyStatus.StatusChoices.FULL_ABSENT:
            if any(value is not None for value in timings_input.values()):
                raise serializers.ValidationError(
                    "Work timings cannot remain active when marking Full-Day Absent."
                )

            AttendanceRecord.objects.filter(
                employee=employee,
                attendance_date=target_date,
            ).delete()

            daily_status, _ = AttendanceDailyStatus.objects.update_or_create(
                employee=employee,
                attendance_date=target_date,
                defaults={
                    "organization": owner.organization,
                    "status": AttendanceDailyStatus.StatusChoices.FULL_ABSENT,
                    "source": AttendanceDailyStatus.SourceChoices.MANUAL_OWNER,
                    "marked_by": owner,
                },
            )

            audit = ManualAttendanceAudit.objects.create(
                organization=owner.organization,
                employee=employee,
                attendance_date=target_date,
                modified_by=owner,
                operation_type=ManualAttendanceAudit.OperationChoices.FULL_ABSENT,
                previous_status=previous_status,
                new_status=daily_status.status,
                previous_timings=previous_timings,
                new_timings=build_timings_snapshot({}),
                notes=notes.strip(),
            )

            return {
                "daily_status": daily_status,
                "audit": audit,
                "records": {},
            }

        effective_times: dict[str, Optional[time]] = {}

        for key, ev_type in event_map.items():
            existing_rec = existing_records.get(ev_type)

            if existing_rec and existing_rec.source in protected_sources:
                existing_t = (
                    timezone.localtime(existing_rec.recorded_at)
                    .time()
                    .replace(second=0, microsecond=0)
                )

                if key in timings_input:
                    submitted_t = timings_input[key]

                    if submitted_t is None:
                        raise serializers.ValidationError(
                            f"Cannot delete {existing_rec.get_source_display()}-verified "
                            f"{existing_rec.get_event_type_display()}."
                        )

                    if submitted_t != existing_t:
                        raise serializers.ValidationError(
                            f"Cannot overwrite {existing_rec.get_source_display()}-verified "
                            f"{existing_rec.get_event_type_display()} "
                            f"({existing_t.strftime('%H:%M')}). "
                            "Only missing or manually recorded timings can be edited."
                        )

                effective_times[key] = existing_t

            else:
                if key in timings_input:
                    effective_times[key] = timings_input[key]

                elif existing_rec is not None:
                    effective_times[key] = (
                        timezone.localtime(existing_rec.recorded_at)
                        .time()
                        .replace(second=0, microsecond=0)
                    )

                else:
                    effective_times[key] = None

        ws = effective_times["work_start"]
        ls = effective_times["lunch_start"]
        le = effective_times["lunch_end"]
        we = effective_times["work_end"]

        if we is not None and ws is None:
            raise serializers.ValidationError(
                "Work End cannot be recorded before Work Start."
            )

        if ls is not None and ws is None:
            raise serializers.ValidationError(
                "Work Start must be recorded before Lunch Start."
            )

        if le is not None and ls is None:
            raise serializers.ValidationError(
                "Lunch End cannot be recorded before Lunch Start."
            )

        if ws is not None and we is not None and we < ws:
            raise serializers.ValidationError(
                "Work End cannot be earlier than Work Start."
            )

        if ls is not None and le is not None and le < ls:
            raise serializers.ValidationError(
                "Lunch End cannot be earlier than Lunch Start."
            )

        if ws is not None and ls is not None and ls < ws:
            raise serializers.ValidationError(
                "Lunch Start cannot be earlier than Work Start."
            )

        if le is not None and we is not None and we < le:
            raise serializers.ValidationError(
                "Work End cannot be earlier than Lunch End."
            )

        if attendance_status == "NORMAL" and ws is None:
            raise serializers.ValidationError(
                "Enter at least Work Start for Normal Attendance, or choose "
                "Full-Day Absent / Half-Day Absent."
            )

        for key, ev_type in event_map.items():
            existing_rec = existing_records.get(ev_type)

            if existing_rec and existing_rec.source in protected_sources:
                continue

            desired_t = effective_times[key]

            if desired_t is None:
                if existing_rec is not None:
                    existing_rec.delete()

            else:
                recorded_dt = datetime.combine(
                    target_date,
                    desired_t,
                    tzinfo=IST,
                )

                if existing_rec is not None:
                    existing_rec.recorded_at = recorded_dt
                    existing_rec.source = (
                        AttendanceRecord.SourceChoices.MANUAL_OWNER
                    )
                    existing_rec.save(
                        update_fields=["recorded_at", "source"]
                    )

                else:
                    AttendanceRecord.objects.create(
                        organization=owner.organization,
                        employee=employee,
                        attendance_date=target_date,
                        event_type=ev_type,
                        source=AttendanceRecord.SourceChoices.MANUAL_OWNER,
                        recorded_at=recorded_dt,
                    )

        if attendance_status == AttendanceDailyStatus.StatusChoices.HALF_DAY:
            daily_status, _ = AttendanceDailyStatus.objects.update_or_create(
                employee=employee,
                attendance_date=target_date,
                defaults={
                    "organization": owner.organization,
                    "status": AttendanceDailyStatus.StatusChoices.HALF_DAY,
                    "source": AttendanceDailyStatus.SourceChoices.MANUAL_OWNER,
                    "marked_by": owner,
                },
            )

            op_type = ManualAttendanceAudit.OperationChoices.HALF_DAY

        else:
            if (
                existing_status_obj is not None
                and existing_status_obj.status
                == AttendanceDailyStatus.StatusChoices.PRESENT
                and existing_status_obj.source
                == AttendanceDailyStatus.SourceChoices.AUTO_EVENT
            ):
                daily_status = existing_status_obj

            else:
                daily_status, _ = AttendanceDailyStatus.objects.update_or_create(
                    employee=employee,
                    attendance_date=target_date,
                    defaults={
                        "organization": owner.organization,
                        "status": AttendanceDailyStatus.StatusChoices.PRESENT,
                        "source": AttendanceDailyStatus.SourceChoices.MANUAL_OWNER,
                        "marked_by": owner,
                    },
                )

            op_type = ManualAttendanceAudit.OperationChoices.MANUAL_TIMING

        updated_records = {
            r.event_type: r
            for r in AttendanceRecord.objects.filter(
                employee=employee,
                attendance_date=target_date,
            )
        }

        audit = ManualAttendanceAudit.objects.create(
            organization=owner.organization,
            employee=employee,
            attendance_date=target_date,
            modified_by=owner,
            operation_type=op_type,
            previous_status=previous_status,
            new_status=daily_status.status,
            previous_timings=previous_timings,
            new_timings=build_timings_snapshot(updated_records),
            notes=notes.strip(),
        )

        return {
            "daily_status": daily_status,
            "audit": audit,
            "records": updated_records,
        }


def create_work_outside_notifications(
    wo_req: WorkOutsideRequest,
) -> list[OwnerNotification]:
    """Creates one persistent unread notification per active Owner (idempotent)."""
    owners = Employee.objects.filter(
        organization=wo_req.organization,
        category=Employee.CategoryChoices.OWNER,
        is_active=True,
    )

    event_label = AttendanceEventType(wo_req.event_type).label

    submitted_ist = timezone.localtime(
        wo_req.requested_at
    ).strftime("%Y-%m-%d %I:%M %p IST")

    title = f"Outside-Work Request: {wo_req.employee.name}"

    message = (
        f"{wo_req.employee.name} requested {event_label} "
        f"(Work Outside) on {submitted_ist}."
    )

    if wo_req.reason:
        message = f"{message} Reason: {wo_req.reason}"

    created_list = []

    for owner in owners:
        notif, _ = OwnerNotification.objects.get_or_create(
            recipient=owner,
            work_outside_request=wo_req,
            defaults={
                "organization": wo_req.organization,
                "notification_type": (
                    OwnerNotification.NotificationTypeChoices.WORK_OUTSIDE_REQUEST
                ),
                "title": title,
                "message": message,
                "employee_name": wo_req.employee.name,
                "reason": wo_req.reason,
                "request_status": wo_req.status,
                "is_read": False,
                "is_handled": False,
            },
        )

        created_list.append(notif)

    return created_list


def sync_notifications_on_work_outside_decision(
    wo_req: WorkOutsideRequest,
    actor: Employee,
) -> int:
    """Marks all Owner notifications for a handled request as read and handled."""
    now = timezone.now()

    notifs = OwnerNotification.objects.filter(
        work_outside_request=wo_req
    )

    updated = 0

    for notif in notifs:
        notif.request_status = wo_req.status
        notif.is_handled = True
        notif.handled_at = now
        notif.handled_by = actor

        if not notif.is_read:
            notif.is_read = True
            notif.read_at = now

        notif.save(
            update_fields=[
                "request_status",
                "is_handled",
                "handled_at",
                "handled_by",
                "is_read",
                "read_at",
            ]
        )

        updated += 1

    return updated


def _delete_expired_month_records(
    organization_id: int,
    start_date: date,
    end_date: date,
    has_audit_table: bool,
) -> dict[str, int]:
    """
    Permanently deletes eligible attendance-related records for one
    organization/month inside an active transaction.

    OwnerNotification.work_outside_request uses on_delete=SET_NULL, so
    Owner notification history is preserved while expired attendance data
    is removed.
    """
    records_qs = AttendanceRecord.objects.filter(
        organization_id=organization_id,
        attendance_date__range=(start_date, end_date),
    )
    statuses_qs = AttendanceDailyStatus.objects.filter(
        organization_id=organization_id,
        attendance_date__range=(start_date, end_date),
    )
    requests_qs = WorkOutsideRequest.objects.filter(
        organization_id=organization_id,
        attendance_date__range=(start_date, end_date),
    )
    audits_qs = (
        ManualAttendanceAudit.objects.filter(
            organization_id=organization_id,
            attendance_date__range=(start_date, end_date),
        )
        if has_audit_table
        else None
    )

    _, rec_deleted = records_qs.delete()
    _, status_deleted = statuses_qs.delete()
    _, req_deleted = requests_qs.delete()
    audit_count = 0
    if audits_qs is not None:
        _, audit_deleted = audits_qs.delete()
        audit_count = audit_deleted.get(ManualAttendanceAudit._meta.label, 0)

    return {
        "records": rec_deleted.get(AttendanceRecord._meta.label, 0),
        "statuses": status_deleted.get(AttendanceDailyStatus._meta.label, 0),
        "requests": req_deleted.get(WorkOutsideRequest._meta.label, 0),
        "audits": audit_count,
    }


def purge_expired_attendance(
    now_ist: Optional[datetime] = None,
    dry_run: bool = False,
) -> dict:
    """
    Permanently deletes attendance-related records strictly older than the
    calendar-month retention cutoff (evaluated in Asia/Kolkata IST).

    Deletes atomically per (organization, year, month) while holding the
    month advisory lock so concurrent writes are serialized and any failure
    rolls back cleanly for safe retries.
    """
    current_ist = now_ist or get_ist_now()
    today_ist = current_ist.date()
    cutoff_exclusive_date = get_retention_cutoff_date(today_ist)

    rec_qs = AttendanceRecord.objects.filter(
        attendance_date__lt=cutoff_exclusive_date
    )
    status_qs = AttendanceDailyStatus.objects.filter(
        attendance_date__lt=cutoff_exclusive_date
    )
    wo_qs = WorkOutsideRequest.objects.filter(
        attendance_date__lt=cutoff_exclusive_date
    )

    has_audit_table = (
        ManualAttendanceAudit._meta.db_table
        in connection.introspection.table_names()
    )
    audit_qs = (
        ManualAttendanceAudit.objects.filter(
            attendance_date__lt=cutoff_exclusive_date
        )
        if has_audit_table
        else ManualAttendanceAudit.objects.none()
    )

    org_months: set[tuple[int, int, int]] = set()
    for qs in (rec_qs, status_qs, wo_qs, audit_qs):
        for org_id, attendance_date in qs.values_list(
            "organization_id", "attendance_date"
        ).distinct():
            org_months.add(
                (org_id, attendance_date.year, attendance_date.month)
            )

    affected_months = sorted(
        {f"{year:04d}-{month:02d}" for _, year, month in org_months}
    )

    rec_count = rec_qs.count()
    status_count = status_qs.count()
    wo_count = wo_qs.count()
    audit_count = audit_qs.count()
    total_affected = rec_count + status_count + wo_count + audit_count

    logger.info(
        "Attendance retention cleanup started (dry_run=%s, evaluated_date=%s, "
        "cutoff_exclusive_date=%s, affected_months=%s, eligible_records=%d, "
        "eligible_daily_statuses=%d, eligible_work_outside_requests=%d, "
        "eligible_manual_audits=%d, total_eligible=%d)",
        dry_run,
        today_ist.isoformat(),
        cutoff_exclusive_date.isoformat(),
        ", ".join(affected_months) if affected_months else "none",
        rec_count,
        status_count,
        wo_count,
        audit_count,
        total_affected,
    )

    if dry_run:
        return {
            "dry_run": True,
            "evaluated_date": today_ist.isoformat(),
            "cutoff_exclusive_date": cutoff_exclusive_date.isoformat(),
            "affected_months": affected_months,
            "deleted_records": 0,
            "deleted_daily_statuses": 0,
            "deleted_work_outside_requests": 0,
            "deleted_manual_audits": 0,
            "would_delete_records": rec_count,
            "would_delete_daily_statuses": status_count,
            "would_delete_work_outside_requests": wo_count,
            "would_delete_manual_audits": audit_count,
            "total_affected_records": total_affected,
            "errors": [],
        }

    deleted_records = 0
    deleted_statuses = 0
    deleted_requests = 0
    deleted_audits = 0
    errors: list[dict[str, str | int]] = []

    for org_id, year, month in sorted(org_months):
        _, num_days = calendar.monthrange(year, month)
        start_date = date(year, month, 1)
        end_date = date(year, month, num_days)
        month_label = f"{year:04d}-{month:02d}"

        try:
            with transaction.atomic():
                acquire_month_attendance_lock(org_id, year, month)
                counts = _delete_expired_month_records(
                    organization_id=org_id,
                    start_date=start_date,
                    end_date=end_date,
                    has_audit_table=has_audit_table,
                )
        except Exception as exc:
            logger.exception(
                "Attendance retention cleanup failed for org_id=%s month=%s; "
                "transaction rolled back and can be safely retried.",
                org_id,
                month_label,
            )
            errors.append(
                {
                    "organization_id": org_id,
                    "month": month_label,
                    "error": str(exc),
                }
            )
            continue

        deleted_records += counts["records"]
        deleted_statuses += counts["statuses"]
        deleted_requests += counts["requests"]
        deleted_audits += counts["audits"]

        logger.info(
            "Attendance retention cleanup deleted org_id=%s month=%s "
            "(records=%d, daily_statuses=%d, work_outside_requests=%d, manual_audits=%d)",
            org_id,
            month_label,
            counts["records"],
            counts["statuses"],
            counts["requests"],
            counts["audits"],
        )

    logger.info(
        "Attendance retention cleanup finished (evaluated_date=%s, "
        "cutoff_exclusive_date=%s, deleted_records=%d, deleted_daily_statuses=%d, "
        "deleted_work_outside_requests=%d, deleted_manual_audits=%d, errors=%d)",
        today_ist.isoformat(),
        cutoff_exclusive_date.isoformat(),
        deleted_records,
        deleted_statuses,
        deleted_requests,
        deleted_audits,
        len(errors),
    )

    return {
        "dry_run": False,
        "evaluated_date": today_ist.isoformat(),
        "cutoff_exclusive_date": cutoff_exclusive_date.isoformat(),
        "affected_months": affected_months,
        "deleted_records": deleted_records,
        "deleted_daily_statuses": deleted_statuses,
        "deleted_work_outside_requests": deleted_requests,
        "deleted_manual_audits": deleted_audits,
        "would_delete_records": rec_count,
        "would_delete_daily_statuses": status_count,
        "would_delete_work_outside_requests": wo_count,
        "would_delete_manual_audits": audit_count,
        "total_affected_records": total_affected,
        "errors": errors,
    }
