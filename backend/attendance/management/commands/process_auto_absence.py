"""Django management command to run automatic Full-Day Absence processing after 11:59 PM IST."""

from datetime import datetime
from django.core.management.base import BaseCommand, CommandError

from attendance.services import process_auto_absence


class Command(BaseCommand):
    help = "Marks employees who did not record Work Start as Full Day Absent (skips holidays and current day before 23:59 IST)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            type=str,
            help="Optional target IST date in YYYY-MM-DD format.",
        )

    def handle(self, *args, **options):
        target_date = None
        if options.get("date"):
            try:
                target_date = datetime.strptime(options["date"], "%Y-%m-%d").date()
            except ValueError as exc:
                raise CommandError("Invalid --date format. Use YYYY-MM-DD.") from exc

        result = process_auto_absence(target_date=target_date)
        self.stdout.write(self.style.SUCCESS(f"Auto-absence processed: {result}"))
