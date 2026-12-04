"""Management command to register an Organization and initial Owner account."""

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils.text import slugify

from accounts.models import Employee, Organization, OrganizationLocation, OrganizationQR


class Command(BaseCommand):
    help = "Creates an organization with an initial Owner account and QR configuration."

    def add_arguments(self, parser):
        parser.add_argument("--org-name", required=True, help="Organization display name")
        parser.add_argument("--org-code", required=False, help="Unique organization slug")
        parser.add_argument("--owner-name", required=True, help="Initial Owner name")
        parser.add_argument("--owner-mobile", required=True, help="Initial Owner mobile number")
        parser.add_argument("--owner-password", required=True, help="Initial Owner password")
        parser.add_argument("--lat", type=float, required=False, help="Optional initial latitude")
        parser.add_argument("--lng", type=float, required=False, help="Optional initial longitude")

    def handle(self, *args, **options):
        org_name = options["org_name"].strip()
        org_code = (options.get("org_code") or slugify(org_name)).strip()

        with transaction.atomic():
            org, created = Organization.objects.get_or_create(
                code=org_code,
                defaults={"name": org_name, "is_active": True},
            )
            if created:
                self.stdout.write(self.style.SUCCESS(f"Created organization: {org.name} (id={org.id})"))
            else:
                self.stdout.write(f"Using existing organization: {org.name} (id={org.id})")

            owner = Employee.objects.filter(
                organization=org,
                mobile_number=options["owner_mobile"].strip(),
            ).first()
            if not owner:
                owner = Employee.objects.create_employee(
                    organization=org,
                    name=options["owner_name"],
                    mobile_number=options["owner_mobile"],
                    category=Employee.CategoryChoices.OWNER,
                    password=options["owner_password"],
                )
                self.stdout.write(self.style.SUCCESS(f"Created Owner: {owner.name} (id={owner.id})"))

            qr, qr_created = OrganizationQR.objects.get_or_create(
                organization=org,
                defaults={
                    "qr_token": OrganizationQR.generate_token(org.id),
                    "regenerated_by": owner,
                },
            )
            if qr_created:
                self.stdout.write(self.style.SUCCESS(f"Generated Org QR token: {qr.qr_token}"))

            if options.get("lat") is not None and options.get("lng") is not None:
                OrganizationLocation.objects.update_or_create(
                    organization=org,
                    defaults={
                        "latitude": options["lat"],
                        "longitude": options["lng"],
                        "radius_meters": 100,
                        "updated_by": owner,
                    },
                )
                self.stdout.write(self.style.SUCCESS("Configured OrganizationLocation."))
