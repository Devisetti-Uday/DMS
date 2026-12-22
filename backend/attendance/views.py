"""Views for Employee Attendance, QR/Location Validation, Work Outside, Owner Monitoring, Reports & Holidays."""

from datetime import datetime

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Employee, OrganizationQR
from accounts.permissions import IsOrganizationMember, IsOwner
from attendance.archival_service import archive_month_for_organization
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
from attendance.serializers import (
    AttendanceArchiveExportSerializer,
    LocationCheckSerializer,
    ManualAbsenceSerializer,
    ManualAttendanceAuditSerializer,
    ManualAttendanceEntrySerializer,
    OrganizationAttendanceRuleSerializer,
    OrganizationAttendanceRuleUpdateSerializer,
    OrganizationHolidayCreateSerializer,
    OrganizationHolidaySerializer,
    OwnerNotificationSerializer,
    QRSubmitSerializer,
    QRVerifySerializer,
    WorkOutsideCreateSerializer,
    WorkOutsideRequestSerializer,
)
from attendance.services import (
    ArchivedMonthError,
    ConfirmationRequiredError,
    acquire_month_attendance_lock,
    apply_manual_attendance_entry,
    build_timings_snapshot,
    create_work_outside_notifications,
    ensure_month_not_archived,
    get_day_events_dict,
    get_day_timing_sources_dict,
    get_eligible_events,
    get_ist_today,
    get_monthly_attendance_summary,
    get_retention_cutoff_date,
    is_month_archived,
    record_official_attendance_event,
    sync_notifications_on_work_outside_decision,
    validate_event_eligibility,
    validate_org_location_distance,
)


def _format_eligible_events(event_codes: list[str]) -> list[dict]:
    return [{"code": code, "label": AttendanceEventType(code).label} for code in event_codes]


class TodayAttendanceView(APIView):
    """Returns today's IST attendance timings, status, holiday flag, and eligible events."""

    permission_classes = [IsOrganizationMember]

    def get(self, request):
        user = request.user
        today_ist = get_ist_today()

        records = AttendanceRecord.objects.filter(
            employee=user,
            attendance_date=today_ist,
        ).order_by("recorded_at")
        timings = get_day_events_dict(records)

        daily_status = AttendanceDailyStatus.objects.filter(
            employee=user,
            attendance_date=today_ist,
        ).first()
        holiday = OrganizationHoliday.objects.filter(
            organization=user.organization,
            holiday_date=today_ist,
        ).first()

        eligible_codes = get_eligible_events(user, today_ist)
        pending_reqs = WorkOutsideRequest.objects.filter(
            employee=user,
            attendance_date=today_ist,
        ).order_by("-requested_at")

        return Response(
            {
                "date": today_ist.isoformat(),
                "is_holiday": holiday is not None,
                "holiday_title": holiday.title if holiday else None,
                "timings": {
                    "work_start": timings["work_start"] or "-",
                    "lunch_start": timings["lunch_start"] or "-",
                    "lunch_end": timings["lunch_end"] or "-",
                    "work_end": timings["work_end"] or "-",
                },
                "daily_status": daily_status.status if daily_status else None,
                "daily_status_display": daily_status.get_status_display() if daily_status else None,
                "eligible_events": _format_eligible_events(eligible_codes),
                "today_work_outside_requests": WorkOutsideRequestSerializer(pending_reqs, many=True).data,
            }
        )


class VerifyLocationView(APIView):
    """Verifies employee is within 100m of OrganizationLocation without saving GPS coordinates."""

    permission_classes = [IsOrganizationMember]

    def post(self, request):
        serializer = LocationCheckSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = validate_org_location_distance(
            request.user.organization,
            serializer.validated_data["latitude"],
            serializer.validated_data["longitude"],
        )
        if not result["within_radius"]:
            result["detail"] = (
                f"You are {result['distance_meters']}m away from the organization location "
                f"(allowed radius: {int(result['radius_meters'])}m). Please use Work Outside instead."
            )
        return Response(result)


