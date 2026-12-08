"""Administrator recovery command to release an Owner's device binding and active sessions."""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import AuthSession, DeviceInstallation, Employee, Organization


class Command(BaseCommand):
    help = (
        "Administrator-assisted recovery: revokes active sessions and releases device bindings "
        "for a locked-out Owner (or specified employee) after app uninstall/data clear."
    )

    def add_arguments(self, parser):
        parser.add_argument("--org-code", type=str, help="Organization slug/code")
        parser.add_argument("--org-id", type=int, help="Organization numeric ID")
        parser.add_argument("--mobile", type=str, help="Owner mobile number")
        parser.add_argument("--employee-id", type=int, help="Owner employee ID")
        parser.add_argument(
            "--allow-any-role",
            action="store_true",
            help="Allow recovering non-Owner accounts via CLI as well.",
        )

    def handle(self, *args, **options):
        org_code = options.get("org_code")
        org_id = options.get("org_id")
        mobile = options.get("mobile")
        employee_id = options.get("employee_id")

        if not org_code and not org_id:
            raise CommandError("Specify either --org-code or --org-id.")
        if not mobile and not employee_id:
            raise CommandError("Specify either --mobile or --employee-id.")

        org_filter = {"code": org_code.strip()} if org_code else {"pk": org_id}
        org = Organization.objects.filter(**org_filter).first()
        if not org:
            raise CommandError("Organization not found.")

        emp_qs = Employee.objects.filter(organization=org)
        if employee_id:
            emp_qs = emp_qs.filter(pk=employee_id)
        else:
            emp_qs = emp_qs.filter(mobile_number=mobile.strip())

        employee = emp_qs.first()
        if not employee:
            raise CommandError("Employee account not found in the specified organization.")

        if not employee.is_owner and not options.get("allow_any_role"):
            raise CommandError(
                "Target account is not an Owner. Use the Owner's Employee Management screen, "
                "or pass --allow-any-role explicitly."
            )

        with transaction.atomic():
            locked = Employee.objects.select_for_update().get(pk=employee.pk)
            now = timezone.now()
            revoked = AuthSession.objects.filter(employee=locked, is_active=True).update(
                is_active=False,
                logged_out_at=now,
            )
            released, _ = DeviceInstallation.objects.filter(employee=locked).delete()

        self.stdout.write(
            self.style.SUCCESS(
                f"Recovered device access for {locked.name} ({locked.get_category_display()}) "
                f"in {org.name}: revoked {revoked} session(s), released {released} device binding(s)."
            )
        )
