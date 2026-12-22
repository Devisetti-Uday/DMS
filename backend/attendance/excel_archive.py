"""Generates and validates 4-sheet business-ready monthly attendance Excel (.xlsx) workbooks."""

import calendar
import io
import json
import re
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db.models import Q
from django.utils import timezone
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from accounts.models import Employee, Organization
from attendance.models import (
    AttendanceDailyStatus,
    AttendanceEventType,
    AttendanceRecord,
    ManualAttendanceAudit,
    OrganizationHoliday,
    WorkOutsideRequest,
)
from attendance.services import (
    calculate_day_attendance_values,
    format_ist_time,
    get_day_events_dict,
    get_organization_attendance_rule,
)

IST = ZoneInfo("Asia/Kolkata")

SHEET_SUMMARY = "Monthly Summary"
SHEET_DAILY = "Daily Attendance"
SHEET_AUDITS = "Manual Attendance Changes"
SHEET_OUTSIDE = "Outside Work Requests"

_HEADER_FILL = PatternFill(start_color="1D4ED8", end_color="1D4ED8", fill_type="solid")
_SUBHEADER_FILL = PatternFill(start_color="EFF6FF", end_color="EFF6FF", fill_type="solid")
_TOTAL_FILL = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)
_TITLE_FONT = Font(color="0F172A", bold=True, size=13)
_BOLD_FONT = Font(color="0F172A", bold=True, size=11)
_THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)


def build_safe_archive_filename(organization_name: str, year: int, month: int) -> str:
    month_name = calendar.month_name[month]
    safe_org = re.sub(r"[^A-Za-z0-9]+", "_", (organization_name or "Organization").strip()).strip("_")
    safe_org = safe_org or "Organization"
    return f"DMS_Attendance_{safe_org}_{month_name}_{year}.xlsx"


def _format_timings_summary(timings_json: dict) -> str:
    if not timings_json:
        return "-"
    parts = []
    labels = [
        ("work_start", "Work Start"),
        ("lunch_start", "Lunch Start"),
        ("lunch_end", "Lunch End"),
        ("work_end", "Work End"),
    ]
    for key, label in labels:
        item = timings_json.get(key)
        if isinstance(item, dict) and item.get("time_display"):
            src = item.get("source_label") or item.get("source") or ""
            parts.append(f"{label}: {item['time_display']}" + (f" ({src})" if src else ""))
    return " | ".join(parts) if parts else "-"


def _apply_header_and_banner(ws, title: str, subtitle: str, headers: list[str], header_row: int = 4):
    ws.cell(row=1, column=1, value=title).font = _TITLE_FONT
    ws.cell(row=2, column=1, value=subtitle).font = Font(color="475569", italic=True, size=10)
    for col_idx in range(1, len(headers) + 1):
        ws.cell(row=1, column=col_idx).fill = _SUBHEADER_FILL
        ws.cell(row=2, column=col_idx).fill = _SUBHEADER_FILL

    for col_idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=header_row, column=col_idx, value=header)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.border = _THIN_BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    ws.freeze_panes = f"A{header_row + 1}"


def _auto_fit_columns(ws, min_width: int = 14, max_width: int = 48):
    for col_cells in ws.columns:
        col_letter = get_column_letter(col_cells[0].column)
        max_len = 0
        for cell in col_cells:
            if cell.row in (1, 2):
                continue
            val = str(cell.value or "")
            max_len = max(max_len, len(val))
        ws.column_dimensions[col_letter].width = max(min_width, min(max_len + 4, max_width))


