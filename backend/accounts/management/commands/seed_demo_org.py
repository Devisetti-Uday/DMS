
"""Management command to register an Organization and initial Owner account."""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.text import slugify
from getpass import getpass

from accounts.models import (
    Employee,
    Organization,
    OrganizationLocation,
    OrganizationQR,
)


class Command(BaseCommand):
    help = "Creates an organization with an initial Owner account and QR configuration."

    def add_arguments(self, parser):
        parser.add_argument("--org-name", required=True, help="Organization display name")
        parser.add_argument("--org-code", required=False, help="Unique organization slug")
        parser.add_argument("--owner-name", required=True, help="Initial Owner name")
        parser.add_argument("--owner-mobile", required=True, help="Initial Owner mobile number")
        parser.add_argument("--owner-password",required=False,help="Initial Owner password (otherwise prompted securely)")
        parser.add_argument("--lat", type=float, required=False, help="Optional initial latitude")
        parser.add_argument("--lng", type=float, required=False, help="Optional initial longitude")

    def handle(self, *args, **options):
        org_name = options["org_name"].strip()
        org_code = (options.get("org_code") or slugify(org_name)).strip()
        owner_name = options["owner_name"].strip()
        owner_mobile = options["owner_mobile"].strip()
        owner_password = options.get("owner_password") or getpass("Enter initial Owner password: ")

        lat = options.get("lat")
        lng = options.get("lng")

        if not org_name or not org_code or not owner_name or not owner_mobile:
            raise CommandError("Organization name, code, owner name and mobile are required.")

        if not owner_password:
            raise CommandError("Owner password cannot be empty.")

        if (lat is None) != (lng is None):
            raise CommandError("Provide both --lat and --lng, or neither.")

        with transaction.atomic():
            org, created = Organization.objects.get_or_create(
                code=org_code,
                defaults={
                    "name": org_name,
                    "is_active": True,
                },
            )

            if created:
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Created organization: {org.name} (id={org.id})"
                    )
                )
            else:
                self.stdout.write(f"Using existing organization: {org.name} (id={org.id})")

            owner = Employee.objects.filter(
                organization=org,
                mobile_number=owner_mobile,
            ).first()

            if owner:
                if owner.category != Employee.CategoryChoices.OWNER:
                    raise CommandError(
                        "The supplied mobile number belongs to an existing "
                        "non-Owner employee. Use a different mobile number."
                    )

                self.stdout.write(f"Using existing Owner: {owner.name} (id={owner.id})")
            else:
                owner = Employee.objects.create_employee(
                    organization=org,
                    name=owner_name,
                    mobile_number=owner_mobile,
                    category=Employee.CategoryChoices.OWNER,
                    password=owner_password,
                )

                self.stdout.write(
                    self.style.SUCCESS(
                        f"Created Owner: {owner.name} (id={owner.id})"
                    )
                )

            _, qr_created = OrganizationQR.objects.get_or_create(
                organization=org,
                defaults={
                    "qr_token": OrganizationQR.generate_token(org.id),
                    "regenerated_by": owner,
                },
            )

            if qr_created:
                self.stdout.write(self.style.SUCCESS("Generated organization QR configuration."))
            else:
                self.stdout.write("Organization QR configuration already exists.")

            if lat is not None and lng is not None:
                OrganizationLocation.objects.update_or_create(
                    organization=org,
                    defaults={
                        "latitude": lat,
                        "longitude": lng,
                        "radius_meters": 100,
                        "updated_by": owner,
                    },
                )
                self.stdout.write(self.style.SUCCESS("Configured OrganizationLocation."))
