"""Core fixed attendance business logic, sequence validation, location check, auto-absence, and monthly summaries."""

import calendar
import math
from datetime import date, datetime, time, timedelta
from typing import Optional

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import serializers

from accounts.models import Employee, Organization, OrganizationLocation
from attendance.models import (
    AttendanceDailyStatus,
    AttendanceEventType,
    AttendanceRecord,
    OrganizationHoliday,
    WorkOutsideRequest,
)


def get_ist_now() -> datetime:
    return timezone.localtime(timezone.now())


def get_ist_today() -> date:
    return get_ist_now().date()


def format_ist_time(dt: Optional[datetime]) -> str:
    if dt is None:
        return "-"
    return timezone.localtime(dt).strftime("%I:%M %p")


def haversine_distance_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculates great-circle distance in meters between two WGS84 coordinates."""
    earth_radius_m = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return earth_radius_m * c


def validate_org_location_distance(organization: Organization, latitude: float, longitude: float) -> dict:
    """Checks distance against OrganizationLocation without ever persisting employee GPS coordinates."""
    org_location = OrganizationLocation.objects.filter(organization=organization).first()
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
    radius_m = float(getattr(settings, "ATTENDANCE_RADIUS_METERS", org_location.radius_meters or 100.0))
    return {
        "within_radius": distance_m <= radius_m,
        "distance_meters": round(distance_m, 2),
        "radius_meters": radius_m,
    }


def get_recorded_event_types(employee: Employee, target_date: date) -> set[str]:
    return set(
        AttendanceRecord.objects.filter(
            employee=employee,
            attendance_date=target_date,
        ).values_list("event_type", flat=True)
    )


def get_eligible_events(employee: Employee, target_date: date) -> list[str]:
    """
    Fixed sequence rules (Original §6 & A1 §3):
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


def validate_event_eligibility(employee: Employee, target_date: date, event_type: str) -> None:
    recorded = get_recorded_event_types(employee, target_date)
    if event_type in recorded:
        raise serializers.ValidationError(f"{AttendanceEventType(event_type).label} has already been recorded today.")

    eligible = get_eligible_events(employee, target_date)
    if event_type not in eligible:
        if event_type == AttendanceEventType.WORK_END and AttendanceEventType.WORK_START not in recorded:
            raise serializers.ValidationError("Work End cannot be recorded before Work Start.")
        if event_type == AttendanceEventType.LUNCH_END and AttendanceEventType.LUNCH_START not in recorded:
            raise serializers.ValidationError("Lunch End cannot be recorded before Lunch Start.")
        if event_type == AttendanceEventType.LUNCH_START and AttendanceEventType.WORK_START not in recorded:
            raise serializers.ValidationError("Work Start must be recorded first.")
        raise serializers.ValidationError("Requested attendance event is not eligible at this time.")


def record_official_attendance_event(
    employee: Employee,
    event_type: str,
    source: str,
    target_date: Optional[date] = None,
    recorded_at: Optional[datetime] = None,
) -> AttendanceRecord:
    """Atomically validates and inserts an official attendance record with server IST date/time."""
    now = recorded_at or timezone.now()
    ist_date = target_date or timezone.localtime(now).date()

    with transaction.atomic():
        # Lock employee row to serialize concurrent attendance submissions
        Employee.objects.select_for_update().get(pk=employee.pk)
        validate_event_eligibility(employee, ist_date, event_type)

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
            raise serializers.ValidationError("Duplicate attendance event is not permitted.")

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
            elif existing_status.source == AttendanceDailyStatus.SourceChoices.AUTO_ABSENCE:
                existing_status.status = AttendanceDailyStatus.StatusChoices.PRESENT
                existing_status.source = AttendanceDailyStatus.SourceChoices.AUTO_EVENT
                existing_status.marked_by = None
                existing_status.save(update_fields=["status", "source", "marked_by", "updated_at"])

    return record


def process_auto_absence(target_date: Optional[date] = None, now_ist: Optional[datetime] = None) -> dict:
    """
    Marks employees who did not record Work Start as Full Day Absent after the working day ends (11:59 PM IST).
    Skips organization holidays and never marks the current day absent before 23:59 IST.
    """
    current_ist = now_ist or get_ist_now()
    today_ist = current_ist.date()

    if target_date is None:
        # Before 23:59 IST, process yesterday; at/after 23:59 IST, process today
        if current_ist.time() >= time(23, 59):
            target_date = today_ist
        else:
            target_date = today_ist - timedelta(days=1)

    if target_date > today_ist:
        return {"target_date": str(target_date), "marked_absent": 0, "skipped_reason": "future_date"}

    if target_date == today_ist and current_ist.time() < time(23, 59):
        return {
            "target_date": str(target_date),
            "marked_absent": 0,
            "skipped_reason": "before_day_end_23_59_ist",
        }

    marked_count = 0
    skipped_holidays = 0

    for org in Organization.objects.filter(is_active=True):
        if OrganizationHoliday.objects.filter(organization=org, holiday_date=target_date).exists():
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

        employees = Employee.objects.filter(organization=org, is_active=True)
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
            AttendanceDailyStatus.objects.bulk_create(to_create, ignore_conflicts=True)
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