class VerifyQRView(APIView):
    """Validates both 100m location radius and scanned organization QR token."""

    permission_classes = [IsOrganizationMember]

    def post(self, request):
        serializer = QRVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        loc_result = validate_org_location_distance(
            request.user.organization,
            data["latitude"],
            data["longitude"],
        )
        if not loc_result["within_radius"]:
            return Response(
                {
                    "detail": (
                        f"Outside 100m attendance radius ({loc_result['distance_meters']}m). "
                        "Please submit a Work Outside request."
                    ),
                    "code": "OUTSIDE_RADIUS",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        qr_config = OrganizationQR.objects.filter(organization=request.user.organization).first()
        if not qr_config or qr_config.qr_token != data["qr_token"].strip():
            return Response(
                {"detail": "Invalid QR code for your organization.", "code": "INVALID_QR"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        eligible_codes = get_eligible_events(request.user, get_ist_today())
        return Response(
            {
                "valid": True,
                "eligible_events": _format_eligible_events(eligible_codes),
            }
        )


class QRSubmitAttendanceView(APIView):
    """Records an official attendance event after validating location, QR token, and sequence."""

    permission_classes = [IsOrganizationMember]

    def post(self, request):
        serializer = QRSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        loc_result = validate_org_location_distance(
            request.user.organization,
            data["latitude"],
            data["longitude"],
        )
        if not loc_result["within_radius"]:
            return Response(
                {"detail": "Outside 100m organization location radius. Use Work Outside."},
                status=status.HTTP_403_FORBIDDEN,
            )

        qr_config = OrganizationQR.objects.filter(organization=request.user.organization).first()
        if not qr_config or qr_config.qr_token != data["qr_token"].strip():
            return Response({"detail": "Invalid organization QR code."}, status=status.HTTP_400_BAD_REQUEST)

        record = record_official_attendance_event(
            employee=request.user,
            event_type=data["event_type"],
            source=AttendanceRecord.SourceChoices.QR,
        )
        return Response(
            {
                "detail": f"{record.get_event_type_display()} recorded.",
                "event_type": record.event_type,
                "recorded_at": record.recorded_at,
                "recorded_time_ist": timezone.localtime(record.recorded_at).strftime("%I:%M %p"),
            },
            status=status.HTTP_201_CREATED,
        )


class WorkOutsideListCreateView(APIView):
    """Lists user's Work Outside requests and submits new Pending requests without marking attendance."""

    permission_classes = [IsOrganizationMember]

    def get(self, request):
        today_ist = get_ist_today()
        eligible_codes = get_eligible_events(request.user, today_ist)
        pending_codes = set(
            WorkOutsideRequest.objects.filter(
                employee=request.user,
                attendance_date=today_ist,
                status=WorkOutsideRequest.StatusChoices.PENDING,
            ).values_list("event_type", flat=True)
        )
        available_for_request = [c for c in eligible_codes if c not in pending_codes]

        requests_qs = WorkOutsideRequest.objects.filter(
            employee=request.user,
            attendance_date=today_ist,
        ).order_by("-requested_at")

        return Response(
            {
                "date": today_ist.isoformat(),
                "eligible_events": _format_eligible_events(available_for_request),
                "requests": WorkOutsideRequestSerializer(requests_qs, many=True).data,
            }
        )

    def post(self, request):
        serializer = WorkOutsideCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        event_type = serializer.validated_data["event_type"]
        today_ist = get_ist_today()
        now = timezone.now()

        with transaction.atomic():
            acquire_month_attendance_lock(request.user.organization_id, today_ist.year, today_ist.month)
            Employee.objects.select_for_update().get(pk=request.user.pk)

            if is_month_archived(request.user.organization, today_ist.year, today_ist.month):
                return Response(
                    {
                        "detail": (
                            f"Attendance for {today_ist.strftime('%B %Y')} has already been archived "
                            "and emailed. New Work Outside requests cannot be submitted for an archived month."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            validate_event_eligibility(request.user, today_ist, event_type)

            if WorkOutsideRequest.objects.filter(
                employee=request.user,
                attendance_date=today_ist,
                event_type=event_type,
                status=WorkOutsideRequest.StatusChoices.PENDING,
            ).exists():
                return Response(
                    {"detail": "A pending Work Outside request already exists for this event today."},
                    status=status.HTTP_409_CONFLICT,
                )

            try:
                req = WorkOutsideRequest.objects.create(
                    organization=request.user.organization,
                    employee=request.user,
                    attendance_date=today_ist,
                    event_type=event_type,
                    reason=serializer.validated_data.get("reason", "").strip(),
                    status=WorkOutsideRequest.StatusChoices.PENDING,
                    requested_at=now,
                )
            except IntegrityError:
                return Response(
                    {"detail": "Duplicate Work Outside request is not allowed."},
                    status=status.HTTP_409_CONFLICT,
                )

            create_work_outside_notifications(req)

        return Response(
            {
                "detail": "Work Outside request submitted for Owner approval.",
                "request": WorkOutsideRequestSerializer(req).data,
            },
            status=status.HTTP_201_CREATED,
        )


class OwnerMonitoringOverviewView(APIView):
    """Owner-only daily attendance overview for all organization employees."""

    permission_classes = [IsOwner]

    def get(self, request):
        date_str = request.query_params.get("date", "").strip()
        if date_str:
            try:
                target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
            except ValueError:
                return Response({"detail": "Invalid date format. Use YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
        else:
            target_date = get_ist_today()

        org = request.user.organization
        holiday = OrganizationHoliday.objects.filter(organization=org, holiday_date=target_date).first()
        pending_count = (
            WorkOutsideRequest.objects.filter(
                organization=org,
                status=WorkOutsideRequest.StatusChoices.PENDING,
            )
            .exclude(employee__category=Employee.CategoryChoices.OWNER)
            .count()
        )

        employees = (
            Employee.objects.filter(organization=org, is_active=True)
            .exclude(category=Employee.CategoryChoices.OWNER)
            .order_by("name")
        )
        emp_ids = [e.id for e in employees]
        records = AttendanceRecord.objects.filter(
            organization=org,
            attendance_date=target_date,
            employee_id__in=emp_ids,
        ).order_by("recorded_at")
        statuses = {
            st.employee_id: st
            for st in AttendanceDailyStatus.objects.filter(
                organization=org,
                attendance_date=target_date,
                employee_id__in=emp_ids,
            )
        }

        records_by_emp: dict[int, list[AttendanceRecord]] = {}
        for r in records:
            records_by_emp.setdefault(r.employee_id, []).append(r)

        rows = []
        present_count = 0
        half_day_count = 0
        absent_count = 0
        not_recorded_count = 0

        for emp in employees:
            emp_recs = records_by_emp.get(emp.id, [])
            timings = get_day_events_dict(emp_recs)
            timing_sources = get_day_timing_sources_dict(emp_recs)
            st = statuses.get(emp.id)

            if holiday:
                status_code = "HOLIDAY"
                status_label = "Holiday"
                status_source = None
            elif st:
                status_code = st.status
                status_label = st.get_status_display()
                status_source = st.source
                if st.status == AttendanceDailyStatus.StatusChoices.PRESENT:
                    present_count += 1
                elif st.status == AttendanceDailyStatus.StatusChoices.HALF_DAY:
                    half_day_count += 1
                elif st.status == AttendanceDailyStatus.StatusChoices.FULL_ABSENT:
                    absent_count += 1
            elif any(r.event_type == AttendanceEventType.WORK_START for r in emp_recs):
                status_code = "PRESENT"
                status_label = "Present"
                status_source = "AUTO_EVENT"
                present_count += 1
            else:
                status_code = "NOT_MARKED"
                status_label = "Not Recorded"
                status_source = None
                not_recorded_count += 1

            has_manual = (
                any(s == AttendanceRecord.SourceChoices.MANUAL_OWNER for s in timing_sources.values())
                or status_source == AttendanceDailyStatus.SourceChoices.MANUAL_OWNER
            )

            rows.append(
                {
                    "employee_id": emp.id,
                    "employee_name": emp.name,
                    "category": emp.category,
                    "category_display": emp.get_category_display(),
                    "work_start": timings["work_start"] or "-",
                    "lunch_start": timings["lunch_start"] or "-",
                    "lunch_end": timings["lunch_end"] or "-",
                    "work_end": timings["work_end"] or "-",
                    "timing_sources": timing_sources,
                    "status": status_code,
                    "status_label": status_label,
                    "status_source": status_source,
                    "has_manual_entries": has_manual,
                }
            )

        return Response(
            {
                "date": target_date.isoformat(),
                "is_holiday": holiday is not None,
                "holiday_title": holiday.title if holiday else None,
                "pending_requests_count": pending_count,
                "summary": {
                    "total_employees": len(rows),
                    "present_count": present_count,
                    "half_day_count": half_day_count,
                    "absent_count": absent_count,
                    "not_recorded_count": not_recorded_count,
                },
                "employees": rows,
            }
        )


class OwnerWorkOutsideRequestListView(APIView):
    """Owner-only listing of Work Outside requests (excludes Owner accounts)."""

    permission_classes = [IsOwner]

    def get(self, request):
        status_filter = request.query_params.get("status", "PENDING").strip().upper()
        qs = (
            WorkOutsideRequest.objects.filter(organization=request.user.organization)
            .exclude(employee__category=Employee.CategoryChoices.OWNER)
            .select_related("employee")
        )
        if status_filter in WorkOutsideRequest.StatusChoices.values:
            qs = qs.filter(status=status_filter)
        qs = qs.order_by("-requested_at")
        pending_count = (
            WorkOutsideRequest.objects.filter(
                organization=request.user.organization,
                status=WorkOutsideRequest.StatusChoices.PENDING,
            )
            .exclude(employee__category=Employee.CategoryChoices.OWNER)
            .count()
        )
        return Response(
            {
                "pending_count": pending_count,
                "requests": WorkOutsideRequestSerializer(qs, many=True).data,
            }
        )


class OwnerWorkOutsideDecisionView(APIView):
    """Owner-only accept or reject a Pending Work Outside request."""

    permission_classes = [IsOwner]
    decision = None  # "ACCEPT" or "REJECT"

    def post(self, request, request_id):
        wo_meta = get_object_or_404(
            WorkOutsideRequest,
            pk=request_id,
            organization=request.user.organization,
        )
        with transaction.atomic():
            acquire_month_attendance_lock(
                wo_meta.organization_id,
                wo_meta.attendance_date.year,
                wo_meta.attendance_date.month,
            )
            wo_req = get_object_or_404(
                WorkOutsideRequest.objects.select_for_update().select_related("employee"),
                pk=request_id,
                organization=request.user.organization,
            )
            if wo_req.status != WorkOutsideRequest.StatusChoices.PENDING:
                return Response(
                    {"detail": f"Request has already been {wo_req.get_status_display().lower()}."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            now = timezone.now()
            if self.decision == "ACCEPT":
                try:
                    record = record_official_attendance_event(
                        employee=wo_req.employee,
                        event_type=wo_req.event_type,
                        source=AttendanceRecord.SourceChoices.WORK_OUTSIDE,
                        target_date=wo_req.attendance_date,
                        recorded_at=now,
                    )
                except ArchivedMonthError as exc:
                    return Response(
                        {"detail": exc.detail_message},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                wo_req.status = WorkOutsideRequest.StatusChoices.APPROVED
                wo_req.reviewed_by = request.user
                wo_req.reviewed_at = now
                wo_req.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])
                sync_notifications_on_work_outside_decision(wo_req, request.user)
                return Response(
                    {
                        "detail": "Work Outside request approved and official attendance recorded.",
                        "request": WorkOutsideRequestSerializer(wo_req).data,
                        "recorded_time_ist": timezone.localtime(record.recorded_at).strftime("%I:%M %p"),
                    }
                )

            try:
                ensure_month_not_archived(
                    wo_req.organization,
                    wo_req.attendance_date.year,
                    wo_req.attendance_date.month,
                    f"Attendance for {wo_req.attendance_date.strftime('%B %Y')} has already been "
                    "archived and emailed, so this request cannot be modified.",
                )
            except ArchivedMonthError as exc:
                return Response({"detail": exc.detail_message}, status=status.HTTP_400_BAD_REQUEST)

            wo_req.status = WorkOutsideRequest.StatusChoices.REJECTED
            wo_req.reviewed_by = request.user
            wo_req.reviewed_at = now
            wo_req.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])
            sync_notifications_on_work_outside_decision(wo_req, request.user)
            return Response(
                {
                    "detail": "Work Outside request rejected.",
                    "request": WorkOutsideRequestSerializer(wo_req).data,
                }
            )


class OwnerManualAbsenceView(APIView):
    """Owner-only manual marking of Full Day Absent or Half Day Absent (with audit trail)."""

    permission_classes = [IsOwner]

    def post(self, request):
        serializer = ManualAbsenceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        employee = get_object_or_404(
            Employee,
            pk=data["employee_id"],
            organization=request.user.organization,
        )
        target_date = data.get("date") or get_ist_today()

        result = apply_manual_attendance_entry(
            owner=request.user,
            employee=employee,
            target_date=target_date,
            attendance_status=data["status"],
            timings_input={},
            confirm=True,
        )
        daily_status = result["daily_status"]
        return Response(
            {
                "detail": f"{employee.name} marked as {daily_status.get_status_display()} for {target_date}.",
                "employee_id": employee.id,
                "date": target_date.isoformat(),
                "status": daily_status.status,
                "status_label": daily_status.get_status_display(),
            }
        )


class OwnerEmployeeDayDetailView(APIView):
    """Owner-only inspection of an employee's attendance timings, status, and audit history for a date."""

    permission_classes = [IsOwner]

    def get(self, request):
        emp_id_raw = request.query_params.get("employee_id", "").strip()
        if not emp_id_raw.isdigit():
            return Response({"detail": "Valid employee_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        employee = get_object_or_404(
            Employee,
            pk=int(emp_id_raw),
            organization=request.user.organization,
        )
        if employee.is_owner:
            return Response(
                {"detail": "Owner accounts are excluded from employee attendance."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        date_str = request.query_params.get("date", "").strip()
        if date_str:
            try:
                target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
            except ValueError:
                return Response({"detail": "Invalid date format. Use YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
        else:
            target_date = get_ist_today()

        today_ist = get_ist_today()
        cutoff_date = get_retention_cutoff_date(today_ist)
        holiday = OrganizationHoliday.objects.filter(
            organization=request.user.organization, holiday_date=target_date
        ).first()
        records_by_event = {
            r.event_type: r
            for r in AttendanceRecord.objects.filter(employee=employee, attendance_date=target_date)
        }
        daily_status = AttendanceDailyStatus.objects.filter(
            employee=employee, attendance_date=target_date
        ).first()

        if daily_status is not None:
            if daily_status.status == AttendanceDailyStatus.StatusChoices.PRESENT:
                selected_status = "NORMAL"
            else:
                selected_status = daily_status.status
            daily_status_code = daily_status.status
            daily_status_display = daily_status.get_status_display()
            daily_status_source = daily_status.source
        elif AttendanceEventType.WORK_START in records_by_event:
            selected_status = "NORMAL"
            daily_status_code = "PRESENT"
            daily_status_display = "Present"
            daily_status_source = "AUTO_EVENT"
        else:
            selected_status = "NORMAL"
            daily_status_code = "NOT_MARKED"
            daily_status_display = "Not Recorded"
            daily_status_source = None

        audits = ManualAttendanceAudit.objects.filter(
            employee=employee, attendance_date=target_date
        ).select_related("modified_by")

        return Response(
            {
                "employee": {
                    "id": employee.id,
                    "name": employee.name,
                    "category": employee.category,
                    "category_display": employee.get_category_display(),
                },
                "date": target_date.isoformat(),
                "today_ist": today_ist.isoformat(),
                "retention_earliest_date": cutoff_date.isoformat(),
                "within_retention_window": cutoff_date <= target_date <= today_ist,
                "is_archived": is_month_archived(request.user.organization, target_date.year, target_date.month),
                "is_future": target_date > today_ist,
                "is_holiday": holiday is not None,
                "holiday_title": holiday.title if holiday else None,
                "timings": build_timings_snapshot(records_by_event),
                "attendance_status": selected_status,
                "daily_status": daily_status_code,
                "daily_status_display": daily_status_display,
                "daily_status_source": daily_status_source,
                "audit_history": ManualAttendanceAuditSerializer(audits, many=True).data,
            }
        )


class OwnerManualEntryView(APIView):
    """Owner-only manual creation/modification of current or historical employee attendance + audit trail."""

    permission_classes = [IsOwner]

    def post(self, request):
        serializer = ManualAttendanceEntrySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        employee = get_object_or_404(
            Employee,
            pk=data["employee_id"],
            organization=request.user.organization,
        )

        timings_input = {}
        for field in ("work_start", "lunch_start", "lunch_end", "work_end"):
            if field in serializer.initial_data:
                timings_input[field] = data.get(field)

        try:
            result = apply_manual_attendance_entry(
                owner=request.user,
                employee=employee,
                target_date=data["date"],
                attendance_status=data["attendance_status"],
                timings_input=timings_input,
                confirm=data.get("confirm", False),
                notes=data.get("notes", ""),
            )
        except ConfirmationRequiredError as exc:
            return Response(
                {"detail": exc.detail, "code": "CONFIRMATION_REQUIRED"},
                status=status.HTTP_409_CONFLICT,
            )

        daily_status = result["daily_status"]
        audit = result["audit"]
        return Response(
            {
                "detail": f"Attendance saved for {employee.name} on {data['date'].isoformat()}.",
                "date": data["date"].isoformat(),
                "daily_status": daily_status.status,
                "daily_status_display": daily_status.get_status_display(),
                "timings": build_timings_snapshot(result["records"]),
                "audit": ManualAttendanceAuditSerializer(audit).data,
            }
        )


class OwnerEmployeeMonthlyReportView(APIView):
    """Owner-only monthly attendance report & detailed history table for an employee."""

    permission_classes = [IsOwner]

    def get(self, request, employee_id):
        employee = get_object_or_404(
            Employee,
            pk=employee_id,
            organization=request.user.organization,
        )
        if employee.is_owner:
            return Response(
                {"detail": "Owner accounts are excluded from employee attendance reports."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        today_ist = get_ist_today()
        try:
            year = int(request.query_params.get("year", today_ist.year))
            month = int(request.query_params.get("month", today_ist.month))
            if month < 1 or month > 12 or year < 2020 or year > 2100:
                raise ValueError
        except ValueError:
            return Response({"detail": "Invalid year or month."}, status=status.HTTP_400_BAD_REQUEST)

        summary = get_monthly_attendance_summary(employee, year, month)
        return Response(
            {
                "employee": {
                    "id": employee.id,
                    "name": employee.name,
                    "mobile_number": employee.mobile_number,
                    "category": employee.category,
                    "category_display": employee.get_category_display(),
                },
                "report": summary,
            }
        )


class OrganizationHolidayListCreateView(APIView):
    """Owner-only Holiday Management: list and mark organization holidays."""

    permission_classes = [IsOwner]

    def get(self, request):
        qs = OrganizationHoliday.objects.filter(organization=request.user.organization).select_related("created_by")
        year = request.query_params.get("year")
        month = request.query_params.get("month")
        if year and year.isdigit():
            qs = qs.filter(holiday_date__year=int(year))
        if month and month.isdigit():
            qs = qs.filter(holiday_date__month=int(month))
        return Response({"holidays": OrganizationHolidaySerializer(qs.order_by("holiday_date"), many=True).data})

    def post(self, request):
        serializer = OrganizationHolidayCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        holiday_date = serializer.validated_data["holiday_date"]
        title = serializer.validated_data["title"]

        with transaction.atomic():
            acquire_month_attendance_lock(
                request.user.organization_id,
                holiday_date.year,
                holiday_date.month,
            )

            if is_month_archived(request.user.organization, holiday_date.year, holiday_date.month):
                return Response(
                    {
                        "detail": (
                            f"Attendance for {holiday_date.strftime('%B %Y')} has already been archived "
                            "and emailed. Holidays for archived months cannot be modified."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if OrganizationHoliday.objects.filter(
                organization=request.user.organization, holiday_date=holiday_date
            ).exists():
                return Response(
                    {"detail": "This date is already marked as an organization holiday."},
                    status=status.HTTP_409_CONFLICT,
                )

            try:
                with transaction.atomic():
                    holiday = OrganizationHoliday.objects.create(
                        organization=request.user.organization,
                        holiday_date=holiday_date,
                        title=title,
                        created_by=request.user,
                    )
            except IntegrityError:
                return Response(
                    {"detail": "This date is already marked as an organization holiday."},
                    status=status.HTTP_409_CONFLICT,
                )

        return Response(
            {"holiday": OrganizationHolidaySerializer(holiday).data},
            status=status.HTTP_201_CREATED,
        )


class OrganizationHolidayDeleteView(APIView):
    """Owner-only deletion of an organization holiday."""

    permission_classes = [IsOwner]

    def delete(self, request, holiday_id):
        holiday_meta = get_object_or_404(
            OrganizationHoliday,
            pk=holiday_id,
            organization=request.user.organization,
        )
        with transaction.atomic():
            acquire_month_attendance_lock(
                request.user.organization_id,
                holiday_meta.holiday_date.year,
                holiday_meta.holiday_date.month,
            )
            holiday = get_object_or_404(
                OrganizationHoliday.objects.select_for_update(),
                pk=holiday_id,
                organization=request.user.organization,
            )
            if is_month_archived(request.user.organization, holiday.holiday_date.year, holiday.holiday_date.month):
                return Response(
                    {
                        "detail": (
                            f"Attendance for {holiday.holiday_date.strftime('%B %Y')} has already been archived "
                            "and emailed. Holidays for archived months cannot be removed."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            holiday.delete()
        return Response({"detail": "Holiday removed successfully."})


class OwnerNotificationListView(APIView):
    """Owner-only persistent notification feed scoped to recipient & organization."""

    permission_classes = [IsOwner]

    def get(self, request):
        qs = (
            OwnerNotification.objects.filter(
                organization=request.user.organization,
                recipient=request.user,
            )
            .select_related("work_outside_request")
            .order_by("-created_at")[:50]
        )
        unread_count = OwnerNotification.objects.filter(
            organization=request.user.organization,
            recipient=request.user,
            is_read=False,
        ).count()
        return Response(
            {
                "unread_count": unread_count,
                "notifications": OwnerNotificationSerializer(qs, many=True).data,
            }
        )


class OwnerNotificationUnreadCountView(APIView):
    """Lightweight Owner-only polling endpoint returning unread notification count."""

    permission_classes = [IsOwner]

    def get(self, request):
        unread_count = OwnerNotification.objects.filter(
            organization=request.user.organization,
            recipient=request.user,
            is_read=False,
        ).count()
        return Response({"unread_count": unread_count})


class OwnerNotificationMarkReadView(APIView):
    """Owner-only endpoint to mark one notification as read."""

    permission_classes = [IsOwner]

    def post(self, request, notification_id):
        notif = get_object_or_404(
            OwnerNotification,
            pk=notification_id,
            organization=request.user.organization,
            recipient=request.user,
        )
        if not notif.is_read:
            notif.is_read = True
            notif.read_at = timezone.now()
            notif.save(update_fields=["is_read", "read_at"])
        return Response({"notification": OwnerNotificationSerializer(notif).data})


class OwnerNotificationMarkAllReadView(APIView):
    """Owner-only endpoint to mark all unread notifications as read."""

    permission_classes = [IsOwner]

    def post(self, request):
        now = timezone.now()
        updated = OwnerNotification.objects.filter(
            organization=request.user.organization,
            recipient=request.user,
            is_read=False,
        ).update(is_read=True, read_at=now)
        return Response({"marked_read": updated, "unread_count": 0})


class OwnerNotificationMarkHandledView(APIView):
    """Owner-only endpoint to mark a notification as handled and read."""

    permission_classes = [IsOwner]

    def post(self, request, notification_id):
        notif = get_object_or_404(
            OwnerNotification,
            pk=notification_id,
            organization=request.user.organization,
            recipient=request.user,
        )
        now = timezone.now()
        if not notif.is_handled:
            notif.is_handled = True
            notif.handled_at = now
            notif.handled_by = request.user
        if not notif.is_read:
            notif.is_read = True
            notif.read_at = now
        notif.save(update_fields=["is_handled", "handled_at", "handled_by", "is_read", "read_at"])
        return Response({"notification": OwnerNotificationSerializer(notif).data})


class OwnerArchiveExportListView(APIView):
    """Owner-only archive export history and email delivery/alert status."""

    permission_classes = [IsOwner]

    def get(self, request):
        exports = AttendanceArchiveExport.objects.filter(
            organization=request.user.organization
        ).order_by("-report_year", "-report_month")
        has_alerts = exports.filter(
            email_status__in=[
                AttendanceArchiveExport.EmailStatusChoices.FAILED,
                AttendanceArchiveExport.EmailStatusChoices.MISSING_OR_UNVERIFIED,
            ]
        ).exists()
        return Response(
            {
                "has_attention_required": has_alerts,
                "archives": AttendanceArchiveExportSerializer(exports, many=True).data,
            }
        )


class OwnerArchiveRetryEmailView(APIView):
    """Owner-only manual retry of archive email delivery (and retention deletion if month is expired)."""

    permission_classes = [IsOwner]

    def post(self, request, archive_id):
        export_obj = get_object_or_404(
            AttendanceArchiveExport,
            pk=archive_id,
            organization=request.user.organization,
        )

        prev_status = export_obj.email_status
        prev_deleted = export_obj.db_deleted

        # Do not retry while the previous SMTP delivery outcome is uncertain.
        # SMTP may have accepted the email before the connection failed.
        # Retrying in this state could send the same archive more than once.
        if prev_status == AttendanceArchiveExport.EmailStatusChoices.PROCESSING:
            return Response(
                {
                    "detail": (
                        "The previous email delivery outcome is uncertain. "
                        "Check the Owner inbox and mail-provider logs before "
                        "manually reconciling this archive. No duplicate email "
                        "will be sent automatically."
                    ),
                    "archive": AttendanceArchiveExportSerializer(export_obj).data,
                },
                status=status.HTTP_409_CONFLICT,
            )

        cutoff = get_retention_cutoff_date(get_ist_today())
        month_start = datetime(export_obj.report_year, export_obj.report_month, 1).date()
        is_expired = month_start < cutoff

        updated = archive_month_for_organization(
            organization=request.user.organization,
            year=export_obj.report_year,
            month=export_obj.report_month,
            delete_after_archive=is_expired,
        )
        was_previously_sent = prev_status == AttendanceArchiveExport.EmailStatusChoices.SENT

        if updated.email_status != AttendanceArchiveExport.EmailStatusChoices.SENT:
            status_code = status.HTTP_400_BAD_REQUEST
            detail = updated.failure_details or "Archive email delivery failed."
        elif not updated.db_deleted and updated.failure_details:
            status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
            if was_previously_sent:
                detail = (
                    f"Archive email was already sent previously to {updated.email_destination} "
                    f"(no duplicate email sent), but attendance deletion failed: {updated.failure_details}"
                )
            else:
                detail = (
                    f"Archive email sent to {updated.email_destination}, "
                    f"but attendance deletion failed: {updated.failure_details}"
                )
        elif was_previously_sent:
            status_code = status.HTTP_200_OK
            if not prev_deleted and updated.db_deleted:
                detail = (
                    f"Archive email was already sent previously to {updated.email_destination}; "
                    "no duplicate email was sent and expired attendance data has now been deleted."
                )
            else:
                detail = (
                    f"Archive email was already sent previously to {updated.email_destination}; "
                    "no duplicate email was sent."
                )
        else:
            status_code = status.HTTP_200_OK
            if updated.db_deleted:
                detail = f"Archive email sent to {updated.email_destination} and expired attendance data deleted."
            else:
                detail = f"Archive email sent to {updated.email_destination}."

        return Response(
            {
                "detail": detail,
                "archive": AttendanceArchiveExportSerializer(updated).data,
            },
            status=status_code,
        )


class OrganizationAttendanceRuleView(APIView):
    """Owner-only retrieval and update of organization-specific weekday double-deduction rules."""

    permission_classes = [IsOwner]

    def get(self, request):
        rule_obj, _ = OrganizationAttendanceRule.objects.get_or_create(
            organization=request.user.organization
        )
        return Response(OrganizationAttendanceRuleSerializer(rule_obj).data)

    def _update(self, request):
        serializer = OrganizationAttendanceRuleUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updates = serializer.validated_data["rules"]

        with transaction.atomic():
            rule_obj, _ = OrganizationAttendanceRule.objects.select_for_update().get_or_create(
                organization=request.user.organization
            )
            for day_field, rule_val in updates.items():
                setattr(rule_obj, day_field, rule_val)
            rule_obj.updated_by = request.user
            rule_obj.save()

        return Response(
            {
                "detail": "Attendance rules saved successfully.",
                **OrganizationAttendanceRuleSerializer(rule_obj).data,
            }
        )

    def put(self, request):
        return self._update(request)

    def patch(self, request):
        return self._update(request)