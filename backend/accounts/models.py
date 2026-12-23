
"""Accounts, Organizations, Device Binding, and Single-Session Models."""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone


class Organization(models.Model):
    """Represents a distributor business tenant."""

    name = models.CharField(max_length=200, unique=True)
    code = models.SlugField(max_length=80, unique=True)
    logo = models.ImageField(upload_to="org_logos/", blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class OrganizationLocation(models.Model):
    """Registered reference coordinates for 100-meter attendance verification."""

    organization = models.OneToOneField(
        Organization,
        on_delete=models.CASCADE,
        related_name="location",
    )
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    radius_meters = models.PositiveIntegerField(default=100)
    updated_by = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_org_locations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.organization.name} ({self.latitude}, {self.longitude})"


class OrganizationQR(models.Model):
    """Fixed QR code payload associated with an organization (regeneratable by Owner)."""

    organization = models.OneToOneField(
        Organization,
        on_delete=models.CASCADE,
        related_name="qr_config",
    )
    qr_token = models.CharField(max_length=128, unique=True, db_index=True)
    version = models.PositiveIntegerField(default=1)
    regenerated_by = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="regenerated_org_qrs",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def generate_token(cls, organization_id: int) -> str:
        return f"DMS-QR-{organization_id}-{secrets.token_hex(16)}"

    def regenerate(self, user=None):
        self.qr_token = self.generate_token(self.organization_id)
        self.version += 1
        self.regenerated_by = user
        self.save(update_fields=["qr_token", "version", "regenerated_by", "updated_at"])
        return self

    def __str__(self):
        return f"{self.organization.name} QR v{self.version}"


class EmployeeManager(BaseUserManager):
    """Custom manager for Employee accounts."""

    use_in_migrations = True

    def _create_user(self, username, password, **extra_fields):
        if not username:
            raise ValueError("Username must be set")
        user = self.model(username=username, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_employee(self, organization, name, mobile_number, category, password, **extra_fields):
        if not organization:
            raise ValueError("Organization is required for employee accounts")
        clean_mobile = mobile_number.strip()
        username = f"org{organization.id}_{clean_mobile}_{secrets.token_hex(4)}"
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(
            username=username,
            password=password,
            organization=organization,
            name=name.strip(),
            mobile_number=clean_mobile,
            category=category,
            **extra_fields,
        )

    def create_superuser(self, username, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("name", username)
        extra_fields.setdefault("mobile_number", "0000000000")
        extra_fields.setdefault("category", Employee.CategoryChoices.OWNER)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self._create_user(username=username, password=password, **extra_fields)


class Employee(AbstractBaseUser, PermissionsMixin):
    """User account representing Owner, Computer Operator, or Employee."""

    class CategoryChoices(models.TextChoices):
        OWNER = "OWNER", "Owner"
        COMPUTER_OPERATOR = "COMPUTER_OPERATOR", "Computer Operator"
        EMPLOYEE = "EMPLOYEE", "Employee"

    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="employees",
        null=True,
        blank=True,
    )
    username = models.CharField(max_length=150, unique=True)
    name = models.CharField(max_length=150)
    mobile_number = models.CharField(max_length=20)
    category = models.CharField(
        max_length=32,
        choices=CategoryChoices.choices,
        default=CategoryChoices.EMPLOYEE,
    )
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = EmployeeManager()

    USERNAME_FIELD = "username"
    REQUIRED_FIELDS = ["name", "mobile_number"]

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "mobile_number"],
                condition=Q(organization__isnull=False),
                name="uniq_employee_org_mobile",
            ),
            models.UniqueConstraint(
                Lower("name"),
                "organization",
                condition=Q(organization__isnull=False),
                name="uniq_employee_org_name_ci",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "category"]),
            models.Index(fields=["organization", "is_active"]),
        ]

    @property
    def is_owner(self) -> bool:
        return self.category == self.CategoryChoices.OWNER

    @property
    def is_computer_operator(self) -> bool:
        return self.category == self.CategoryChoices.COMPUTER_OPERATOR

    @property
    def is_regular_employee(self) -> bool:
        return self.category == self.CategoryChoices.EMPLOYEE

    def __str__(self):
        org_name = self.organization.name if self.organization else "System"
        return f"{self.name} ({self.get_category_display()}) - {org_name}"


