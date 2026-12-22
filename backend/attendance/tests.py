
"""Tests for Attendance location/QR checks, fixed sequence rules, Work Outside, Holidays, Auto-Absence & Reports."""

import io
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch
from unittest import skipUnless
from zoneinfo import ZoneInfo

from django.core import mail
from django.core.management import call_command
from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import Employee, Organization, OrganizationEmailConfig, OrganizationLocation, OrganizationQR
from attendance.archival_service import archive_and_purge_expired_attendance, archive_month_for_organization
from attendance.excel_archive import (
    SHEET_AUDITS,
    SHEET_DAILY,
    SHEET_OUTSIDE,
    SHEET_SUMMARY,
    generate_monthly_attendance_workbook,
    validate_monthly_attendance_workbook,
)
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
from attendance.services import (
    ArchivedMonthError,
    get_ist_today,
    get_retention_cutoff_date,
    process_auto_absence,
    purge_expired_attendance,
    record_official_attendance_event,
)


IST = ZoneInfo("Asia/Kolkata")


class AttendanceRulesTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.org = Organization.objects.create(name="Sunrise Logistics", code="sunrise")
        self.owner = Employee.objects.create_employee(
            organization=self.org,
            name="Owner",
            mobile_number="9876000001",
            category=Employee.CategoryChoices.OWNER,
            password="Password123",
        )
        self.emp = Employee.objects.create_employee(
            organization=self.org,
            name="Field Staff",
            mobile_number="9876000002",
            category=Employee.CategoryChoices.EMPLOYEE,
            password="Password123",
        )
        self.operator = Employee.objects.create_employee(
            organization=self.org,
            name="Desk Operator",
            mobile_number="9876000003",
            category=Employee.CategoryChoices.COMPUTER_OPERATOR,
            password="Password123",
        )
        OrganizationLocation.objects.create(
            organization=self.org,
            latitude="12.971600",
            longitude="77.594600",
            radius_meters=100,
            updated_by=self.owner,
        )
        self.qr = OrganizationQR.objects.create(
            organization=self.org,
            qr_token="DMS-QR-SUNRISE-TEST",
            regenerated_by=self.owner,
        )

    def _auth_as(self, emp, uuid):
        res = self.client.post(
            "/api/v1/auth/login/",
            {
                "organization_id": self.org.id,
                "employee_id": emp.id,
                "password": "Password123",
                "installation_uuid": uuid,
            },
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['token']}")

    def test_location_100m_and_qr_sequence_rules(self):
        self._auth_as(self.emp, "emp-att-1")

        # Outside 100m (~1.1 km north)
        far_res = self.client.post(
            "/api/v1/attendance/verify-location/",
            {"latitude": 12.9816, "longitude": 77.5946},
            format="json",
        )
        self.assertEqual(far_res.status_code, status.HTTP_200_OK)
        self.assertFalse(far_res.data["within_radius"])

        # Cannot submit QR when outside 100m
        far_qr = self.client.post(
            "/api/v1/attendance/qr-submit/",
            {
                "latitude": 12.9816,
                "longitude": 77.5946,
                "qr_token": self.qr.qr_token,
                "event_type": "WORK_START",
            },
            format="json",
        )
        self.assertEqual(far_qr.status_code, status.HTTP_403_FORBIDDEN)

        # Within 100m (~15m away)
        near_loc = {"latitude": 12.9717, "longitude": 77.5946}

        # Cannot submit WORK_END before WORK_START
        bad_seq = self.client.post(
            "/api/v1/attendance/qr-submit/",
            {**near_loc, "qr_token": self.qr.qr_token, "event_type": "WORK_END"},
            format="json",
        )
        self.assertEqual(bad_seq.status_code, status.HTTP_400_BAD_REQUEST)

        # Submit WORK_START
        ok_start = self.client.post(
            "/api/v1/attendance/qr-submit/",
            {**near_loc, "qr_token": self.qr.qr_token, "event_type": "WORK_START"},
            format="json",
        )
        self.assertEqual(ok_start.status_code, status.HTTP_201_CREATED)

        # Duplicate WORK_START blocked
        dup_start = self.client.post(
            "/api/v1/attendance/qr-submit/",
            {**near_loc, "qr_token": self.qr.qr_token, "event_type": "WORK_START"},
            format="json",
        )
        self.assertEqual(dup_start.status_code, status.HTTP_400_BAD_REQUEST)

        # Cannot submit LUNCH_END before LUNCH_START
        bad_lunch = self.client.post(
            "/api/v1/attendance/qr-submit/",
            {**near_loc, "qr_token": self.qr.qr_token, "event_type": "LUNCH_END"},
            format="json",
        )
        self.assertEqual(bad_lunch.status_code, status.HTTP_400_BAD_REQUEST)

        # WORK_END allowed WITHOUT lunch events (A1 §3)
        ok_end = self.client.post(
            "/api/v1/attendance/qr-submit/",
            {**near_loc, "qr_token": self.qr.qr_token, "event_type": "WORK_END"},
            format="json",
        )
        self.assertEqual(ok_end.status_code, status.HTTP_201_CREATED)

        # Lunch events remain independent of WORK_END
        today_res = self.client.get("/api/v1/attendance/today/")
        eligible_codes = [e["code"] for e in today_res.data["eligible_events"]]
        self.assertIn("LUNCH_START", eligible_codes)
        self.assertNotIn("WORK_START", eligible_codes)
        self.assertNotIn("WORK_END", eligible_codes)

    def test_qr_regeneration_invalidates_old_token(self):
        old_token = self.qr.qr_token
        self._auth_as(self.owner, "owner-qr-regen")
        regen = self.client.post("/api/v1/organizations/current/qr/regenerate/")
        self.assertEqual(regen.status_code, status.HTTP_200_OK)
        self.assertNotEqual(regen.data["qr"]["qr_token"], old_token)

        self._auth_as(self.emp, "emp-qr-old")
        res = self.client.post(
            "/api/v1/attendance/verify-qr/",
            {"latitude": 12.9716, "longitude": 77.5946, "qr_token": old_token},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_work_outside_approval_and_rejection(self):
        self._auth_as(self.emp, "emp-wo-1")
        req_res = self.client.post(
            "/api/v1/attendance/work-outside/",
            {"event_type": "WORK_START"},
            format="json",
        )
        self.assertEqual(req_res.status_code, status.HTTP_201_CREATED)
        req_id = req_res.data["request"]["id"]

        # Duplicate pending request prevented
        dup_req = self.client.post(
            "/api/v1/attendance/work-outside/",
            {"event_type": "WORK_START"},
            format="json",
        )
        self.assertEqual(dup_req.status_code, status.HTTP_409_CONFLICT)

        # Official attendance NOT marked while PENDING
        self.assertEqual(AttendanceRecord.objects.filter(employee=self.emp).count(), 0)

        # Owner sees pending request & approves it
        self._auth_as(self.owner, "owner-wo-1")
        overview = self.client.get("/api/v1/attendance/monitoring/overview/")
        self.assertEqual(overview.data["pending_requests_count"], 1)

        acc = self.client.post(f"/api/v1/attendance/monitoring/requests/{req_id}/accept/")
        self.assertEqual(acc.status_code, status.HTTP_200_OK)
        self.assertEqual(
            AttendanceRecord.objects.filter(employee=self.emp, event_type=AttendanceEventType.WORK_START).count(),
            1,
        )

        # Employee requests WORK_END via Work Outside, Owner rejects -> no official record
        self._auth_as(self.emp, "emp-wo-1")
        req2_id = self.client.post(
            "/api/v1/attendance/work-outside/",
            {"event_type": "WORK_END"},
            format="json",
        ).data["request"]["id"]

        self._auth_as(self.owner, "owner-wo-1")
        rej = self.client.post(f"/api/v1/attendance/monitoring/requests/{req2_id}/reject/")
        self.assertEqual(rej.status_code, status.HTTP_200_OK)
        self.assertEqual(
            AttendanceRecord.objects.filter(employee=self.emp, event_type=AttendanceEventType.WORK_END).count(),
            0,
        )

    def test_holidays_manual_half_day_and_auto_absence_rules(self):
        # Set employee created_at back to start of month so past-day tests apply cleanly
        day_1 = date(2026, 11, 2)
        day_2 = date(2026, 11, 3)
        day_3 = date(2026, 11, 4)
        day_4_holiday = date(2026, 11, 5)
        Employee.objects.filter(pk__in=[self.emp.pk, self.operator.pk, self.owner.pk]).update(
            created_at=datetime(2026, 11, 1, 8, 0, tzinfo=IST)
        )

        # Day 1: Present (Work Start only, no lunch -> still full 1.0 present!)
        AttendanceRecord.objects.create(
            organization=self.org,
            employee=self.emp,
            attendance_date=day_1,
            event_type=AttendanceEventType.WORK_START,
            source=AttendanceRecord.SourceChoices.QR,
            recorded_at=datetime(2026, 11, 2, 9, 30, tzinfo=IST),
        )
        AttendanceDailyStatus.objects.create(
            organization=self.org,
            employee=self.emp,
            attendance_date=day_1,
            status=AttendanceDailyStatus.StatusChoices.PRESENT,
            source=AttendanceDailyStatus.SourceChoices.AUTO_EVENT,
        )

        self._auth_as(self.owner, "owner-report-test")
        # Day 2: Manual Half Day Absent -> 0.5 present, 0.5 absent
        half_res = self.client.post(
            "/api/v1/attendance/monitoring/manual-status/",
            {"employee_id": self.emp.id, "date": day_2.isoformat(), "status": "HALF_DAY"},
            format="json",
        )
        self.assertEqual(half_res.status_code, status.HTTP_200_OK)

        # Day 4: Mark as Organization Holiday
        hol_res = self.client.post(
            "/api/v1/attendance/holidays/",
            {"holiday_date": day_4_holiday.isoformat(), "title": "Festival"},
            format="json",
        )
        self.assertEqual(hol_res.status_code, status.HTTP_201_CREATED)

        # Auto-absence BEFORE 23:59 IST on target_date must NOT mark absent
        early = process_auto_absence(
            target_date=day_3,
            now_ist=datetime(2026, 11, 4, 21, 0, tzinfo=IST),
        )
        self.assertEqual(early["marked_absent"], 0)
        self.assertEqual(early["skipped_reason"], "before_day_end_23_59_ist")

        # Auto-absence AT 23:59 IST on day_3 marks emp & operator absent, NEVER owner
        after_cutoff = process_auto_absence(
            target_date=day_3,
            now_ist=datetime(2026, 11, 4, 23, 59, tzinfo=IST),
        )
        self.assertEqual(after_cutoff["marked_absent"], 2)
        self.assertFalse(AttendanceDailyStatus.objects.filter(employee=self.owner).exists())

        # Auto-absence on Holiday (day_4_holiday) skips holiday completely!
        hol_run = process_auto_absence(
            target_date=day_4_holiday,
            now_ist=datetime(2026, 11, 5, 23, 59, tzinfo=IST),
        )
        self.assertEqual(hol_run["marked_absent"], 0)
        self.assertEqual(hol_run["skipped_holidays"], 1)

        # Check monthly attendance report for Nov 2026:
        # Day 1 = 1 present, Day 2 = 0.5 present + 0.5 absent, Day 3 = 1 absent, Day 4 = Holiday (0/0)
        # Totals: 1.5 present, 1.5 absent
        rep = self.client.get(
            f"/api/v1/attendance/monitoring/employees/{self.emp.id}/report/?year=2026&month=11"
        )
        self.assertEqual(rep.status_code, status.HTTP_200_OK)
        self.assertEqual(rep.data["report"]["total_present_days"], 1.5)
        self.assertEqual(rep.data["report"]["total_absent_days"], 1.5)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_calendar_month_attendance_retention_policy(self):
        OrganizationEmailConfig.objects.create(
            organization=self.org,
            email="owner@sunrise.example",
            is_verified=True,
            verified_at=timezone.now(),
        )
        jan_day = date(2026, 1, 15)
        feb_day = date(2026, 2, 10)
        mar_day = date(2026, 3, 20)
        apr_day = date(2026, 4, 5)

        for idx, d in enumerate((jan_day, feb_day, mar_day, apr_day)):
            AttendanceRecord.objects.create(
                organization=self.org,
                employee=self.emp,
                attendance_date=d,
                event_type=AttendanceEventType.WORK_START,
                source=AttendanceRecord.SourceChoices.QR,
                recorded_at=datetime(d.year, d.month, d.day, 9, 0, tzinfo=IST),
            )
            AttendanceDailyStatus.objects.create(
                organization=self.org,
                employee=self.emp,
                attendance_date=d,
                status=AttendanceDailyStatus.StatusChoices.PRESENT,
                source=AttendanceDailyStatus.SourceChoices.AUTO_EVENT,
            )
            WorkOutsideRequest.objects.create(
                organization=self.org,
                employee=self.emp,
                attendance_date=d,
                event_type=AttendanceEventType.WORK_END,
                status=WorkOutsideRequest.StatusChoices.REJECTED if idx % 2 else WorkOutsideRequest.StatusChoices.APPROVED,
                requested_at=datetime(d.year, d.month, d.day, 18, 0, tzinfo=IST),
            )

        # On April 30, dry-run and real run keep January (not rolling 90 days)
        ManualAttendanceAudit.objects.create(
            organization=self.org,
            employee=self.emp,
            attendance_date=jan_day,
            modified_by=self.owner,
            operation_type=ManualAttendanceAudit.OperationChoices.MANUAL_TIMING,
            previous_status="NOT_MARKED",
            new_status="PRESENT",
            previous_timings={},
            new_timings={},
        )
        dry_apr = purge_expired_attendance(now_ist=datetime(2026, 4, 30, 23, 59, tzinfo=IST), dry_run=True)
        self.assertEqual(dry_apr["total_affected_records"], 0)
        self.assertEqual(dry_apr["affected_months"], [])

        purge_expired_attendance(now_ist=datetime(2026, 4, 30, 23, 59, tzinfo=IST))
        self.assertTrue(AttendanceRecord.objects.filter(attendance_date=jan_day).exists())

        # On May 1, dry-run reports January (4 rows across 4 tables) without deleting
        dry_may = purge_expired_attendance(now_ist=datetime(2026, 5, 1, 0, 5, tzinfo=IST), dry_run=True)
        self.assertTrue(dry_may["dry_run"])
        self.assertEqual(dry_may["cutoff_exclusive_date"], "2026-02-01")
        self.assertEqual(dry_may["affected_months"], ["2026-01"])
        self.assertEqual(dry_may["total_affected_records"], 4)
        self.assertTrue(AttendanceRecord.objects.filter(attendance_date=jan_day).exists())

        # On May 1, actual purge deletes January across all 4 tables while Feb/Mar/Apr remain
        purge_expired_attendance(now_ist=datetime(2026, 5, 1, 0, 5, tzinfo=IST))
        self.assertFalse(AttendanceRecord.objects.filter(attendance_date=jan_day).exists())
        self.assertFalse(AttendanceDailyStatus.objects.filter(attendance_date=jan_day).exists())
        self.assertFalse(WorkOutsideRequest.objects.filter(attendance_date=jan_day).exists())
        self.assertFalse(ManualAttendanceAudit.objects.filter(attendance_date=jan_day).exists())
        self.assertTrue(AttendanceRecord.objects.filter(attendance_date=feb_day).exists())
        self.assertTrue(AttendanceRecord.objects.filter(attendance_date=mar_day).exists())
        self.assertTrue(AttendanceRecord.objects.filter(attendance_date=apr_day).exists())

        # On June 1, February is deleted while Mar/Apr remain
        purge_expired_attendance(now_ist=datetime(2026, 6, 1, 0, 5, tzinfo=IST))
        self.assertFalse(AttendanceRecord.objects.filter(attendance_date=feb_day).exists())
        self.assertTrue(AttendanceRecord.objects.filter(attendance_date=mar_day).exists())
        self.assertTrue(AttendanceRecord.objects.filter(attendance_date=apr_day).exists())

        # On July 1, March is deleted while Apr remains
        purge_expired_attendance(now_ist=datetime(2026, 7, 1, 0, 5, tzinfo=IST))
        self.assertFalse(AttendanceRecord.objects.filter(attendance_date=mar_day).exists())
        self.assertTrue(AttendanceRecord.objects.filter(attendance_date=apr_day).exists())

    def test_owner_excluded_from_employee_attendance(self):
        self._auth_as(self.owner, "owner-excl-test")
        overview = self.client.get("/api/v1/attendance/monitoring/overview/")
        self.assertEqual(overview.status_code, status.HTTP_200_OK)
        emp_ids = [row["employee_id"] for row in overview.data["employees"]]
        self.assertNotIn(self.owner.id, emp_ids)
        self.assertIn(self.emp.id, emp_ids)
        self.assertIn(self.operator.id, emp_ids)
        self.assertEqual(overview.data["summary"]["total_employees"], 2)

        # Owner monthly report & manual day detail must reject Owner account
        rep = self.client.get(f"/api/v1/attendance/monitoring/employees/{self.owner.id}/report/")
        self.assertEqual(rep.status_code, status.HTTP_400_BAD_REQUEST)
        day_det = self.client.get(f"/api/v1/attendance/monitoring/employee-day/?employee_id={self.owner.id}")
        self.assertEqual(day_det.status_code, status.HTTP_400_BAD_REQUEST)

    def test_manual_attendance_current_historical_status_and_audit(self):
        today = get_ist_today()
        hist_day_1 = today - timedelta(days=1)
        hist_day_2 = today - timedelta(days=2)
        hist_day_3 = today - timedelta(days=3)
        future_day = today + timedelta(days=1)
        holiday_day = today - timedelta(days=4)
        out_of_retention_day = get_retention_cutoff_date(today) - timedelta(days=1)

        # 1. Employee and Computer Operator cannot access manual attendance APIs (403)
        for staff, install in ((self.emp, "emp-man-403"), (self.operator, "op-man-403")):
            self._auth_as(staff, install)
            self.assertEqual(
                self.client.get(f"/api/v1/attendance/monitoring/employee-day/?employee_id={self.emp.id}").status_code,
                status.HTTP_403_FORBIDDEN,
            )
            self.assertEqual(
                self.client.post(
                    "/api/v1/attendance/monitoring/manual-entry/",
                    {"employee_id": self.emp.id, "date": today.isoformat(), "attendance_status": "NORMAL", "work_start": "09:00"},
                    format="json",
                ).status_code,
                status.HTTP_403_FORBIDDEN,
            )

        self._auth_as(self.owner, "owner-man-1")

        # 2. Owner records today's missing Work Start & Work End (lunch omitted -> allowed)
        res_today = self.client.post(
            "/api/v1/attendance/monitoring/manual-entry/",
            {
                "employee_id": self.operator.id,
                "date": today.isoformat(),
                "attendance_status": "NORMAL",
                "work_start": "09:15",
                "work_end": "18:30",
            },
            format="json",
        )
        self.assertEqual(res_today.status_code, status.HTTP_200_OK)
        self.assertEqual(res_today.data["timings"]["work_start"]["source"], "MANUAL_OWNER")
        self.assertEqual(res_today.data["timings"]["work_end"]["time_24h"], "18:30")

        # 3. Invalid sequence / reversed times rejected
        bad_time = self.client.post(
            "/api/v1/attendance/monitoring/manual-entry/",
            {
                "employee_id": self.emp.id,
                "date": hist_day_1.isoformat(),
                "attendance_status": "NORMAL",
                "work_start": "18:00",
                "work_end": "09:00",
            },
            format="json",
        )
        self.assertEqual(bad_time.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Existing QR record preserved when Owner adds missing Work End; overwriting QR blocked
        AttendanceRecord.objects.create(
            organization=self.org,
            employee=self.emp,
            attendance_date=hist_day_1,
            event_type=AttendanceEventType.WORK_START,
            source=AttendanceRecord.SourceChoices.QR,
            recorded_at=datetime(hist_day_1.year, hist_day_1.month, hist_day_1.day, 9, 0, tzinfo=IST),
        )
        AttendanceDailyStatus.objects.create(
            organization=self.org,
            employee=self.emp,
            attendance_date=hist_day_1,
            status=AttendanceDailyStatus.StatusChoices.PRESENT,
            source=AttendanceDailyStatus.SourceChoices.AUTO_EVENT,
        )

        # Trying to overwrite QR work_start -> blocked (400)
        overwrite_qr = self.client.post(
            "/api/v1/attendance/monitoring/manual-entry/",
            {
                "employee_id": self.emp.id,
                "date": hist_day_1.isoformat(),
                "attendance_status": "NORMAL",
                "work_start": "10:00",
                "work_end": "18:00",
            },
            format="json",
        )
        self.assertEqual(overwrite_qr.status_code, status.HTTP_400_BAD_REQUEST)

        # Adding missing work_end preserves QR work_start and writes audit trail
        add_end = self.client.post(
            "/api/v1/attendance/monitoring/manual-entry/",
            {
                "employee_id": self.emp.id,
                "date": hist_day_1.isoformat(),
                "attendance_status": "NORMAL",
                "work_end": "18:00",
            },
            format="json",
        )
        self.assertEqual(add_end.status_code, status.HTTP_200_OK)
        self.assertEqual(add_end.data["timings"]["work_start"]["source"], "QR")
        self.assertEqual(add_end.data["timings"]["work_end"]["source"], "MANUAL_OWNER")

        # 5. Editing existing manual timing updates record & adds audit history
        edit_end = self.client.post(
            "/api/v1/attendance/monitoring/manual-entry/",
            {
                "employee_id": self.emp.id,
                "date": hist_day_1.isoformat(),
                "attendance_status": "NORMAL",
                "work_end": "18:45",
            },
            format="json",
        )
        self.assertEqual(edit_end.status_code, status.HTTP_200_OK)
        self.assertEqual(edit_end.data["timings"]["work_end"]["time_24h"], "18:45")

        # Verify employee-day GET displays historical timings & audit history
        day_detail = self.client.get(
            f"/api/v1/attendance/monitoring/employee-day/?employee_id={self.emp.id}&date={hist_day_1.isoformat()}"
        )
        self.assertEqual(day_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(day_detail.data["timings"]["work_start"]["time_24h"], "09:00")
        self.assertEqual(day_detail.data["timings"]["work_end"]["time_24h"], "18:45")
        self.assertEqual(len(day_detail.data["audit_history"]), 2)

        # 6. Full-Day Absent requires confirmation and clears conflicting timings (preserving audit snapshot)
        AttendanceRecord.objects.create(
            organization=self.org,
            employee=self.emp,
            attendance_date=hist_day_2,
            event_type=AttendanceEventType.WORK_START,
            source=AttendanceRecord.SourceChoices.MANUAL_OWNER,
            recorded_at=datetime(hist_day_2.year, hist_day_2.month, hist_day_2.day, 9, 30, tzinfo=IST),
        )
        unconfirmed_abs = self.client.post(
            "/api/v1/attendance/monitoring/manual-entry/",
            {
                "employee_id": self.emp.id,
                "date": hist_day_2.isoformat(),
                "attendance_status": "FULL_ABSENT",
            },
            format="json",
        )
        self.assertEqual(unconfirmed_abs.status_code, status.HTTP_409_CONFLICT)

        confirmed_abs = self.client.post(
            "/api/v1/attendance/monitoring/manual-entry/",
            {
                "employee_id": self.emp.id,
                "date": hist_day_2.isoformat(),
                "attendance_status": "FULL_ABSENT",
                "confirm": True,
            },
            format="json",
        )
        self.assertEqual(confirmed_abs.status_code, status.HTTP_200_OK)
        self.assertEqual(
            AttendanceRecord.objects.filter(employee=self.emp, attendance_date=hist_day_2).count(),
            0,
        )
        latest_audit = ManualAttendanceAudit.objects.filter(
            employee=self.emp, attendance_date=hist_day_2
        ).first()
        self.assertEqual(latest_audit.previous_timings["work_start"]["time_24h"], "09:30")

        # 7. Half-Day Absent with supporting timings -> 0.5 present / 0.5 absent
        half_res = self.client.post(
            "/api/v1/attendance/monitoring/manual-entry/",
            {
                "employee_id": self.emp.id,
                "date": hist_day_3.isoformat(),
                "attendance_status": "HALF_DAY",
                "work_start": "09:00",
                "work_end": "13:00",
                "confirm": True,
            },
            format="json",
        )
        self.assertEqual(half_res.status_code, status.HTTP_200_OK)
        self.assertEqual(half_res.data["daily_status"], "HALF_DAY")

        # 8. Future dates, holidays, and out-of-retention dates rejected
        self.assertEqual(
            self.client.post(
                "/api/v1/attendance/monitoring/manual-entry/",
                {"employee_id": self.emp.id, "date": future_day.isoformat(), "attendance_status": "NORMAL", "work_start": "09:00"},
                format="json",
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/attendance/monitoring/manual-entry/",
                {"employee_id": self.emp.id, "date": out_of_retention_day.isoformat(), "attendance_status": "FULL_ABSENT", "confirm": True},
                format="json",
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.client.post(
            "/api/v1/attendance/holidays/",
            {"holiday_date": holiday_day.isoformat(), "title": "Org Holiday"},
            format="json",
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/attendance/monitoring/manual-entry/",
                {"employee_id": self.emp.id, "date": holiday_day.isoformat(), "attendance_status": "FULL_ABSENT", "confirm": True},
                format="json",
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class NotificationsAndArchivalTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.org_a = Organization.objects.create(name="Alpha Logistics", code="alpha_arch")
        self.org_b = Organization.objects.create(name="Beta Logistics", code="beta_arch")
        OrganizationQR.objects.create(organization=self.org_a, qr_token="QR-ALPHA-1")

        self.owner_a1 = Employee.objects.create_employee(
            organization=self.org_a,
            name="Owner A1",
            mobile_number="9900000001",
            category=Employee.CategoryChoices.OWNER,
            password="Password123",
        )
        self.owner_a2 = Employee.objects.create_employee(
            organization=self.org_a,
            name="Owner A2",
            mobile_number="9900000002",
            category=Employee.CategoryChoices.OWNER,
            password="Password123",
        )
        self.operator_a = Employee.objects.create_employee(
            organization=self.org_a,
            name="Operator A",
            mobile_number="9900000003",
            category=Employee.CategoryChoices.COMPUTER_OPERATOR,
            password="Password123",
        )
        self.emp_a = Employee.objects.create_employee(
            organization=self.org_a,
            name="Employee A",
            mobile_number="9900000004",
            category=Employee.CategoryChoices.EMPLOYEE,
            password="Password123",
        )
        self.owner_b = Employee.objects.create_employee(
            organization=self.org_b,
            name="Owner B",
            mobile_number="9900000099",
            category=Employee.CategoryChoices.OWNER,
            password="Password123",
        )
        self.emp_b = Employee.objects.create_employee(
            organization=self.org_b,
            name="Employee B",
            mobile_number="9900000098",
            category=Employee.CategoryChoices.EMPLOYEE,
            password="Password123",
        )

    def _auth(self, user, uuid):
        res = self.client.post(
            "/api/v1/auth/login/",
            {
                "organization_id": user.organization_id,
                "employee_id": user.id,
                "password": "Password123",
                "installation_uuid": uuid,
                "device_name": "Device",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['token']}")
        return res.data["token"]

    def _seed_month_data(self, org, emp, owner, year, month):
        d1 = date(year, month, 5)
        d2 = date(year, month, 6)
        d3 = date(year, month, 7)
        d_holiday = date(year, month, 10)

        OrganizationHoliday.objects.create(organization=org, holiday_date=d_holiday, title="Org Holiday")

        # Day 1: Normal present day (Work Start + Work End)
        AttendanceRecord.objects.create(
            organization=org,
            employee=emp,
            attendance_date=d1,
            event_type=AttendanceEventType.WORK_START,
            source=AttendanceRecord.SourceChoices.QR,
            recorded_at=datetime(year, month, 5, 9, 0, tzinfo=IST),
        )
        AttendanceRecord.objects.create(
            organization=org,
            employee=emp,
            attendance_date=d1,
            event_type=AttendanceEventType.WORK_END,
            source=AttendanceRecord.SourceChoices.QR,
            recorded_at=datetime(year, month, 5, 18, 0, tzinfo=IST),
        )

        # Day 2: Half-Day status (0.5 present + 0.5 absent) + Manual Audit
        AttendanceDailyStatus.objects.create(
            organization=org,
            employee=emp,
            attendance_date=d2,
            status=AttendanceDailyStatus.StatusChoices.HALF_DAY,
            source=AttendanceDailyStatus.SourceChoices.MANUAL_OWNER,
            marked_by=owner,
        )
        ManualAttendanceAudit.objects.create(
            organization=org,
            employee=emp,
            attendance_date=d2,
            operation_type=ManualAttendanceAudit.OperationChoices.HALF_DAY,
            previous_status=AttendanceDailyStatus.StatusChoices.PRESENT,
            new_status=AttendanceDailyStatus.StatusChoices.HALF_DAY,
            previous_timings={},
            new_timings={},
            modified_by=owner,
        )

        # Day 3: Full-Day Absent + WorkOutsideRequest + OwnerNotification
        AttendanceDailyStatus.objects.create(
            organization=org,
            employee=emp,
            attendance_date=d3,
            status=AttendanceDailyStatus.StatusChoices.FULL_ABSENT,
            source=AttendanceDailyStatus.SourceChoices.MANUAL_OWNER,
            marked_by=owner,
        )
        wo = WorkOutsideRequest.objects.create(
            organization=org,
            employee=emp,
            attendance_date=d3,
            event_type=AttendanceEventType.WORK_START,
            requested_at=datetime(year, month, 7, 9, 30, tzinfo=IST),
            reason="Field visit",
            status=WorkOutsideRequest.StatusChoices.PENDING,
        )
        notif = OwnerNotification.objects.create(
            organization=org,
            recipient=owner,
            work_outside_request=wo,
            title="Outside Work Request",
            message=f"{emp.name} requested Work Start",
            employee_name=emp.name,
            reason="Field visit",
            request_status=WorkOutsideRequest.StatusChoices.PENDING,
        )
        return wo, notif

    def test_owner_notifications_workflow_permissions_and_persistence(self):
        # Employee submits Work Outside request with reason
        self._auth(self.emp_a, "emp-notif-1")
        submit = self.client.post(
            "/api/v1/attendance/work-outside/",
            {"event_type": "WORK_START", "reason": "Distributor delivery"},
            format="json",
        )
        self.assertEqual(submit.status_code, status.HTTP_201_CREATED)
        req_id = submit.data["request"]["id"]

        # Both Owners in Org A get 1 unread notification; Org B Owner gets 0
        self.assertEqual(OwnerNotification.objects.filter(organization=self.org_a, work_outside_request_id=req_id).count(), 2)
        self.assertEqual(OwnerNotification.objects.filter(organization=self.org_b).count(), 0)

        # Staff cannot access Owner notifications or archives
        self.assertEqual(self.client.get("/api/v1/attendance/notifications/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get("/api/v1/attendance/archives/").status_code, status.HTTP_403_FORBIDDEN)

        # Owner A1 checks notifications repeatedly -> no duplicates, persistent unread count
        self._auth(self.owner_a1, "own-a1-notif")
        for _ in range(2):
            res = self.client.get("/api/v1/attendance/notifications/")
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertEqual(len(res.data["notifications"]), 1)
        notif_id = res.data["notifications"][0]["id"]
        self.assertEqual(res.data["notifications"][0]["reason"], "Distributor delivery")
        self.assertEqual(self.client.get("/api/v1/attendance/notifications/unread-count/").data["unread_count"], 1)

        # Logout and relogin preserves notification persistence
        self.client.post("/api/v1/auth/logout/")
        self._auth(self.owner_a1, "own-a1-notif")
        res_after = self.client.get("/api/v1/attendance/notifications/")
        self.assertEqual(len(res_after.data["notifications"]), 1)
        self.assertFalse(res_after.data["notifications"][0]["is_read"])

        # Mark read decrements unread count
        self.assertEqual(self.client.post(f"/api/v1/attendance/notifications/{notif_id}/read/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get("/api/v1/attendance/notifications/unread-count/").data["unread_count"], 0)

        # Approving request syncs all Owners' notifications to APPROVED & handled
        accept_res = self.client.post(f"/api/v1/attendance/monitoring/requests/{req_id}/accept/")
        self.assertEqual(accept_res.status_code, status.HTTP_200_OK)
        for notif in OwnerNotification.objects.filter(work_outside_request_id=req_id):
            self.assertEqual(notif.request_status, WorkOutsideRequest.StatusChoices.APPROVED)
            self.assertTrue(notif.is_handled)
            self.assertTrue(notif.is_read)

    def test_calendar_month_cutoff_excel_generation_and_email_archival(self):
        # Verify calendar-month cutoff: Apr 30 keeps Jan; May 1 deletes Jan
        self.assertEqual(get_retention_cutoff_date(date(2027, 4, 30)), date(2027, 1, 1))
        self.assertEqual(get_retention_cutoff_date(date(2027, 5, 1)), date(2027, 2, 1))

        # Seed Jan 2026 & Feb 2026 for Org A, plus Jan 2026 for Org B
        wo_jan, notif_jan = self._seed_month_data(self.org_a, self.emp_a, self.owner_a1, 2026, 1)
        self._seed_month_data(self.org_a, self.emp_a, self.owner_a1, 2026, 2)
        self._seed_month_data(self.org_b, self.emp_b, self.owner_b, 2026, 1)

        # Generate and validate 4-sheet workbook directly
        xlsx_bytes, metadata = generate_monthly_attendance_workbook(self.org_a, 2026, 1)
        validate_monthly_attendance_workbook(xlsx_bytes, metadata)
        wb = load_workbook(io.BytesIO(xlsx_bytes), data_only=True)
        self.assertEqual(wb.sheetnames, [SHEET_SUMMARY, SHEET_DAILY, SHEET_AUDITS, SHEET_OUTSIDE])
        # Excludes Owners and tracks employees with month attendance (Employee A)
        self.assertEqual(metadata["employee_count"], 1)
        summary_names = [wb[SHEET_SUMMARY].cell(row=r, column=1).value for r in range(5, wb[SHEET_SUMMARY].max_row + 1)]
        self.assertNotIn(self.owner_a1.name, summary_names)
        # Employee A had 1.5 present (1 normal + 0.5 half) & 1.5 absent (1 full + 0.5 half) in Jan
        self.assertEqual(metadata["total_present_days_sum"], Decimal("1.5"))
        self.assertEqual(metadata["total_absent_days_sum"], Decimal("1.5"))

        # 1. Missing Owner email prevents deletion
        may_1_ist = datetime(2026, 5, 1, 0, 5, tzinfo=IST)
        res_missing = archive_and_purge_expired_attendance(now_ist=may_1_ist, dry_run=False)
        self.assertEqual(res_missing["deleted_records"], 0)
        exp_a = AttendanceArchiveExport.objects.get(organization=self.org_a, report_year=2026, report_month=1)
        self.assertEqual(exp_a.email_status, AttendanceArchiveExport.EmailStatusChoices.MISSING_OR_UNVERIFIED)
        self.assertFalse(exp_a.db_deleted)
        self.assertEqual(
            AttendanceRecord.objects.filter(organization=self.org_a, attendance_date__year=2026, attendance_date__month=1).count(),
            2,
        )

        # 2. Unverified Owner email also prevents deletion
        cfg_a = OrganizationEmailConfig.objects.create(
            organization=self.org_a,
            email="reports@alpha.example",
            is_verified=False,
        )
        res_unverified = archive_month_for_organization(self.org_a, 2026, 1, delete_after_archive=True)
        self.assertEqual(res_unverified.email_status, AttendanceArchiveExport.EmailStatusChoices.MISSING_OR_UNVERIFIED)
        self.assertFalse(res_unverified.db_deleted)

        # 3. Verify Org A email, test workbook validation failure prevents deletion
        cfg_a.is_verified = True
        cfg_a.verified_at = timezone.now()
        cfg_a.save(update_fields=["is_verified", "verified_at"])
        with patch("attendance.archival_service.validate_monthly_attendance_workbook", side_effect=ValueError("Bad sheet")):
            mail.outbox.clear()
            failed_val = archive_month_for_organization(self.org_a, 2026, 1, delete_after_archive=True)
            self.assertEqual(failed_val.email_status, AttendanceArchiveExport.EmailStatusChoices.FAILED)
            self.assertFalse(failed_val.archive_verified)
            self.assertFalse(failed_val.db_deleted)
            self.assertEqual(len(mail.outbox), 0)
            self.assertEqual(
                AttendanceRecord.objects.filter(organization=self.org_a, attendance_date__year=2026, attendance_date__month=1).count(),
                2,
            )

        # 4. SMTP failure leaves PROCESSING because delivery outcome is uncertain.
        with patch(
            "attendance.archival_service._send_archive_email",
            side_effect=RuntimeError("SMTP unreachable"),
        ):
            failed_smtp = archive_month_for_organization(
                self.org_a, 2026, 1, delete_after_archive=True
            )

            self.assertEqual(
                failed_smtp.email_status,
                AttendanceArchiveExport.EmailStatusChoices.PROCESSING,
            )
            self.assertTrue(failed_smtp.archive_verified)
            self.assertFalse(failed_smtp.db_deleted)
            self.assertIn("SMTP unreachable", failed_smtp.failure_details)
            self.assertIn("uncertain", failed_smtp.failure_details.lower())

            self.assertEqual(
                AttendanceRecord.objects.filter(
                    organization=self.org_a,
                    attendance_date__year=2026,
                    attendance_date__month=1,
                ).count(),
                2,
            )

        # 5. Retry via Owner API succeeds only after explicit reconciliation.
        self._auth(self.owner_a1, "own-a1-arch")

        # Obsolete download endpoint is removed (404)
        self.assertEqual(
            self.client.get(f"/api/v1/attendance/archives/{failed_smtp.id}/download/").status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # A PROCESSING archive must not automatically send a duplicate email.
        mail.outbox.clear()

        blocked_retry = self.client.post(
            f"/api/v1/attendance/archives/{failed_smtp.id}/retry-email/"
        )

        self.assertEqual(
            blocked_retry.status_code,
            status.HTTP_409_CONFLICT,
        )
        self.assertEqual(len(mail.outbox), 0)

        failed_smtp.refresh_from_db()
        self.assertEqual(
            failed_smtp.email_status,
            AttendanceArchiveExport.EmailStatusChoices.PROCESSING,
        )

        # Simulate manual reconciliation:
        # Owner/provider logs confirm the previous email was NOT accepted.
        # Only after this confirmation is another send permitted.
        failed_smtp.email_status = AttendanceArchiveExport.EmailStatusChoices.FAILED
        failed_smtp.failure_details = (
            "Owner reconciliation: provider logs confirm that the previous "
            "email was not accepted. Retry is now permitted."
        )
        failed_smtp.save(
            update_fields=["email_status", "failure_details", "updated_at"]
        )

        mail.outbox.clear()
        retry_res = self.client.post(f"/api/v1/attendance/archives/{failed_smtp.id}/retry-email/")
        self.assertEqual(retry_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["reports@alpha.example"])
        self.assertNotIn("stored in DMS archive storage", mail.outbox[0].body)
        self.assertEqual(len(mail.outbox[0].attachments), 1)
        self.assertTrue(mail.outbox[0].attachments[0][0].endswith(".xlsx"))

        exp_a.refresh_from_db()
        self.assertEqual(exp_a.email_status, AttendanceArchiveExport.EmailStatusChoices.SENT)
        self.assertEqual(exp_a.email_destination, "reports@alpha.example")
        self.assertIsNotNone(exp_a.email_sent_at)
        self.assertTrue(exp_a.db_deleted)
        self.assertIsNotNone(exp_a.db_deleted_at)

        # Org A Jan 2026 attendance-related records deleted
        self.assertEqual(AttendanceRecord.objects.filter(organization=self.org_a, attendance_date__month=1).count(), 0)
        self.assertEqual(AttendanceDailyStatus.objects.filter(organization=self.org_a, attendance_date__month=1).count(), 0)
        self.assertEqual(ManualAttendanceAudit.objects.filter(organization=self.org_a, attendance_date__month=1).count(), 0)
        self.assertEqual(WorkOutsideRequest.objects.filter(organization=self.org_a, attendance_date__month=1).count(), 0)

        # OwnerNotification preserved with work_outside_request=None and API serializes cleanly
        notif_jan.refresh_from_db()
        self.assertIsNone(notif_jan.work_outside_request)
        self.assertEqual(notif_jan.employee_name, self.emp_a.name)
        notif_list = self.client.get("/api/v1/attendance/notifications/")
        self.assertEqual(notif_list.status_code, status.HTTP_200_OK)
        notif_by_id = {n["id"]: n for n in notif_list.data["notifications"]}
        self.assertIn(notif_jan.id, notif_by_id)
        self.assertIsNone(notif_by_id[notif_jan.id]["request_id"])

        # Org A non-expired Feb 2026, Org B Jan 2026, Holidays, Employees, QR untouched
        self.assertEqual(AttendanceRecord.objects.filter(organization=self.org_a, attendance_date__month=2).count(), 2)
        self.assertEqual(AttendanceRecord.objects.filter(organization=self.org_b, attendance_date__month=1).count(), 2)
        self.assertEqual(OrganizationHoliday.objects.filter(organization=self.org_a, holiday_date__month=1).count(), 1)
        self.assertTrue(Employee.objects.filter(pk=self.emp_a.pk).exists())
        self.assertTrue(OrganizationQR.objects.filter(organization=self.org_a).exists())

    def test_retry_after_sent_deletes_without_duplicate_email_and_archived_month_rejects_edits(self):
        today = get_ist_today()
        # Pick a date inside retention window (e.g. previous month 10th)
        first_this_month = today.replace(day=1)
        target_day = (first_this_month - timedelta(days=1)).replace(day=10)
        target_year, target_month = target_day.year, target_day.month

        OrganizationEmailConfig.objects.create(
            organization=self.org_a,
            email="verified@alpha.example",
            is_verified=True,
            verified_at=timezone.now(),
        )
        self._seed_month_data(self.org_a, self.emp_a, self.owner_a1, target_year, target_month)

        # Expired month (well past retention cutoff) for retry-after-SENT deletion check
        expired_year, expired_month = 2025, 1
        self._seed_month_data(self.org_a, self.emp_a, self.owner_a1, expired_year, expired_month)

        # Simulate email SENT succeeds, but deletion throws an error on the expired month
        mail.outbox.clear()
        with patch("attendance.archival_service._delete_expired_month_records", side_effect=RuntimeError("DB lock timeout")):
            exp_res = archive_month_for_organization(self.org_a, expired_year, expired_month, delete_after_archive=True)
            self.assertEqual(exp_res.email_status, AttendanceArchiveExport.EmailStatusChoices.SENT)
            self.assertFalse(exp_res.db_deleted)
            self.assertEqual(len(mail.outbox), 1)
            self.assertIn("DB lock timeout", exp_res.failure_details)

        # Also simulate an in-window month that has already been emailed (`email_status=SENT`, `db_deleted=False`)
        with patch("attendance.archival_service._delete_expired_month_records"):
            res = archive_month_for_organization(self.org_a, target_year, target_month, delete_after_archive=False)
            self.assertEqual(res.email_status, AttendanceArchiveExport.EmailStatusChoices.SENT)
            self.assertFalse(res.db_deleted)

        # Even though DB deletion did not happen and records remain, month is already emailed -> edits MUST be rejected
        self._auth(self.owner_a1, "own-a1-archived-edit")
        non_holiday_day = date(target_year, target_month, 8)
        manual_edit = self.client.post(
            "/api/v1/attendance/monitoring/manual-entry/",
            {
                "employee_id": self.emp_a.id,
                "date": non_holiday_day.isoformat(),
                "attendance_status": "NORMAL",
                "work_start": "09:15",
            },
            format="json",
        )
        self.assertEqual(manual_edit.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("archived", str(manual_edit.data).lower())

        wo = WorkOutsideRequest.objects.filter(organization=self.org_a, attendance_date__year=target_year, attendance_date__month=target_month).first()
        wo_accept = self.client.post(f"/api/v1/attendance/monitoring/requests/{wo.id}/accept/")
        self.assertEqual(wo_accept.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("archived", str(wo_accept.data).lower())

        holiday_add = self.client.post(
            "/api/v1/attendance/holidays/",
            {"holiday_date": date(target_year, target_month, 15).isoformat(), "title": "Late Holiday"},
            format="json",
        )
        self.assertEqual(holiday_add.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("archived", str(holiday_add.data).lower())

        # Retry on the expired SENT archive completes deletion WITHOUT sending another duplicate email
        mail.outbox.clear()
        retry_res = self.client.post(f"/api/v1/attendance/archives/{exp_res.id}/retry-email/")
        self.assertEqual(retry_res.status_code, status.HTTP_200_OK)
        self.assertIn("no duplicate email", retry_res.data["detail"].lower())
        self.assertEqual(len(mail.outbox), 0)
        exp_res.refresh_from_db()
        self.assertTrue(exp_res.db_deleted)
        self.assertEqual(exp_res.failure_details, "")
        self.assertEqual(
            AttendanceRecord.objects.filter(organization=self.org_a, attendance_date__year=expired_year, attendance_date__month=expired_month).count(),
            0,
        )

    def test_archived_month_blocks_qr_work_outside_submit_holiday_delete_and_auto_absence(self):
        today = get_ist_today()
        OrganizationLocation.objects.create(
            organization=self.org_a,
            latitude="12.971600",
            longitude="77.594600",
            radius_meters=100,
            updated_by=self.owner_a1,
        )
        hol = OrganizationHoliday.objects.create(
            organization=self.org_a,
            holiday_date=today,
            title="Current Month Holiday",
        )
        AttendanceArchiveExport.objects.create(
            organization=self.org_a,
            report_year=today.year,
            report_month=today.month,
            file_name="archive_locked.xlsx",
            email_destination="owner@alpha.example",
            email_status=AttendanceArchiveExport.EmailStatusChoices.SENT,
            archive_verified=True,
        )

        # Service-level QR event blocked
        with self.assertRaises(ArchivedMonthError):
            record_official_attendance_event(
                employee=self.emp_a,
                event_type=AttendanceEventType.WORK_START,
                source=AttendanceRecord.SourceChoices.QR,
                target_date=today,
            )

        # API QR submission blocked (HTTP 400)
        self._auth(self.emp_a, "emp-arch-qr")
        qr_res = self.client.post(
            "/api/v1/attendance/qr-submit/",
            {
                "latitude": 12.9716,
                "longitude": 77.5946,
                "qr_token": "QR-ALPHA-1",
                "event_type": "WORK_START",
            },
            format="json",
        )
        self.assertEqual(qr_res.status_code, status.HTTP_400_BAD_REQUEST)

        # API new Work Outside submission blocked (HTTP 400)
        wo_res = self.client.post(
            "/api/v1/attendance/work-outside/",
            {"event_type": "WORK_START", "reason": "Locked month"},
            format="json",
        )
        self.assertEqual(wo_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("archived", str(wo_res.data).lower())

        # API Holiday deletion blocked (HTTP 400)
        self._auth(self.owner_a1, "own-arch-hol")
        del_hol = self.client.delete(f"/api/v1/attendance/holidays/{hol.id}/")
        self.assertEqual(del_hol.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(OrganizationHoliday.objects.filter(pk=hol.id).exists())

        # Auto absence skips archived month (and still creates for non-archived org_b if not holiday)
        yesterday = today - timedelta(days=1)
        if yesterday.month == today.month:
            Employee.objects.filter(pk=self.emp_a.pk).update(created_at=timezone.now() - timedelta(days=10))
            process_auto_absence(
                target_date=yesterday,
                now_ist=datetime(today.year, today.month, today.day, 23, 59, tzinfo=IST),
            )
            self.assertFalse(
                AttendanceDailyStatus.objects.filter(employee=self.emp_a, attendance_date=yesterday).exists()
            )


class OrganizationAttendanceRulesTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.org_a = Organization.objects.create(name="Alpha Traders", code="alpha_rules")
        self.org_b = Organization.objects.create(name="Beta Traders", code="beta_rules")

        self.owner_a = Employee.objects.create_employee(
            organization=self.org_a,
            name="Owner A",
            mobile_number="9811111111",
            category=Employee.CategoryChoices.OWNER,
            password="Password123",
        )
        self.operator_a = Employee.objects.create_employee(
            organization=self.org_a,
            name="Operator A",
            mobile_number="9811111112",
            category=Employee.CategoryChoices.COMPUTER_OPERATOR,
            password="Password123",
        )
        self.emp_a = Employee.objects.create_employee(
            organization=self.org_a,
            name="Employee A",
            mobile_number="9811111113",
            category=Employee.CategoryChoices.EMPLOYEE,
            password="Password123",
        )
        self.owner_b = Employee.objects.create_employee(
            organization=self.org_b,
            name="Owner B",
            mobile_number="9822222221",
            category=Employee.CategoryChoices.OWNER,
            password="Password123",
        )
        self.emp_b = Employee.objects.create_employee(
            organization=self.org_b,
            name="Employee B",
            mobile_number="9822222222",
            category=Employee.CategoryChoices.EMPLOYEE,
            password="Password123",
        )

    def _auth(self, user, uuid):
        res = self.client.post(
            "/api/v1/auth/login/",
            {
                "organization_id": user.organization_id,
                "employee_id": user.id,
                "password": "Password123",
                "installation_uuid": uuid,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['token']}")

    def test_new_and_existing_organizations_default_to_normal_and_permissions(self):
        # 1. New organizations automatically have NORMAL for all 7 weekdays
        rule_a = OrganizationAttendanceRule.objects.get(organization=self.org_a)
        for day in OrganizationAttendanceRule.WEEKDAY_FIELDS:
            self.assertEqual(getattr(rule_a, day), "NORMAL")

        # 2. If an organization lacks a row (e.g. legacy row deleted), retrieval auto-creates NORMAL defaults
        OrganizationAttendanceRule.objects.filter(organization=self.org_b).delete()

        # 3. Employee and Computer Operator cannot view or modify rules (403)
        for staff, uuid in ((self.emp_a, "emp-rule-1"), (self.operator_a, "op-rule-1")):
            self._auth(staff, uuid)
            self.assertEqual(self.client.get("/api/v1/attendance/rules/").status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(
                self.client.put(
                    "/api/v1/attendance/rules/",
                    {"rules": {"monday": "DOUBLE"}},
                    format="json",
                ).status_code,
                status.HTTP_403_FORBIDDEN,
            )

        # 4. Owner B gets auto-initialized NORMAL rules
        self._auth(self.owner_b, "owner-b-rule-1")
        get_b = self.client.get("/api/v1/attendance/rules/")
        self.assertEqual(get_b.status_code, status.HTTP_200_OK)
        self.assertEqual(
            get_b.data["rules"],
            {day: "NORMAL" for day in OrganizationAttendanceRule.WEEKDAY_FIELDS},
        )

        # 5. Owner A updates Saturday & Monday to DOUBLE; invalid keys/values rejected; Org B unaffected
        self._auth(self.owner_a, "owner-a-rule-1")
        bad_day = self.client.put(
            "/api/v1/attendance/rules/",
            {"rules": {"funday": "DOUBLE"}},
            format="json",
        )
        self.assertEqual(bad_day.status_code, status.HTTP_400_BAD_REQUEST)

        bad_val = self.client.put(
            "/api/v1/attendance/rules/",
            {"rules": {"monday": "TRIPLE"}},
            format="json",
        )
        self.assertEqual(bad_val.status_code, status.HTTP_400_BAD_REQUEST)

        upd_a = self.client.put(
            "/api/v1/attendance/rules/",
            {"rules": {"monday": "DOUBLE", "saturday": "DOUBLE"}},
            format="json",
        )
        self.assertEqual(upd_a.status_code, status.HTTP_200_OK)
        self.assertEqual(upd_a.data["rules"]["monday"], "DOUBLE")
        self.assertEqual(upd_a.data["rules"]["saturday"], "DOUBLE")
        self.assertEqual(upd_a.data["rules"]["tuesday"], "NORMAL")

        # Org B remains untouched (all NORMAL)
        self._auth(self.owner_b, "owner-b-rule-1")
        check_b = self.client.get("/api/v1/attendance/rules/")
        self.assertEqual(check_b.data["rules"]["monday"], "NORMAL")
        self.assertEqual(check_b.data["rules"]["saturday"], "NORMAL")

    def test_double_deduction_calculations_reports_holidays_and_excel_export(self):
        # December 2026 calendar weekdays:
        # 2026-12-05 = Saturday (Double) -> FULL_ABSENT => 2 absent
        # 2026-12-07 = Monday (Double) -> HALF_DAY => 0.5 present, 1 absent
        # 2026-12-08 = Tuesday (Normal) -> FULL_ABSENT => 1 absent
        # 2026-12-09 = Wednesday (Normal) -> HALF_DAY => 0.5 present, 0.5 absent
        # 2026-12-12 = Saturday (Double) -> HOLIDAY => 0 present, 0 absent
        # 2026-12-14 = Monday (Double) -> PRESENT => 1 present, 0 absent
        sat_absent = date(2026, 12, 5)
        mon_half = date(2026, 12, 7)
        tue_absent = date(2026, 12, 8)
        wed_half = date(2026, 12, 9)
        sat_holiday = date(2026, 12, 12)
        mon_present = date(2026, 12, 14)

        self._auth(self.owner_a, "owner-a-calc")
        self.client.put(
            "/api/v1/attendance/rules/",
            {"rules": {"monday": "DOUBLE", "saturday": "DOUBLE"}},
            format="json",
        )

        OrganizationHoliday.objects.create(
            organization=self.org_a,
            holiday_date=sat_holiday,
            title="Saturday Holiday",
        )
        AttendanceDailyStatus.objects.create(
            organization=self.org_a,
            employee=self.emp_a,
            attendance_date=sat_absent,
            status=AttendanceDailyStatus.StatusChoices.FULL_ABSENT,
            source=AttendanceDailyStatus.SourceChoices.MANUAL_OWNER,
            marked_by=self.owner_a,
        )
        AttendanceDailyStatus.objects.create(
            organization=self.org_a,
            employee=self.emp_a,
            attendance_date=mon_half,
            status=AttendanceDailyStatus.StatusChoices.HALF_DAY,
            source=AttendanceDailyStatus.SourceChoices.MANUAL_OWNER,
            marked_by=self.owner_a,
        )
        AttendanceDailyStatus.objects.create(
            organization=self.org_a,
            employee=self.emp_a,
            attendance_date=tue_absent,
            status=AttendanceDailyStatus.StatusChoices.FULL_ABSENT,
            source=AttendanceDailyStatus.SourceChoices.MANUAL_OWNER,
            marked_by=self.owner_a,
        )
        AttendanceDailyStatus.objects.create(
            organization=self.org_a,
            employee=self.emp_a,
            attendance_date=wed_half,
            status=AttendanceDailyStatus.StatusChoices.HALF_DAY,
            source=AttendanceDailyStatus.SourceChoices.MANUAL_OWNER,
            marked_by=self.owner_a,
        )
        AttendanceRecord.objects.create(
            organization=self.org_a,
            employee=self.emp_a,
            attendance_date=mon_present,
            event_type=AttendanceEventType.WORK_START,
            source=AttendanceRecord.SourceChoices.QR,
            recorded_at=datetime(2026, 12, 14, 9, 0, tzinfo=IST),
        )

        # Total Present = 0.5 (Mon half) + 0.5 (Wed half) + 1.0 (Mon present) = 2.0
        # Total Absent  = 2.0 (Sat full) + 1.0 (Mon half) + 1.0 (Tue full) + 0.5 (Wed half) = 4.5
        rep_res = self.client.get(
            f"/api/v1/attendance/monitoring/employees/{self.emp_a.id}/report/?year=2026&month=12"
        )
        self.assertEqual(rep_res.status_code, status.HTTP_200_OK)
        self.assertEqual(rep_res.data["report"]["total_present_days"], 2)
        self.assertEqual(rep_res.data["report"]["total_absent_days"], 4.5)

        # Staff profile monthly summary reflects exact same numbers
        self._auth(self.emp_a, "emp-a-calc")
        prof_res = self.client.get("/api/v1/auth/profile/?year=2026&month=12")
        if prof_res.data["monthly_attendance_summary"]["month"] == 12:
            self.assertEqual(prof_res.data["monthly_attendance_summary"]["total_absent_days"], 4.5)

        # Excel archival workbook matches the exact same totals
        xlsx_bytes, metadata = generate_monthly_attendance_workbook(self.org_a, 2026, 12)
        validate_monthly_attendance_workbook(xlsx_bytes, metadata)
        self.assertEqual(metadata["total_present_days_sum"], Decimal("2.0"))
        self.assertEqual(metadata["total_absent_days_sum"], Decimal("4.5"))

        # Org B with same statuses still gets Normal 1x/0.5x calculation (not affected by Org A)
        AttendanceDailyStatus.objects.create(
            organization=self.org_b,
            employee=self.emp_b,
            attendance_date=sat_absent,
            status=AttendanceDailyStatus.StatusChoices.FULL_ABSENT,
            source=AttendanceDailyStatus.SourceChoices.MANUAL_OWNER,
            marked_by=self.owner_b,
        )
        self._auth(self.owner_b, "owner-b-calc")
        rep_b = self.client.get(
            f"/api/v1/attendance/monitoring/employees/{self.emp_b.id}/report/?year=2026&month=12"
        )
        self.assertEqual(rep_b.data["report"]["total_absent_days"], 1)

        # Changing Saturday from DOUBLE back to NORMAL updates subsequent report calculation
        self._auth(self.owner_a, "owner-a-calc")
        self.client.put(
            "/api/v1/attendance/rules/",
            {"rules": {"saturday": "NORMAL"}},
            format="json",
        )
        rep_after = self.client.get(
            f"/api/v1/attendance/monitoring/employees/{self.emp_a.id}/report/?year=2026&month=12"
        )
        # Now Absent = 1.0 (Sat full) + 1.0 (Mon half, still Double) + 1.0 (Tue full) + 0.5 (Wed half) = 3.5
        self.assertEqual(rep_after.data["report"]["total_absent_days"], 3.5)


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL advisory lock support")
class PostgresArchivalConcurrencyTests(TransactionTestCase):
    def test_advisory_lock_key_distinct_and_postgres_serializes_same_org_month(self):
        from attendance.services import _month_advisory_lock_key

        self.assertNotEqual(
            _month_advisory_lock_key(1, 2026, 1),
            _month_advisory_lock_key(2, 2026, 1),
        )
        self.assertNotEqual(
            _month_advisory_lock_key(1, 2026, 1),
            _month_advisory_lock_key(1, 2026, 2),
        )

        # Verify actual PostgreSQL blocking between concurrent transactions sharing (org, year, month)
        import threading
        from django.db import connections
        from attendance.services import acquire_month_attendance_lock

        acquired_by_second = threading.Event()
        first_ready = threading.Event()
        release_first = threading.Event()

        def worker_two():
            first_ready.wait(timeout=5)
            with transaction.atomic():
                acquire_month_attendance_lock(42, 2026, 12)
                acquired_by_second.set()
            connections.close_all()

        t = threading.Thread(target=worker_two)
        with transaction.atomic():
            acquire_month_attendance_lock(42, 2026, 12)
            t.start()
            first_ready.set()
            # While thread 1 holds pg_advisory_xact_lock, thread 2 cannot acquire it yet
            self.assertFalse(acquired_by_second.wait(timeout=0.3))
        t.join(timeout=5)
        self.assertTrue(acquired_by_second.is_set())
