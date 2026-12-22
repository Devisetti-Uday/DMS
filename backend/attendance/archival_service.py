
"""Safe, idempotent in-memory monthly attendance archive, email, and retention deletion."""

import calendar
import hashlib
from datetime import date, datetime
from typing import Optional

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import connection, transaction
from django.utils import timezone

from accounts.models import Organization, OrganizationEmailConfig
from attendance.excel_archive import (
    generate_monthly_attendance_workbook,
    validate_monthly_attendance_workbook,
)
from attendance.models import (
    AttendanceArchiveExport,
    AttendanceDailyStatus,
    AttendanceRecord,
    ManualAttendanceAudit,
    WorkOutsideRequest,
)
from attendance.services import (
    acquire_month_attendance_lock,
    get_ist_now,
    get_retention_cutoff_date,
)


SENT = AttendanceArchiveExport.EmailStatusChoices.SENT
PROCESSING = AttendanceArchiveExport.EmailStatusChoices.PROCESSING
FAILED = AttendanceArchiveExport.EmailStatusChoices.FAILED
MISSING_EMAIL = AttendanceArchiveExport.EmailStatusChoices.MISSING_OR_UNVERIFIED


def _month_date_range(year: int, month: int) -> tuple[date, date]:
    _, num_days = calendar.monthrange(year, month)
    return date(year, month, 1), date(year, month, num_days)


def _month_queryset(model, organization, start_date, end_date):
    return model.objects.filter(
        organization=organization,
        attendance_date__range=(start_date, end_date),
    )


