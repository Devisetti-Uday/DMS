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
from attendance.models import (
    AttendanceDailyStatus,
    AttendanceEventType,
    AttendanceRecord,
    OrganizationHoliday,
    WorkOutsideRequest,
)
from attendance.serializers import (
    LocationCheckSerializer,
    ManualAbsenceSerializer,
    OrganizationHolidayCreateSerializer,
    OrganizationHolidaySerializer,
    QRSubmitSerializer,
    QRVerifySerializer,
    WorkOutsideCreateSerializer,
    WorkOutsideRequestSerializer,
)
from attendance.services import (
    get_day_events_dict,
    get_eligible_events,
    get_ist_today,
    get_monthly_attendance_summary,
    record_official_attendance_event,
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
            Employee.objects.select_for_update().get(pk=request.user.pk)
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
                    status=WorkOutsideRequest.StatusChoices.PENDING,
                    requested_at=now,
                )
            except IntegrityError:
                return Response(
                    {"detail": "Duplicate Work Outside request is not allowed."},
                    status=status.HTTP_409_CONFLICT,
                )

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
        pending_count = WorkOutsideRequest.objects.filter(
            organization=org,
            status=WorkOutsideRequest.StatusChoices.PENDING,
        ).count()

        employees = Employee.objects.filter(organization=org, is_active=True).order_by("name")
        records = AttendanceRecord.objects.filter(organization=org, attendance_date=target_date).order_by("recorded_at")
        statuses = {
            st.employee_id: st
            for st in AttendanceDailyStatus.objects.filter(organization=org, attendance_date=target_date)
        }

        records_by_emp: dict[int, list[AttendanceRecord]] = {}
        for r in records:
            records_by_emp.setdefault(r.employee_id, []).append(r)

        rows = []
        for emp in employees:
            emp_recs = records_by_emp.get(emp.id, [])
            timings = get_day_events_dict(emp_recs)
            st = statuses.get(emp.id)

            if holiday:
                status_code = "HOLIDAY"
                status_label = "Holiday"
            elif st:
                status_code = st.status
                status_label = st.get_status_display()
            elif any(r.event_type == AttendanceEventType.WORK_START for r in emp_recs):
                status_code = "PRESENT"
                status_label = "Present"
            else:
                status_code = "NOT_MARKED"
                status_label = "Not Recorded"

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
                    "status": status_code,
                    "status_label": status_label,
                }
            )

        return Response(
            {
                "date": target_date.isoformat(),
                "is_holiday": holiday is not None,
                "holiday_title": holiday.title if holiday else None,
                "pending_requests_count": pending_count,
                "employees": rows,
            }
        )


class OwnerWorkOutsideRequestListView(APIView):
    """Owner-only listing of Work Outside requests."""

    permission_classes = [IsOwner]

    def get(self, request):
        status_filter = request.query_params.get("status", "PENDING").strip().upper()
        qs = WorkOutsideRequest.objects.filter(organization=request.user.organization).select_related("employee")
        if status_filter in WorkOutsideRequest.StatusChoices.values:
            qs = qs.filter(status=status_filter)
        qs = qs.order_by("-requested_at")
        pending_count = WorkOutsideRequest.objects.filter(
            organization=request.user.organization,
            status=WorkOutsideRequest.StatusChoices.PENDING,
        ).count()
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
        with transaction.atomic():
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
                record = record_official_attendance_event(
                    employee=wo_req.employee,
                    event_type=wo_req.event_type,
                    source=AttendanceRecord.SourceChoices.WORK_OUTSIDE,
                    target_date=wo_req.attendance_date,
                    recorded_at=now,
                )
                wo_req.status = WorkOutsideRequest.StatusChoices.APPROVED
                wo_req.reviewed_by = request.user
                wo_req.reviewed_at = now
                wo_req.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])
                return Response(
                    {
                        "detail": "Work Outside request approved and official attendance recorded.",
                        "request": WorkOutsideRequestSerializer(wo_req).data,
                        "recorded_time_ist": timezone.localtime(record.recorded_at).strftime("%I:%M %p"),
                    }
                )

            wo_req.status = WorkOutsideRequest.StatusChoices.REJECTED
            wo_req.reviewed_by = request.user
            wo_req.reviewed_at = now
            wo_req.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])
            return Response(
                {
                    "detail": "Work Outside request rejected.",
                    "request": WorkOutsideRequestSerializer(wo_req).data,
                }
            )


class OwnerManualAbsenceView(APIView):
    """Owner-only manual marking of Full Day Absent or Half Day Absent."""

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

        if OrganizationHoliday.objects.filter(
            organization=request.user.organization, holiday_date=target_date
        ).exists():
            return Response(
                {"detail": "Selected date is an organization holiday and cannot be marked absent."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        daily_status, _ = AttendanceDailyStatus.objects.update_or_create(
            employee=employee,
            attendance_date=target_date,
            defaults={
                "organization": request.user.organization,
                "status": data["status"],
                "source": AttendanceDailyStatus.SourceChoices.MANUAL_OWNER,
                "marked_by": request.user,
            },
        )
        return Response(
            {
                "detail": f"{employee.name} marked as {daily_status.get_status_display()} for {target_date}.",
                "employee_id": employee.id,
                "date": target_date.isoformat(),
                "status": daily_status.status,
                "status_label": daily_status.get_status_display(),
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

        if OrganizationHoliday.objects.filter(
            organization=request.user.organization, holiday_date=holiday_date
        ).exists():
            return Response(
                {"detail": "This date is already marked as an organization holiday."},
                status=status.HTTP_409_CONFLICT,
            )

        holiday = OrganizationHoliday.objects.create(
            organization=request.user.organization,
            holiday_date=holiday_date,
            title=title,
            created_by=request.user,
        )
        return Response(
            {"holiday": OrganizationHolidaySerializer(holiday).data},
            status=status.HTTP_201_CREATED,
        )


class OrganizationHolidayDeleteView(APIView):
    """Owner-only deletion of an organization holiday."""

    permission_classes = [IsOwner]

    def delete(self, request, holiday_id):
        holiday = get_object_or_404(
            OrganizationHoliday,
            pk=holiday_id,
            organization=request.user.organization,
        )
        holiday.delete()
        return Response({"detail": "Holiday removed successfully."})