class DeviceInstallation(models.Model):
    """Binds a mobile app installation UUID to one specific employee and organization."""

    installation_uuid = models.CharField(max_length=64, unique=True, db_index=True)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="device_installations",
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="device_installations",
    )
    device_name = models.CharField(max_length=150, blank=True, default="")
    bound_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["employee", "organization"]),
        ]

    def __str__(self):
        return f"{self.employee.name} @ {self.installation_uuid[:8]}"


class AuthSession(models.Model):
    """Tracks authentication sessions for an employee."""

    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="auth_sessions",
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="auth_sessions",
    )
    device_installation = models.ForeignKey(
        DeviceInstallation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sessions",
    )
    token_hash = models.CharField(max_length=64, unique=True, db_index=True)
    is_active = models.BooleanField(default=True)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    last_activity_at = models.DateTimeField(auto_now=True)
    logged_out_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["employee", "is_active"]),
            models.Index(fields=["organization", "is_active"]),
        ]

    @staticmethod
    def hash_token(raw_token: str) -> str:
        return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    @classmethod
    def create_session(cls, employee: Employee, device_installation: DeviceInstallation):
        raw_token = secrets.token_urlsafe(48)
        token_hash = cls.hash_token(raw_token)
        expires_at = timezone.now() + timedelta(days=settings.SESSION_EXPIRY_DAYS)
        session = cls.objects.create(
            employee=employee,
            organization=employee.organization,
            device_installation=device_installation,
            token_hash=token_hash,
            is_active=True,
            expires_at=expires_at,
        )
        return session, raw_token

    @property
    def is_expired(self) -> bool:
        return timezone.now() >= self.expires_at

    def deactivate(self):
        if self.is_active:
            self.is_active = False
            self.logged_out_at = timezone.now()
            self.save(update_fields=["is_active", "logged_out_at"])

    def __str__(self):
        return f"Session({self.employee.name}, active={self.is_active})"


class OrganizationEmailConfig(models.Model):
    """Organization-level verified email configuration for monthly attendance Excel archives."""

    organization = models.OneToOneField(
        Organization,
        on_delete=models.CASCADE,
        related_name="email_config",
    )
    email = models.EmailField(max_length=254, blank=True, default="")
    is_verified = models.BooleanField(default=False)
    verified_at = models.DateTimeField(null=True, blank=True)
    verification_code_hash = models.CharField(max_length=64, blank=True, default="")
    verification_expires_at = models.DateTimeField(null=True, blank=True)
    verification_attempts = models.PositiveSmallIntegerField(default=0)
    updated_by = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_email_configs",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @staticmethod
    def hash_otp(code: str) -> str:
        return hashlib.sha256(code.strip().encode("utf-8")).hexdigest()

    def __str__(self):
        status_label = "verified" if self.is_verified else "unverified"
        return f"{self.organization.name} Email({self.email or 'none'}, {status_label})"


class AppRelease(models.Model):
    """Backend-managed Android APK release metadata for optional/mandatory in-app updates."""

    version_name = models.CharField(max_length=32)
    version_code = models.PositiveIntegerField(unique=True)
    minimum_supported_version_code = models.PositiveIntegerField(default=1)
    apk_url = models.URLField(max_length=500)
    apk_sha256 = models.CharField(max_length=64, blank=True, default="")
    release_notes = models.TextField(blank=True, default="")
    is_mandatory = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, db_index=True)
    released_at = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_app_releases",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-version_code"]

    def __str__(self):
        return f"DMS v{self.version_name} ({self.version_code})"
