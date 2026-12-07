
"""Management command to register an Organization and initial Owner account."""

from getpass import getpass

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.text import slugify

from accounts.models import (
    Employee,
    Organization,
    OrganizationLocation,
    OrganizationQR,
)


class Command(BaseCommand):
    help = "Creates an organization with an initial Owner account and QR configuration."

    def add_arguments(self, parser):
        pass

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS("\n===== DMS INITIAL SETUP =====\n"))

        # Organization details
        org_name = input("Enter Organization name: ").strip()
        org_code = slugify(org_name)

        # Owner details
        owner_name = input("Enter Owner name: ").strip()
        owner_mobile = input("Enter Owner mobile number: ").strip()

        # Secure password input
        owner_password = getpass("Enter Owner password: ")
        confirm_password = getpass("Re-enter Owner password: ")

        # Optional organization location
        set_location = input(
            "Do you want to set organization location now? (y/N): "
        ).strip().lower()

        lat = None
        lng = None

        if set_location == "y":
            try:
                lat = float(input("Enter organization latitude: ").strip())
                lng = float(input("Enter organization longitude: ").strip())
            except ValueError:
                raise CommandError("Invalid latitude or longitude.")

            if not (-90 <= lat <= 90 and -180 <= lng <= 180):
                raise CommandError("Latitude or longitude is outside valid ranges.")

        # Validate required details
        if not org_name or not org_code:
            raise CommandError("Organization name cannot be empty.")

        if not owner_name:
            raise CommandError("Owner name cannot be empty.")

        if not owner_mobile:
            raise CommandError("Owner mobile number cannot be empty.")

        if not owner_password:
            raise CommandError("Owner password cannot be empty.")

        if owner_password != confirm_password:
            raise CommandError("Passwords do not match.")

        # Create organization, owner and QR configuration atomically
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
                        f"Created Organization: {org.name} (ID: {org.id})"
                    )
                )
            else:
                if org.name != org_name:
                    raise CommandError(
                        "An organization with this generated code already exists "
                        "under a different name. Please check the organization name."
                    )

                self.stdout.write(
                    f"Using existing Organization: {org.name} (ID: {org.id})"
                )

            # Find existing Owner
            owner = Employee.objects.filter(
                organization=org,
                mobile_number=owner_mobile,
            ).first()

            if owner:
                if owner.category != Employee.CategoryChoices.OWNER:
                    raise CommandError(
                        "This mobile number belongs to an existing "
                        "non-Owner employee. Use a different mobile number."
                    )

                self.stdout.write(
                    f"Using existing Owner: {owner.name} (ID: {owner.id})"
                )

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
                        f"Created Owner: {owner.name} (ID: {owner.id})"
                    )
                )

            # Generate organization QR configuration
            _, qr_created = OrganizationQR.objects.get_or_create(
                organization=org,
                defaults={
                    "qr_token": OrganizationQR.generate_token(org.id),
                    "regenerated_by": owner,
                },
            )

            if qr_created:
                self.stdout.write(
                    self.style.SUCCESS(
                        "Organization QR configuration generated."
                    )
                )
            else:
                self.stdout.write(
                    "Organization QR configuration already exists."
                )

            # Configure initial organization location if provided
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

                self.stdout.write(
                    self.style.SUCCESS(
                        "Organization location configured successfully."
                    )
                )

        self.stdout.write(
            self.style.SUCCESS("\n===== DMS INITIAL SETUP COMPLETED =====")
        )