def get_monthly_attendance_summary(employee: Employee, year: int, month: int) -> dict:
    """
    Computes fixed monthly present/absent totals and detailed attendance history table:
    - Full day present = 1.0
    - Half day present = 0.5 (and 0.5 absent)
    - Full day absent = 1.0 absent
    - Holidays = 0 (excluded from both totals)
    - Missing lunch timings never penalize present-day count
    """
    _, num_days = calendar.monthrange(year, month)
    start_date = date(year, month, 1)
    end_date = date(year, month, num_days)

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
        set(records_by_date.keys()) | set(statuses_by_date.keys()) | set(holiday_map.keys())
    )

    total_present = 0.0
    total_absent = 0.0
    history = []

    for d in all_dates:
        day_records = records_by_date.get(d, [])
        timings = get_day_events_dict(day_records)

        if d in holiday_map:
            day_status = "HOLIDAY"
            day_status_label = f"Holiday ({holiday_map[d]})" if holiday_map[d] else "Holiday"
        else:
            st = statuses_by_date.get(d)
            has_work_start = any(r.event_type == AttendanceEventType.WORK_START for r in day_records)

            if st is not None:
                if st.status == AttendanceDailyStatus.StatusChoices.FULL_ABSENT:
                    total_absent += 1.0
                    day_status = "FULL_ABSENT"
                    day_status_label = "Full Day Absent"
                elif st.status == AttendanceDailyStatus.StatusChoices.HALF_DAY:
                    total_present += 0.5
                    total_absent += 0.5
                    day_status = "HALF_DAY"
                    day_status_label = "Half Day"
                else:
                    total_present += 1.0
                    day_status = "PRESENT"
                    day_status_label = "Present"
            elif has_work_start:
                total_present += 1.0
                day_status = "PRESENT"
                day_status_label = "Present"
            else:
                # Only lunch or unexpected record without work start (should not happen via API)
                day_status = "NONE"
                day_status_label = "-"

        history.append(
            {
                "date": d.isoformat(),
                "work_start": timings["work_start"] or "-",
                "lunch_start": timings["lunch_start"] or "-",
                "lunch_end": timings["lunch_end"] or "-",
                "work_end": timings["work_end"] or "-",
                "status": day_status,
                "status_label": day_status_label,
            }
        )

    def _clean_num(val: float):
        return int(val) if val.is_integer() else round(val, 1)

    return {
        "year": year,
        "month": month,
        "total_present_days": _clean_num(total_present),
        "total_absent_days": _clean_num(total_absent),
        "history": history,
    }


def purge_expired_attendance(now_ist: Optional[datetime] = None) -> dict:
    """
    Deletes attendance data using the fixed calendar-month retention rule:
    - January records deleted on May 1 (cutoff < Feb 1)
    - February records deleted on June 1 (cutoff < Mar 1)
    - March records deleted on July 1 (cutoff < Apr 1)
    Continues the same 4-calendar-month pattern year-round (never a rolling 90-day cutoff).
    """
    current_ist = now_ist or get_ist_now()
    today_ist = current_ist.date()

    total_months = today_ist.year * 12 + (today_ist.month - 1) - 3
    cutoff_year, cutoff_month_zero = divmod(total_months, 12)
    cutoff_exclusive_date = date(cutoff_year, cutoff_month_zero + 1, 1)

    with transaction.atomic():
        deleted_records, _ = AttendanceRecord.objects.filter(
            attendance_date__lt=cutoff_exclusive_date
        ).delete()
        deleted_statuses, _ = AttendanceDailyStatus.objects.filter(
            attendance_date__lt=cutoff_exclusive_date
        ).delete()
        deleted_work_outside, _ = WorkOutsideRequest.objects.filter(
            attendance_date__lt=cutoff_exclusive_date
        ).delete()

    return {
        "evaluated_date": today_ist.isoformat(),
        "cutoff_exclusive_date": cutoff_exclusive_date.isoformat(),
        "deleted_records": deleted_records,
        "deleted_daily_statuses": deleted_statuses,
        "deleted_work_outside_requests": deleted_work_outside,
    }