def generate_monthly_attendance_workbook(organization: Organization, year: int, month: int) -> tuple[bytes, dict]:
    """
    Generates a 4-sheet Excel workbook for (organization, year, month) strictly in Asia/Kolkata IST.
    Excludes OWNER accounts and reads existing data without modifying or deleting anything.
    """
    _, num_days = calendar.monthrange(year, month)
    start_date = date(year, month, 1)
    end_date = date(year, month, num_days)
    month_label = f"{calendar.month_name[month]} {year}"

    holidays = {
        h.holiday_date: h.title
        for h in OrganizationHoliday.objects.filter(
            organization=organization,
            holiday_date__range=(start_date, end_date),
        )
    }
    total_holidays = len(holidays)

    records_qs = (
        AttendanceRecord.objects.filter(
            organization=organization,
            attendance_date__range=(start_date, end_date),
        )
        .exclude(employee__category=Employee.CategoryChoices.OWNER)
        .select_related("employee")
        .order_by("employee__name", "attendance_date", "recorded_at")
    )
    statuses_qs = (
        AttendanceDailyStatus.objects.filter(
            organization=organization,
            attendance_date__range=(start_date, end_date),
        )
        .exclude(employee__category=Employee.CategoryChoices.OWNER)
        .select_related("employee")
    )
    audits_qs = (
        ManualAttendanceAudit.objects.filter(
            organization=organization,
            attendance_date__range=(start_date, end_date),
        )
        .exclude(employee__category=Employee.CategoryChoices.OWNER)
        .select_related("employee", "modified_by")
        .order_by("attendance_date", "modified_at")
    )
    wo_qs = (
        WorkOutsideRequest.objects.filter(
            organization=organization,
            attendance_date__range=(start_date, end_date),
        )
        .exclude(employee__category=Employee.CategoryChoices.OWNER)
        .select_related("employee", "reviewed_by")
        .order_by("attendance_date", "requested_at")
    )

    records_list = list(records_qs)
    statuses_list = list(statuses_qs)
    audits_list = list(audits_qs)
    wo_list = list(wo_qs)

    involved_emp_ids = (
        {r.employee_id for r in records_list}
        | {s.employee_id for s in statuses_list}
        | {a.employee_id for a in audits_list}
        | {w.employee_id for w in wo_list}
    )

    # Include active non-Owner employees created on/before end_date plus any inactive employees with data in month
    month_end_dt = datetime(end_date.year, end_date.month, end_date.day, 23, 59, 59, tzinfo=IST)
    employees = list(
        Employee.objects.filter(organization=organization)
        .exclude(category=Employee.CategoryChoices.OWNER)
        .filter(Q(id__in=involved_emp_ids) | Q(is_active=True, created_at__lte=month_end_dt))
        .distinct()
        .order_by("name", "id")
    )

    records_by_emp_date: dict[tuple[int, date], list[AttendanceRecord]] = {}
    for rec in records_list:
        records_by_emp_date.setdefault((rec.employee_id, rec.attendance_date), []).append(rec)

    status_by_emp_date: dict[tuple[int, date], AttendanceDailyStatus] = {
        (st.employee_id, st.attendance_date): st for st in statuses_list
    }

    wb = Workbook()

    # =========================================================
    # Sheet 1: Monthly Summary
    # =========================================================
    ws_summary = wb.active
    ws_summary.title = SHEET_SUMMARY
    summary_headers = [
        "Employee Name",
        "Employee Category",
        "Total Present Days",
        "Total Absent Days",
        "Total Half Days",
        "Total Holidays",
        "Monthly Attendance Summary",
    ]
    _apply_header_and_banner(
        ws_summary,
        title=f"{organization.name} - Monthly Attendance Summary",
        subtitle=f"Reporting Month: {month_label} (IST) | Generated: {timezone.localtime(timezone.now()).strftime('%Y-%m-%d %I:%M %p IST')}",
        headers=summary_headers,
    )

    total_present_all = Decimal("0.0")
    total_absent_all = Decimal("0.0")
    total_half_days_all = 0
    daily_rows: list[list[str]] = []
    rule_obj = get_organization_attendance_rule(organization)

    row_idx = 5
    for emp in employees:
        emp_dates = sorted(
            {d for (eid, d) in records_by_emp_date.keys() if eid == emp.id}
            | {d for (eid, d) in status_by_emp_date.keys() if eid == emp.id}
            | set(holidays.keys())
        )
        emp_present = Decimal("0.0")
        emp_absent = Decimal("0.0")
        emp_half = 0

        for d in emp_dates:
            day_recs = records_by_emp_date.get((emp.id, d), [])
            st = status_by_emp_date.get((emp.id, d))
            timings = get_day_events_dict(day_recs)
            has_work_start = any(r.event_type == AttendanceEventType.WORK_START for r in day_recs)
            multiplier = rule_obj.get_multiplier_for_date(d)

            day_present, day_absent, day_status = calculate_day_attendance_values(
                day_status=st,
                has_work_start=has_work_start,
                is_holiday=(d in holidays),
                deduction_multiplier=multiplier,
            )
            emp_present += day_present
            emp_absent += day_absent
            if day_status == "HALF_DAY":
                emp_half += 1

            if day_status == "HOLIDAY":
                status_label = f"Holiday ({holidays[d]})" if holidays[d] else "Holiday"
                source_label = "Organization Holiday"
            elif day_status == "FULL_ABSENT":
                status_label = "Full Day Absent"
                source_label = st.get_source_display() if st is not None else "-"
            elif day_status == "HALF_DAY":
                status_label = "Half Day Absent"
                source_label = st.get_source_display() if st is not None else "-"
            elif day_status == "PRESENT":
                status_label = "Present"
                if st is not None:
                    source_label = st.get_source_display()
                else:
                    ws_rec = next(r for r in day_recs if r.event_type == AttendanceEventType.WORK_START)
                    source_label = ws_rec.get_source_display()
            else:
                status_label = "Not Marked"
                source_label = "-"

            # Include non-holiday rows with records/statuses, plus holiday rows
            if day_recs or st is not None or d in holidays:
                rec_sources = sorted({r.get_source_display() for r in day_recs})
                effective_source = ", ".join(rec_sources) if rec_sources else source_label
                daily_rows.append(
                    [
                        emp.name,
                        d.isoformat(),
                        timings["work_start"] or "-",
                        timings["lunch_start"] or "-",
                        timings["lunch_end"] or "-",
                        timings["work_end"] or "-",
                        status_label,
                        effective_source,
                    ]
                )

        total_present_all += emp_present
        total_absent_all += emp_absent
        total_half_days_all += emp_half

        summary_text = (
            f"Present: {float(emp_present):g} | Absent: {float(emp_absent):g} "
            f"| Half Days: {emp_half} | Holidays: {total_holidays}"
        )
        vals = [
            emp.name,
            emp.get_category_display(),
            float(emp_present),
            float(emp_absent),
            emp_half,
            total_holidays,
            summary_text,
        ]
        for col_idx, val in enumerate(vals, start=1):
            c = ws_summary.cell(row=row_idx, column=col_idx, value=val)
            c.border = _THIN_BORDER
            if col_idx in (3, 4, 5, 6):
                c.alignment = Alignment(horizontal="right")
        row_idx += 1

    # Total row on Sheet 1
    total_vals = [
        "TOTAL",
        f"{len(employees)} Employee(s)",
        float(total_present_all),
        float(total_absent_all),
        total_half_days_all,
        total_holidays,
        f"Present Total: {float(total_present_all):g} | Absent Total: {float(total_absent_all):g}",
    ]
    for col_idx, val in enumerate(total_vals, start=1):
        c = ws_summary.cell(row=row_idx, column=col_idx, value=val)
        c.font = _BOLD_FONT
        c.fill = _TOTAL_FILL
        c.border = _THIN_BORDER
        if col_idx in (3, 4, 5, 6):
            c.alignment = Alignment(horizontal="right")

    ws_summary.auto_filter.ref = f"A4:G{max(4, row_idx - 1)}"
    _auto_fit_columns(ws_summary)

    # =========================================================
    # Sheet 2: Daily Attendance
    # =========================================================
    ws_daily = wb.create_sheet(title=SHEET_DAILY)
    daily_headers = [
        "Employee Name",
        "Date (IST)",
        "Work Start",
        "Lunch Start",
        "Lunch End",
        "Work End",
        "Attendance Status",
        "Attendance Source",
    ]
    _apply_header_and_banner(
        ws_daily,
        title=f"{organization.name} - Daily Attendance",
        subtitle=f"Reporting Month: {month_label} (All timestamps in Asia/Kolkata IST)",
        headers=daily_headers,
    )
    for idx, drow in enumerate(daily_rows, start=5):
        for col_idx, val in enumerate(drow, start=1):
            c = ws_daily.cell(row=idx, column=col_idx, value=val)
            c.border = _THIN_BORDER
    ws_daily.auto_filter.ref = f"A4:H{max(4, 4 + len(daily_rows))}"
    _auto_fit_columns(ws_daily)

    # =========================================================
    # Sheet 3: Manual Attendance Changes
    # =========================================================
    ws_audits = wb.create_sheet(title=SHEET_AUDITS)
    audit_headers = [
        "Employee Name",
        "Attendance Date",
        "Operation Type",
        "Previous Status",
        "Previous Timings",
        "Updated Status",
        "Updated Timings",
        "Modified By Owner",
        "Change Timestamp (IST)",
        "Audit Details",
    ]
    _apply_header_and_banner(
        ws_audits,
        title=f"{organization.name} - Manual Attendance Audit Log",
        subtitle=f"Reporting Month: {month_label} (IST)",
        headers=audit_headers,
    )
    for idx, audit in enumerate(audits_list, start=5):
        vals = [
            audit.employee.name,
            audit.attendance_date.isoformat(),
            audit.get_operation_type_display(),
            audit.previous_status or "-",
            _format_timings_summary(audit.previous_timings),
            audit.new_status or "-",
            _format_timings_summary(audit.new_timings),
            audit.modified_by.name if audit.modified_by else "-",
            timezone.localtime(audit.modified_at).strftime("%Y-%m-%d %I:%M %p IST"),
            audit.notes or "-",
        ]
        for col_idx, val in enumerate(vals, start=1):
            c = ws_audits.cell(row=idx, column=col_idx, value=val)
            c.border = _THIN_BORDER
    ws_audits.auto_filter.ref = f"A4:J{max(4, 4 + len(audits_list))}"
    _auto_fit_columns(ws_audits)

    # =========================================================
    # Sheet 4: Outside Work Requests
    # =========================================================
    ws_wo = wb.create_sheet(title=SHEET_OUTSIDE)
    wo_headers = [
        "Employee Name",
        "Attendance Date",
        "Event Type",
        "Request Date/Time (IST)",
        "Request Reason / Details",
        "Request Status",
        "Reviewed By Owner",
        "Approval / Rejection Timestamp (IST)",
    ]
    _apply_header_and_banner(
        ws_wo,
        title=f"{organization.name} - Outside Work Requests",
        subtitle=f"Reporting Month: {month_label} (IST)",
        headers=wo_headers,
    )
    for idx, req in enumerate(wo_list, start=5):
        vals = [
            req.employee.name,
            req.attendance_date.isoformat(),
            req.get_event_type_display(),
            timezone.localtime(req.requested_at).strftime("%Y-%m-%d %I:%M %p IST"),
            req.reason or "-",
            req.get_status_display(),
            req.reviewed_by.name if req.reviewed_by else "-",
            timezone.localtime(req.reviewed_at).strftime("%Y-%m-%d %I:%M %p IST") if req.reviewed_at else "-",
        ]
        for col_idx, val in enumerate(vals, start=1):
            c = ws_wo.cell(row=idx, column=col_idx, value=val)
            c.border = _THIN_BORDER
    ws_wo.auto_filter.ref = f"A4:H{max(4, 4 + len(wo_list))}"
    _auto_fit_columns(ws_wo)

    buf = io.BytesIO()
    wb.save(buf)
    xlsx_bytes = buf.getvalue()

    metadata = {
        "file_name": build_safe_archive_filename(organization.name, year, month),
        "employee_count": len(employees),
        "attendance_record_count": len(records_list),
        "daily_status_count": len(statuses_list),
        "manual_audit_count": len(audits_list),
        "work_outside_request_count": len(wo_list),
        "expected_daily_rows": len(daily_rows),
        "total_present_days_sum": total_present_all,
        "total_absent_days_sum": total_absent_all,
    }
    return xlsx_bytes, metadata


