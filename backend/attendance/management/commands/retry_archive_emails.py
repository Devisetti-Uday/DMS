"""Django management command to retry failed or pending monthly attendance archive emails."""

from datetime import date
from django.core.management.base import BaseCommand

from attendance.archival_service import archive_month_for_organization
from attendance.models import AttendanceArchiveExport
from attendance.services import get_ist_today, get_retention_cutoff_date


class Command(BaseCommand):
    help = "Retries archive email delivery for failed/unverified monthly attendance exports."

    def add_arguments(self, parser):
        parser.add_argument(
            "--delete-if-eligible",
            action="store_true",
            help="If an archive's month is past the retention cutoff and email succeeds, delete DB records.",
        )

    def handle(self, *args, **options):
        cutoff = get_retention_cutoff_date(get_ist_today())
        pending = AttendanceArchiveExport.objects.exclude(
            email_status=AttendanceArchiveExport.EmailStatusChoices.SENT
        ).select_related("organization")

        if not pending.exists():
            self.stdout.write("No failed or pending archive emails to retry.")
            return

        for item in pending:
            is_expired = date(item.report_year, item.report_month, 1) < cutoff
            should_delete = bool(options.get("delete_if_eligible")) and is_expired
            updated = archive_month_for_organization(
                organization=item.organization,
                year=item.report_year,
                month=item.report_month,
                delete_after_archive=should_delete,
            )
            self.stdout.write(
                f"{item.organization.name} ({item.report_year}-{item.report_month:02d}): "
                f"email_status={updated.email_status}, db_deleted={updated.db_deleted}"
            )
