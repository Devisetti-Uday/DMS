"""Django management command to enforce calendar-month attendance retention."""

from datetime import datetime
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand, CommandError

from attendance.services import purge_expired_attendance


class Command(BaseCommand):
    help = (
        "Deletes expired attendance records by calendar month "
        "(January on May 1, February on June 1, March on July 1, etc.). "
        "Supports --dry-run to inspect affected data without deleting anything."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            type=str,
            help="Optional IST evaluation date in YYYY-MM-DD format.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview which months and record counts would be deleted without modifying the database.",
        )

    def handle(self, *args, **options):
        now_ist = None
        if options.get("date"):
            try:
                parsed = datetime.strptime(options["date"], "%Y-%m-%d")
                now_ist = parsed.replace(hour=0, minute=5, tzinfo=ZoneInfo("Asia/Kolkata"))
            except ValueError as exc:
                raise CommandError("Invalid --date format. Use YYYY-MM-DD.") from exc

        dry_run = bool(options.get("dry_run"))
        result = purge_expired_attendance(now_ist=now_ist, dry_run=dry_run)
        months_str = ", ".join(result["affected_months"]) if result["affected_months"] else "None"

        if dry_run:
            self.stdout.write(
                self.style.WARNING(
                    "DRY RUN (no records deleted)\n"
                    f"  Current IST Date: {result['evaluated_date']}\n"
                    f"  Retention Cutoff (delete strictly before): {result['cutoff_exclusive_date']}\n"
                    f"  Affected Attendance Months: {months_str}\n"
                    f"  AttendanceRecord rows to delete: {result['would_delete_records']}\n"
                    f"  AttendanceDailyStatus rows to delete: {result['would_delete_daily_statuses']}\n"
                    f"  WorkOutsideRequest rows to delete: {result['would_delete_work_outside_requests']}\n"
                    f"  ManualAttendanceAudit rows to delete: {result['would_delete_manual_audits']}\n"
                    f"  Total Affected Records: {result['total_affected_records']}"
                )
            )
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Attendance retention executed ({result['evaluated_date']}, "
                    f"cutoff < {result['cutoff_exclusive_date']}, months: {months_str}): "
                    f"records={result['deleted_records']}, "
                    f"statuses={result['deleted_daily_statuses']}, "
                    f"work_outside={result['deleted_work_outside_requests']}, "
                    f"audits={result['deleted_manual_audits']}"
                )
            )