def validate_monthly_attendance_workbook(xlsx_bytes: bytes, metadata: dict) -> None:
    """
    Re-opens the generated .xlsx bytes and verifies structure, row counts, and summary totals
    against database-computed metadata before allowing archival completion or deletion.
    """
    if not xlsx_bytes or len(xlsx_bytes) < 100:
        raise ValueError("Generated Excel archive is empty or corrupted.")

    wb = load_workbook(io.BytesIO(xlsx_bytes), data_only=True)
    expected_sheets = [SHEET_SUMMARY, SHEET_DAILY, SHEET_AUDITS, SHEET_OUTSIDE]
    for sheet in expected_sheets:
        if sheet not in wb.sheetnames:
            raise ValueError(f"Excel archive missing required worksheet: {sheet}")

    ws_summary = wb[SHEET_SUMMARY]
    # Rows 1-2 banner, row 3 blank, row 4 headers, rows 5..(5+emp_count-1) data, row (5+emp_count) TOTAL
    expected_total_row = 5 + metadata["employee_count"]
    total_label = ws_summary.cell(row=expected_total_row, column=1).value
    if total_label != "TOTAL":
        raise ValueError("Monthly Summary TOTAL row mismatch.")

    sheet_present = Decimal(str(ws_summary.cell(row=expected_total_row, column=3).value or 0))
    sheet_absent = Decimal(str(ws_summary.cell(row=expected_total_row, column=4).value or 0))
    if sheet_present != metadata["total_present_days_sum"]:
        raise ValueError(
            f"Summary present total mismatch: sheet={sheet_present}, db={metadata['total_present_days_sum']}"
        )
    if sheet_absent != metadata["total_absent_days_sum"]:
        raise ValueError(
            f"Summary absent total mismatch: sheet={sheet_absent}, db={metadata['total_absent_days_sum']}"
        )

    ws_daily = wb[SHEET_DAILY]
    actual_daily_rows = max(0, ws_daily.max_row - 4)
    if actual_daily_rows != metadata["expected_daily_rows"]:
        raise ValueError(
            f"Daily Attendance row count mismatch: sheet={actual_daily_rows}, db={metadata['expected_daily_rows']}"
        )

    ws_audits = wb[SHEET_AUDITS]
    actual_audit_rows = max(0, ws_audits.max_row - 4)
    if actual_audit_rows != metadata["manual_audit_count"]:
        raise ValueError(
            f"Manual Audit row count mismatch: sheet={actual_audit_rows}, db={metadata['manual_audit_count']}"
        )

    ws_wo = wb[SHEET_OUTSIDE]
    actual_wo_rows = max(0, ws_wo.max_row - 4)
    if actual_wo_rows != metadata["work_outside_request_count"]:
        raise ValueError(
            f"Outside Work Request row count mismatch: sheet={actual_wo_rows}, db={metadata['work_outside_request_count']}"
        )
