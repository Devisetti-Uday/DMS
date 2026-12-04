"""Django management command to enforce calendar-month attendance retention."""

from datetime import datetime
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand, CommandError

from attendance.services import purge_expired_attendance


class Command(BaseCommand):
    help = (
        "Deletes expired attendance records by calendar month "
        "(January on May 1, February on June 1, March on July 1, etc.)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            type=str,
            help="Optional IST evaluation date in YYYY-MM-DD format.",
        )

    def handle(self, *args, **options):
        now_ist = None
        if options.get("date"):
            try:
                parsed = datetime.strptime(options["date"], "%Y-%m-%d")
                now_ist = parsed.replace(hour=0, minute=5, tzinfo=ZoneInfo("Asia/Kolkata"))
            except ValueError as exc:
                raise CommandError("Invalid --date format. Use YYYY-MM-DD.") from exc

        result = purge_expired_attendance(now_ist=now_ist)
        self.stdout.write(self.style.SUCCESS(f"Attendance retention processed: {result}"))
