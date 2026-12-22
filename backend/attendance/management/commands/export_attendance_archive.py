"""Django management command to manually export/archive a month's attendance workbook."""

from django.core.management.base import BaseCommand, CommandError

from accounts.models import Organization
from attendance.archival_service import archive_month_for_organization


class Command(BaseCommand):
    help = "Generates, validates, and emails a monthly attendance Excel archive in memory."

    def add_arguments(self, parser):
        parser.add_argument("--org-id", type=int, help="Organization ID")
        parser.add_argument("--org-code", type=str, help="Organization code/slug")
        parser.add_argument("--year", type=int, required=True, help="Reporting year (e.g. 2026)")
        parser.add_argument("--month", type=int, required=True, help="Reporting month (1-12)")
        parser.add_argument(
            "--delete-after-archive",
            action="store_true",
            help="Delete DB records after verified archive & email success (disabled by default for manual export).",
        )

    def handle(self, *args, **options):
        org_id = options.get("org_id")
        org_code = options.get("org_code")
        year = options["year"]
        month = options["month"]

        if month < 1 or month > 12:
            raise CommandError("--month must be between 1 and 12.")
        if not org_id and not org_code:
            raise CommandError("Provide --org-id or --org-code.")

        org = (
            Organization.objects.filter(pk=org_id).first()
            if org_id
            else Organization.objects.filter(code=org_code.strip()).first()
        )
        if not org:
            raise CommandError("Organization not found.")

        export_obj = archive_month_for_organization(
            organization=org,
            year=year,
            month=month,
            delete_after_archive=bool(options.get("delete_after_archive")),
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Archive export {export_obj.file_name}: "
                f"verified={export_obj.archive_verified}, "
                f"email_status={export_obj.email_status}, "
                f"db_deleted={export_obj.db_deleted}"
            )
        )
        if export_obj.failure_details:
            self.stdout.write(self.style.WARNING(f"Details: {export_obj.failure_details}"))