def _send_archive_email(
    organization: Organization,
    year: int,
    month: int,
    recipient_email: str,
    file_name: str,
    xlsx_bytes: bytes,
) -> int:
    """Send the workbook and return the email backend's accepted-message count."""
    month_name = calendar.month_name[month]

    msg = EmailMessage(
        subject=(
            f"DMS Monthly Attendance Archive - "
            f"{organization.name} ({month_name} {year})"
        ),
        body=(
            f"Hello,\n\n"
            f"Attached is the verified monthly attendance Excel report for "
            f"{organization.name} for {month_name} {year} (IST).\n\n"
            "Worksheets included:\n"
            "1. Monthly Summary\n"
            "2. Daily Attendance\n"
            "3. Manual Attendance Changes\n"
            "4. Outside Work Requests\n\n"
            "Please keep this Excel workbook for your records."
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[recipient_email],
    )

    msg.attach(
        file_name,
        xlsx_bytes,
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    return msg.send(fail_silently=False)


def _get_or_create_export(organization, year, month):
    return AttendanceArchiveExport.objects.select_for_update().get_or_create(
        organization=organization,
        report_year=year,
        report_month=month,
        defaults={
            "file_name": (
                f"DMS_Attendance_{organization.code}_{month:02d}_{year}.xlsx"
            ),
        },
    )


def _store_workbook_metadata(export_obj, xlsx_bytes, metadata):
    export_obj.file_name = metadata["file_name"]
    export_obj.file_sha256 = hashlib.sha256(xlsx_bytes).hexdigest()
    export_obj.file_size_bytes = len(xlsx_bytes)
    export_obj.employee_count = metadata["employee_count"]
    export_obj.attendance_record_count = metadata["attendance_record_count"]
    export_obj.daily_status_count = metadata["daily_status_count"]
    export_obj.manual_audit_count = metadata["manual_audit_count"]
    export_obj.work_outside_request_count = metadata["work_outside_request_count"]
    export_obj.total_present_days_sum = metadata["total_present_days_sum"]
    export_obj.total_absent_days_sum = metadata["total_absent_days_sum"]
    export_obj.archive_verified = True


def _prepare_archive(organization, year, month):
    """
    Prepare and validate the workbook while holding the month lock.

    PROCESSING is committed before the SMTP operation begins. This prevents
    concurrent archive jobs and attendance writes from proceeding as though
    the month were still editable.
    """
    with transaction.atomic():
        acquire_month_attendance_lock(organization.id, year, month)

        export_obj, _ = _get_or_create_export(organization, year, month)

        if export_obj.db_deleted:
            return export_obj, None, None, "already_deleted"

        if export_obj.email_status == SENT:
            return export_obj, None, None, "already_sent"

        if export_obj.email_status == PROCESSING:
            return export_obj, None, None, "processing"

        try:
            xlsx_bytes, metadata = generate_monthly_attendance_workbook(
                organization, year, month
            )
            validate_monthly_attendance_workbook(xlsx_bytes, metadata)
        except Exception as exc:
            export_obj.archive_verified = False
            export_obj.email_status = FAILED
            export_obj.failure_details = (
                f"Excel generation/validation failed: {exc}"
            )
            export_obj.save(
                update_fields=[
                    "archive_verified",
                    "email_status",
                    "failure_details",
                    "updated_at",
                ]
            )
            return export_obj, None, None, "generation_failed"

        _store_workbook_metadata(export_obj, xlsx_bytes, metadata)

        email_cfg = OrganizationEmailConfig.objects.filter(
            organization=organization
        ).first()

        if (
            not email_cfg
            or not email_cfg.email
            or not email_cfg.is_verified
        ):
            export_obj.email_destination = (
                email_cfg.email if email_cfg else ""
            )
            export_obj.email_status = MISSING_EMAIL
            export_obj.failure_details = (
                "Workbook validated in memory, but no verified Owner email "
                "is configured. Attendance records were NOT deleted."
            )
            export_obj.save()
            return export_obj, None, None, "missing_email"

        export_obj.email_destination = email_cfg.email
        export_obj.email_status = PROCESSING
        export_obj.failure_details = (
            "Email delivery is being attempted. If the process stops before "
            "delivery status is recorded, verify the recipient inbox and "
            "mail-provider logs before taking further action."
        )
        export_obj.save()

        return export_obj, xlsx_bytes, email_cfg.email, "ready_to_send"


def _delete_expired_month_records(organization, start_date, end_date):
    """
    Delete the four attendance-related datasets for one organization/month.

    This function is called inside _complete_deletion's atomic transaction.
    If any deletion fails, the transaction rolls back all four deletions.
    """
    records_qs = _month_queryset(
        AttendanceRecord, organization, start_date, end_date
    )
    statuses_qs = _month_queryset(
        AttendanceDailyStatus, organization, start_date, end_date
    )
    requests_qs = _month_queryset(
        WorkOutsideRequest, organization, start_date, end_date
    )
    audits_qs = _month_queryset(
        ManualAttendanceAudit, organization, start_date, end_date
    )

    counts = {
        "records": records_qs.count(),
        "statuses": statuses_qs.count(),
        "requests": requests_qs.count(),
        "audits": audits_qs.count(),
    }

    records_qs.delete()
    statuses_qs.delete()
    requests_qs.delete()
    audits_qs.delete()

    return counts


def _complete_deletion(organization, year, month):
    """
    Delete records only for an archive already marked SENT.

    The archive row's SENT status is committed independently of this
    deletion transaction. A deletion failure therefore cannot undo SENT.
    """
    start_date, end_date = _month_date_range(year, month)

    try:
        with transaction.atomic():
            acquire_month_attendance_lock(organization.id, year, month)

            export_obj = AttendanceArchiveExport.objects.select_for_update().get(
                organization=organization,
                report_year=year,
                report_month=month,
            )

            if export_obj.db_deleted:
                return export_obj, {
                    "records": 0,
                    "statuses": 0,
                    "requests": 0,
                    "audits": 0,
                }

            if export_obj.email_status != SENT or not export_obj.archive_verified:
                export_obj.failure_details = (
                    "Deletion blocked: the archive has not been verified "
                    "and successfully emailed."
                )
                export_obj.save(
                    update_fields=["failure_details", "updated_at"]
                )
                return export_obj, {
                    "records": 0,
                    "statuses": 0,
                    "requests": 0,
                    "audits": 0,
                }

            # All deletions happen inside this transaction.
            # Any failure rolls back all four datasets.
            counts = _delete_expired_month_records(
                organization,
                start_date,
                end_date,
            )

            export_obj.db_deleted = True
            export_obj.db_deleted_at = timezone.now()
            export_obj.failure_details = ""
            export_obj.save(
                update_fields=[
                    "db_deleted",
                    "db_deleted_at",
                    "failure_details",
                    "updated_at",
                ]
            )

            return export_obj, counts

    except Exception as exc:
        # The deletion transaction has rolled back. Preserve SENT and
        # record the deletion failure separately.
        with transaction.atomic():
            acquire_month_attendance_lock(organization.id, year, month)

            export_obj = AttendanceArchiveExport.objects.select_for_update().get(
                organization=organization,
                report_year=year,
                report_month=month,
            )

            export_obj.failure_details = (
                f"Archive email sent, but database deletion failed: {exc}"
            )
            export_obj.save(
                update_fields=["failure_details", "updated_at"]
            )

        return export_obj, {
            "records": 0,
            "statuses": 0,
            "requests": 0,
            "audits": 0,
        }


def archive_month_for_organization(
    organization: Organization,
    year: int,
    month: int,
    delete_after_archive: bool = True,
) -> AttendanceArchiveExport:
    """
    Archive one organization/month.

    Email is sent outside a database transaction. PROCESSING prevents
    automatic duplicate sends and blocks attendance modifications.

    A PROCESSING export is deliberately not retried automatically because
    the previous SMTP attempt may have succeeded even if the application
    did not record the result.
    """
    export_obj, xlsx_bytes, recipient_email, action = _prepare_archive(
        organization, year, month
    )

    if action in {
        "already_deleted",
        "processing",
        "generation_failed",
        "missing_email",
    }:
        return export_obj

    if action == "already_sent":
        if delete_after_archive and export_obj.archive_verified:
            export_obj, _ = _complete_deletion(
                organization, year, month
            )
        return export_obj

    if action != "ready_to_send":
        return export_obj

    # SMTP must not run inside a database transaction.
    try:
        accepted_count = _send_archive_email(
            organization=organization,
            year=year,
            month=month,
            recipient_email=recipient_email,
            file_name=export_obj.file_name,
            xlsx_bytes=xlsx_bytes,
        )

        if accepted_count != 1:
            # Treat this as uncertain. Do not automatically resend.
            export_obj.failure_details = (
                "The email backend did not confirm exactly one accepted "
                "message. Verify delivery before manually changing the "
                "PROCESSING state. Attendance records were preserved."
            )
            export_obj.save(
                update_fields=["failure_details", "updated_at"]
            )
            return export_obj

    except Exception as exc:
        # The provider may have accepted the message before the exception.
        # Keep PROCESSING to avoid accidental duplicate email delivery.
        export_obj.failure_details = (
            "Email delivery outcome is uncertain. Check the Owner inbox "
            "and mail-provider logs before retrying. "
            f"Details: {exc}. Attendance records were preserved."
        )
        export_obj.save(
            update_fields=["failure_details", "updated_at"]
        )
        return export_obj

    # The backend confirmed acceptance. Persist SENT in its own transaction.
    with transaction.atomic():
        acquire_month_attendance_lock(organization.id, year, month)

        export_obj = AttendanceArchiveExport.objects.select_for_update().get(
            organization=organization,
            report_year=year,
            report_month=month,
        )

        if export_obj.email_status != PROCESSING:
            # Do not overwrite an unexpected state.
            return export_obj

        export_obj.email_status = SENT
        export_obj.email_sent_at = timezone.now()
        export_obj.failure_details = ""
        export_obj.save(
            update_fields=[
                "email_status",
                "email_sent_at",
                "failure_details",
                "updated_at",
            ]
        )

    # Deletion is a separate transaction and can be retried without resending.
    if delete_after_archive:
        export_obj, _ = _complete_deletion(
            organization, year, month
        )

    return export_obj


def archive_and_purge_expired_attendance(
    now_ist: Optional[datetime] = None,
    dry_run: bool = False,
) -> dict:
    """
    Find expired months, archive them, email verified Owner addresses,
    and delete records only after successful email acceptance.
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

    if dry_run:
        organizations_preview = []

        for org_id, year, month in sorted(org_months):
            org = Organization.objects.get(pk=org_id)
            cfg = OrganizationEmailConfig.objects.filter(
                organization=org
            ).first()

            verified_email = (
                cfg.email
                if cfg and cfg.email and cfg.is_verified
                else None
            )

            organizations_preview.append(
                {
                    "organization": org.name,
                    "month": f"{year:04d}-{month:02d}",
                    "verified_email": verified_email,
                    "has_verified_recipient": bool(verified_email),
                }
            )

        return {
            "dry_run": True,
            "evaluated_date": today_ist.isoformat(),
            "cutoff_exclusive_date": cutoff_exclusive_date.isoformat(),
            "affected_months": affected_months,
            "organizations_preview": organizations_preview,
            "deleted_records": 0,
            "deleted_daily_statuses": 0,
            "deleted_work_outside_requests": 0,
            "deleted_manual_audits": 0,
            "would_delete_records": rec_count,
            "would_delete_daily_statuses": status_count,
            "would_delete_work_outside_requests": wo_count,
            "would_delete_manual_audits": audit_count,
            "total_affected_records": (
                rec_count + status_count + wo_count + audit_count
            ),
            "archived_exports": [],
        }

    exports_summary = []
    deleted_records = 0
    deleted_statuses = 0
    deleted_requests = 0
    deleted_audits = 0

    for org_id, year, month in sorted(org_months):
        org = Organization.objects.get(pk=org_id)

        export_obj = archive_month_for_organization(
            org,
            year,
            month,
            delete_after_archive=True,
        )

        if export_obj.db_deleted:
            deleted_records += export_obj.attendance_record_count
            deleted_statuses += export_obj.daily_status_count
            deleted_requests += export_obj.work_outside_request_count
            deleted_audits += export_obj.manual_audit_count

        exports_summary.append(
            {
                "organization_id": org.id,
                "organization": org.name,
                "month": f"{year:04d}-{month:02d}",
                "file_name": export_obj.file_name,
                "archive_verified": export_obj.archive_verified,
                "email_status": export_obj.email_status,
                "db_deleted": export_obj.db_deleted,
                "failure_details": export_obj.failure_details,
            }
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
        "total_affected_records": (
            rec_count + status_count + wo_count + audit_count
        ),
        "archived_exports": exports_summary,
    }
