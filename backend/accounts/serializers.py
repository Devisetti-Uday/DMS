"""Serializers for Organizations, Auth, Device Binding, Profile, and Employee Management."""

from django.contrib.auth.password_validation import validate_password
from django.db import IntegrityError
from rest_framework import serializers

from accounts.models import (
    AppRelease,
    Employee,
    Organization,
    OrganizationEmailConfig,
    OrganizationLocation,
    OrganizationQR,
)
from accounts.validators import validate_mobile_number


class OrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = ["id", "name", "code"]


class OrganizationLoginEmployeeSerializer(serializers.ModelSerializer):
    """Minimal employee representation for the pre-login dropdown."""

    category_display = serializers.CharField(source="get_category_display", read_only=True)

    class Meta:
        model = Employee
        fields = ["id", "name", "category", "category_display"]


class EmployeeSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source="get_category_display", read_only=True)

    class Meta:
        model = Employee
        fields = [
            "id",
            "organization_id",
            "name",
            "mobile_number",
            "category",
            "category_display",
            "is_active",
            "created_at",
            "updated_at",
        ]


class LoginSerializer(serializers.Serializer):
    organization_id = serializers.IntegerField()
    employee_id = serializers.IntegerField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    installation_uuid = serializers.CharField(max_length=64)
    device_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")

    def validate_installation_uuid(self, value):
        cleaned = value.strip()
        if len(cleaned) < 8:
            raise serializers.ValidationError("Invalid installation UUID.")
        return cleaned


class EmployeeCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    mobile_number = serializers.CharField(max_length=20)
    category = serializers.ChoiceField(choices=Employee.CategoryChoices.choices)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    confirm_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_name(self, value):
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise serializers.ValidationError("Name must be at least 2 characters.")
        return cleaned

    def validate_mobile_number(self, value):
        return validate_mobile_number(value)

    def validate(self, attrs):
        if attrs["password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        validate_password(attrs["password"])

        organization = self.context["organization"]
        if Employee.objects.filter(organization=organization, name__iexact=attrs["name"]).exists():
            raise serializers.ValidationError(
                {"name": "An employee with this name already exists in your organization."}
            )
        if Employee.objects.filter(organization=organization, mobile_number=attrs["mobile_number"]).exists():
            raise serializers.ValidationError(
                {"mobile_number": "An employee with this mobile number already exists in your organization."}
            )
        return attrs

    def create(self, validated_data):
        organization = self.context["organization"]
        try:
            return Employee.objects.create_employee(
                organization=organization,
                name=validated_data["name"],
                mobile_number=validated_data["mobile_number"],
                category=validated_data["category"],
                password=validated_data["password"],
            )
        except IntegrityError:
            raise serializers.ValidationError("Duplicate employee name or mobile number in organization.")


class EmployeeUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150, required=False)
    mobile_number = serializers.CharField(max_length=20, required=False)
    category = serializers.ChoiceField(choices=Employee.CategoryChoices.choices, required=False)
    is_active = serializers.BooleanField(required=False)

    def validate_name(self, value):
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise serializers.ValidationError("Name must be at least 2 characters.")
        return cleaned

    def validate_mobile_number(self, value):
        return validate_mobile_number(value)

    def validate(self, attrs):
        employee = self.context["employee"]
        org = employee.organization

        if "name" in attrs:
            if (
                Employee.objects.filter(organization=org, name__iexact=attrs["name"])
                .exclude(pk=employee.pk)
                .exists()
            ):
                raise serializers.ValidationError(
                    {"name": "Another employee with this name already exists in your organization."}
                )

        if "mobile_number" in attrs:
            if (
                Employee.objects.filter(organization=org, mobile_number=attrs["mobile_number"])
                .exclude(pk=employee.pk)
                .exists()
            ):
                raise serializers.ValidationError(
                    {"mobile_number": "Another employee with this mobile number already exists."}
                )

        # Safety guard: do not allow demoting or deactivating the last active Owner
        new_category = attrs.get("category", employee.category)
        new_active = attrs.get("is_active", employee.is_active)
        if employee.is_owner and (new_category != Employee.CategoryChoices.OWNER or not new_active):
            other_owners = (
                Employee.objects.filter(
                    organization=org,
                    category=Employee.CategoryChoices.OWNER,
                    is_active=True,
                )
                .exclude(pk=employee.pk)
                .exists()
            )
            if not other_owners:
                raise serializers.ValidationError(
                    "Cannot demote or deactivate the only active Owner of the organization."
                )

        return attrs

    def update(self, instance, validated_data):
        for field in ("name", "mobile_number", "category", "is_active"):
            if field in validated_data:
                setattr(instance, field, validated_data[field])
        instance.save()
        return instance


class EmployeePasswordResetSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    confirm_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        if attrs["password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        validate_password(attrs["password"])
        return attrs


class OrganizationLocationSerializer(serializers.ModelSerializer):
    updated_by_name = serializers.CharField(source="updated_by.name", read_only=True, default=None)

    class Meta:
        model = OrganizationLocation
        fields = ["latitude", "longitude", "radius_meters", "updated_by_name", "updated_at"]
        read_only_fields = ["radius_meters", "updated_by_name", "updated_at"]

    def validate_latitude(self, value):
        if value < -90 or value > 90:
            raise serializers.ValidationError("Latitude must be between -90 and 90.")
        return value

    def validate_longitude(self, value):
        if value < -180 or value > 180:
            raise serializers.ValidationError("Longitude must be between -180 and 180.")
        return value


class OrganizationQRSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrganizationQR
        fields = ["qr_token", "version", "updated_at"]


class OrganizationEmailConfigSerializer(serializers.ModelSerializer):
    updated_by_name = serializers.CharField(source="updated_by.name", read_only=True, default=None)
    has_pending_verification = serializers.SerializerMethodField()

    class Meta:
        model = OrganizationEmailConfig
        fields = [
            "email",
            "is_verified",
            "verified_at",
            "has_pending_verification",
            "updated_by_name",
            "updated_at",
        ]

    def get_has_pending_verification(self, obj):
        return bool(obj.email and not obj.is_verified)


class OrganizationEmailUpdateSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)

    def validate_email(self, value):
        return value.strip().lower()


class OrganizationEmailVerifySerializer(serializers.Serializer):
    otp = serializers.CharField(min_length=6, max_length=6)

    def validate_otp(self, value):
        cleaned = value.strip()
        if not cleaned.isdigit() or len(cleaned) != 6:
            raise serializers.ValidationError("Enter the 6-digit verification code.")
        return cleaned


class AppReleaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = AppRelease
        fields = [
            "id",
            "version_name",
            "version_code",
            "minimum_supported_version_code",
            "apk_url",
            "apk_sha256",
            "release_notes",
            "is_mandatory",
            "is_active",
            "released_at",
        ]


class AppReleaseCreateSerializer(serializers.Serializer):
    version_name = serializers.CharField(max_length=32)
    version_code = serializers.IntegerField(min_value=1)
    minimum_supported_version_code = serializers.IntegerField(min_value=1, required=False, default=1)
    apk_url = serializers.URLField(max_length=500)
    apk_sha256 = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")
    release_notes = serializers.CharField(required=False, allow_blank=True, default="")
    is_mandatory = serializers.BooleanField(required=False, default=False)
    is_active = serializers.BooleanField(required=False, default=True)

    def validate_apk_sha256(self, value):
        cleaned = (value or "").strip().lower()
        if cleaned and (len(cleaned) != 64 or any(c not in "0123456789abcdef" for c in cleaned)):
            raise serializers.ValidationError("apk_sha256 must be a valid 64-character SHA-256 hex digest.")
        return cleaned

    def validate_apk_url(self, value):
        cleaned = value.strip()
        if not cleaned.startswith("https://") and not cleaned.startswith("http://"):
            raise serializers.ValidationError("APK download URL must use HTTP or HTTPS.")
        return cleaned

    def validate(self, attrs):
        if attrs["minimum_supported_version_code"] > attrs["version_code"]:
            raise serializers.ValidationError(
                {"minimum_supported_version_code": "Minimum supported version cannot exceed version_code."}
            )
        if AppRelease.objects.filter(version_code=attrs["version_code"]).exists():
            raise serializers.ValidationError({"version_code": "A release with this version_code already exists."})
        return attrs
