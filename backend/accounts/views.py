
"""Views for Authentication, Device Binding, Organizations, Profile, and Employee Management."""

import base64
import hmac
import io
import secrets
from datetime import timedelta

import qrcode
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import (
    AppRelease,
    AuthSession,
    DeviceInstallation,
    Employee,
    Organization,
    OrganizationEmailConfig,
    OrganizationLocation,
    OrganizationQR,
)
from accounts.permissions import IsOrganizationMember, IsOwner
from accounts.serializers import (
    AppReleaseCreateSerializer,
    AppReleaseSerializer,
    EmployeeCreateSerializer,
    EmployeePasswordResetSerializer,
    EmployeeSerializer,
    EmployeeUpdateSerializer,
    LoginSerializer,
    OrganizationEmailConfigSerializer,
    OrganizationEmailUpdateSerializer,
    OrganizationEmailVerifySerializer,
    OrganizationLocationSerializer,
    OrganizationLoginEmployeeSerializer,
    OrganizationQRSerializer,
    OrganizationSerializer,
)


class OrganizationListView(APIView):
    """Public list of active organizations for initial app setup."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        orgs = Organization.objects.filter(is_active=True).order_by("name")
        serializer = OrganizationSerializer(
            orgs,
            many=True,
            context={"request": request},
        )
        return Response({"organizations": serializer.data})


class OrganizationEmployeesForLoginView(APIView):
    """Public list of active employees under a selected organization for the login dropdown."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request, org_id):
        org = get_object_or_404(
            Organization,
            pk=org_id,
            is_active=True,
        )
        employees = Employee.objects.filter(
            organization=org,
            is_active=True,
        ).order_by("name")

        serializer = OrganizationLoginEmployeeSerializer(
            employees,
            many=True,
        )

        return Response(
            {
                "organization": OrganizationSerializer(
                    org,
                    context={"request": request},
                ).data,
                "employees": serializer.data,
            }
        )


class LoginView(APIView):
    """Authenticates employees and applies role-specific device session policies."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        org = get_object_or_404(
            Organization,
            pk=data["organization_id"],
            is_active=True,
        )

        employee = get_object_or_404(
            Employee,
            pk=data["employee_id"],
            organization=org,
            is_active=True,
        )

        installation_uuid = data["installation_uuid"]

        # Prevent one installation from being used to switch between accounts.
        existing_binding = DeviceInstallation.objects.filter(
            installation_uuid=installation_uuid,
        ).first()

        if existing_binding and existing_binding.employee_id != employee.id:
            return Response(
                {
                    "detail": (
                        "This device installation is already bound to another employee account. "
                        "Account switching is not allowed on the same installation."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        if not employee.check_password(data["password"]):
            return Response(
                {"detail": "Invalid password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        with transaction.atomic():
            # Serialize login attempts for this employee.
            locked_employee = Employee.objects.select_for_update().get(
                pk=employee.pk,
            )

            now = timezone.now()

            # Recheck the installation binding inside the transaction.
            existing_binding = DeviceInstallation.objects.filter(
                installation_uuid=installation_uuid,
            ).first()

            if (
                existing_binding
                and existing_binding.employee_id != locked_employee.id
            ):
                return Response(
                    {
                        "detail": (
                            "This device installation is already bound to another employee account. "
                            "Account switching is not allowed on the same installation."
                        )
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )

            # Deactivate naturally expired sessions first.
            AuthSession.objects.filter(
                employee=locked_employee,
                is_active=True,
                expires_at__lte=now,
            ).update(
                is_active=False,
                logged_out_at=now,
            )

            if locked_employee.is_owner:
                # OWNER POLICY:
                # A successful login replaces every previous active Owner session.
                AuthSession.objects.filter(
                    employee=locked_employee,
                    is_active=True,
                ).update(
                    is_active=False,
                    logged_out_at=now,
                )

                # Release previous device installations, retaining the
                # installation currently being used for this login.
                # SET_NULL preserves the historical AuthSession records.
                DeviceInstallation.objects.filter(
                    employee=locked_employee,
                ).exclude(
                    installation_uuid=installation_uuid,
                ).delete()

            else:
                # EMPLOYEE / COMPUTER_OPERATOR POLICY:
                # Continue allowing only one active device installation.
                other_active = (
                    AuthSession.objects.select_related("device_installation")
                    .filter(
                        employee=locked_employee,
                        is_active=True,
                    )
                    .exclude(
                        device_installation__installation_uuid=installation_uuid,
                    )
                    .first()
                )

                # An active session without a device binding is also treated
                # as a conflicting session.
                if other_active is None:
                    other_active = AuthSession.objects.filter(
                        employee=locked_employee,
                        is_active=True,
                        device_installation__isnull=True,
                    ).first()

                if other_active is not None:
                    return Response(
                        {
                            "detail": (
                                "This account already has an active session on another "
                                "device or previous app installation. "
                                "Only one active session per account is permitted. "
                                "Ask your Organization Owner to reset your device "
                                "binding in Employee Management."
                            ),
                            "code": "ACTIVE_SESSION_EXISTS",
                        },
                        status=status.HTTP_409_CONFLICT,
                    )

            # Bind or refresh the installation used for this login.
            installation, _ = DeviceInstallation.objects.update_or_create(
                installation_uuid=installation_uuid,
                defaults={
                    "organization": org,
                    "employee": locked_employee,
                    "device_name": data.get("device_name", ""),
                },
            )

            # Rotate any previous session belonging to this same installation.
            AuthSession.objects.filter(
                employee=locked_employee,
                device_installation=installation,
                is_active=True,
            ).update(
                is_active=False,
                logged_out_at=now,
            )

            session, raw_token = AuthSession.create_session(
                locked_employee,
                installation,
            )

        return Response(
            {
                "token": raw_token,
                "expires_at": session.expires_at,
                "employee": EmployeeSerializer(
                    locked_employee,
                    context={"request": request},
                ).data,
                "organization": OrganizationSerializer(
                    org,
                    context={"request": request},
                ).data,
            },
            status=status.HTTP_200_OK,
        )


class SessionValidateView(APIView):
    """Validates active session token and returns current user/organization state."""

    permission_classes = [IsOrganizationMember]

    def get(self, request):
        return Response(
            {
                "valid": True,
                "expires_at": request.auth_session.expires_at,
                "employee": EmployeeSerializer(
                    request.user,
                    context={"request": request},
                ).data,
                "organization": OrganizationSerializer(
                    request.user.organization,
                    context={"request": request},
                ).data,
            }
        )


class LogoutView(APIView):
    """Deactivates current session while keeping device installation record intact."""

    permission_classes = [IsOrganizationMember]

    def post(self, request):
        request.auth_session.deactivate()
        return Response({"detail": "Logged out successfully."})


class ProfileView(APIView):
    """Read-only profile endpoint for all roles (+ monthly attendance summary for staff)."""

    permission_classes = [IsOrganizationMember]

    def get(self, request):
        from attendance.services import get_monthly_attendance_summary

        user = request.user
        data = {
            "employee": EmployeeSerializer(user).data,
            "organization": OrganizationSerializer(user.organization).data,
        }

        # Include monthly summary in Profile for Employee & Computer Operator.
        if not user.is_owner:
            now_ist = timezone.localtime(timezone.now())
            data["monthly_attendance_summary"] = get_monthly_attendance_summary(
                employee=user,
                year=now_ist.year,
                month=now_ist.month,
            )

        return Response(data)


class EmployeeListCreateView(APIView):
    """Owner-only list and creation of employees within their organization."""

    permission_classes = [IsOwner]

    def get(self, request):
        employees = Employee.objects.filter(
            organization=request.user.organization,
        ).order_by("name")

        serializer = EmployeeSerializer(
            employees,
            many=True,
            context={"request": request},
        )

        return Response({"employees": serializer.data})

    def post(self, request):
        serializer = EmployeeCreateSerializer(
            data=request.data,
            context={"organization": request.user.organization},
        )
        serializer.is_valid(raise_exception=True)
        employee = serializer.save()

        return Response(
            {
                "employee": EmployeeSerializer(
                    employee,
                    context={"request": request},
                ).data
            },
            status=status.HTTP_201_CREATED,
        )


class EmployeeDetailUpdateView(APIView):
    """Owner-only view & edit of an employee in their organization."""

    permission_classes = [IsOwner]

    def get(self, request, employee_id):
        employee = get_object_or_404(
            Employee,
            pk=employee_id,
            organization=request.user.organization,
        )

        return Response(
            {
                "employee": EmployeeSerializer(
                    employee,
                    context={"request": request},
                ).data
            }
        )

    def patch(self, request, employee_id):
        employee = get_object_or_404(
            Employee,
            pk=employee_id,
            organization=request.user.organization,
        )

        serializer = EmployeeUpdateSerializer(
            data=request.data,
            context={"employee": employee},
        )
        serializer.is_valid(raise_exception=True)
        serializer.update(employee, serializer.validated_data)

        # If employee deactivated, revoke active sessions immediately.
        if not employee.is_active:
            AuthSession.objects.filter(
                employee=employee,
                is_active=True,
            ).update(
                is_active=False,
                logged_out_at=timezone.now(),
            )

        return Response(
            {
                "employee": EmployeeSerializer(
                    employee,
                    context={"request": request},
                ).data
            }
        )


class EmployeePasswordResetView(APIView):
    """Owner-only password reset for an employee in their organization."""

    permission_classes = [IsOwner]

    def post(self, request, employee_id):
        employee = get_object_or_404(
            Employee,
            pk=employee_id,
            organization=request.user.organization,
        )

        serializer = EmployeePasswordResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        employee.set_password(serializer.validated_data["password"])
        employee.save(update_fields=["password", "updated_at"])

        # Force re-login on password change if not resetting own current session.
        if employee.pk != request.user.pk:
            AuthSession.objects.filter(
                employee=employee,
                is_active=True,
            ).update(
                is_active=False,
                logged_out_at=timezone.now(),
            )

        return Response({"detail": "Password reset successfully."})


class EmployeeDeviceResetView(APIView):
    """Owner-only reset of an employee's device binding & active session after app reinstall/data clear."""

    permission_classes = [IsOwner]

    def post(self, request, employee_id):
        employee = get_object_or_404(
            Employee,
            pk=employee_id,
            organization=request.user.organization,
        )

        if employee.pk == request.user.pk:
            return Response(
                {
                    "detail": (
                        "You cannot reset your own active device binding from here. "
                        "Use Logout to sign out normally, or administrator recovery if locked out."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            locked = Employee.objects.select_for_update().get(pk=employee.pk)
            now = timezone.now()

            sessions_revoked = AuthSession.objects.filter(
                employee=locked,
                is_active=True,
            ).update(
                is_active=False,
                logged_out_at=now,
            )

            devices_released, _ = DeviceInstallation.objects.filter(
                employee=locked,
            ).delete()

        return Response(
            {
                "detail": (
                    f"Device binding reset for {locked.name}. "
                    "Previous sessions have been revoked and they may now log in on a fresh installation."
                ),
                "sessions_revoked": sessions_revoked,
                "devices_released": devices_released,
            }
        )


class OrganizationLocationView(APIView):
    """Owner-only view and update of organization reference location (100m attendance radius)."""

    permission_classes = [IsOwner]

    def get(self, request):
        location = OrganizationLocation.objects.filter(
            organization=request.user.organization,
        ).first()

        if not location:
            return Response({"location": None})

        return Response(
            {"location": OrganizationLocationSerializer(location).data}
        )

    def put(self, request):
        existing = OrganizationLocation.objects.filter(
            organization=request.user.organization,
        ).first()

        serializer = OrganizationLocationSerializer(
            instance=existing,
            data=request.data,
        )
        serializer.is_valid(raise_exception=True)

        location, _ = OrganizationLocation.objects.update_or_create(
            organization=request.user.organization,
            defaults={
                "latitude": serializer.validated_data["latitude"],
                "longitude": serializer.validated_data["longitude"],
                "radius_meters": 100,
                "updated_by": request.user,
            },
        )

        return Response(
            {
                "detail": "Organization location updated successfully.",
                "location": OrganizationLocationSerializer(location).data,
            }
        )


def _render_qr_base64(token: str) -> str:
    qr = qrcode.QRCode(version=1, box_size=8, border=2)
    qr.add_data(token)
    qr.make(fit=True)

    img = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")

    return base64.b64encode(buffer.getvalue()).decode("ascii")


class OrganizationQRView(APIView):
    """Owner-only view of the organization's fixed QR code."""

    permission_classes = [IsOwner]

    def get(self, request):
        qr_obj, created = OrganizationQR.objects.get_or_create(
            organization=request.user.organization,
            defaults={
                "qr_token": OrganizationQR.generate_token(
                    request.user.organization_id
                ),
                "regenerated_by": request.user,
            },
        )

        return Response(
            {
                "qr": OrganizationQRSerializer(qr_obj).data,
                "qr_image_base64": _render_qr_base64(qr_obj.qr_token),
            }
        )


class OrganizationQRRegenerateView(APIView):
    """Owner-only regeneration of the organization's QR code."""

    permission_classes = [IsOwner]

    def post(self, request):
        qr_obj, created = OrganizationQR.objects.get_or_create(
            organization=request.user.organization,
            defaults={
                "qr_token": OrganizationQR.generate_token(
                    request.user.organization_id
                ),
                "regenerated_by": request.user,
            },
        )

        if not created:
            qr_obj.regenerate(user=request.user)

        return Response(
            {
                "detail": "Organization QR code regenerated.",
                "qr": OrganizationQRSerializer(qr_obj).data,
                "qr_image_base64": _render_qr_base64(qr_obj.qr_token),
            }
        )


class OrganizationEmailView(APIView):
    """Owner-only retrieval and configuration of the organization's Attendance Report Email."""

    permission_classes = [IsOwner]

    def get(self, request):
        cfg, _ = OrganizationEmailConfig.objects.get_or_create(
            organization=request.user.organization,
        )

        return Response(
            {"email_config": OrganizationEmailConfigSerializer(cfg).data}
        )

    def put(self, request):
        serializer = OrganizationEmailUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_email = serializer.validated_data["email"]

        cfg, _ = OrganizationEmailConfig.objects.get_or_create(
            organization=request.user.organization,
        )

        if cfg.email != new_email:
            cfg.email = new_email
            cfg.is_verified = False
            cfg.verified_at = None
            cfg.verification_code_hash = ""
            cfg.verification_expires_at = None
            cfg.verification_attempts = 0

        cfg.updated_by = request.user
        cfg.save()

        return Response(
            {
                "detail": (
                    "Email saved. Verification pending — request a verification code to verify this address."
                    if not cfg.is_verified
                    else "Email configuration unchanged and verified."
                ),
                "email_config": OrganizationEmailConfigSerializer(cfg).data,
            }
        )


class OrganizationEmailRequestVerificationView(APIView):
    """Owner-only endpoint that sends a 6-digit OTP to verify the organization email."""

    permission_classes = [IsOwner]

    def post(self, request):
        cfg = OrganizationEmailConfig.objects.filter(
            organization=request.user.organization,
        ).first()

        if not cfg or not cfg.email:
            return Response(
                {
                    "detail": (
                        "Please configure an email address before requesting verification."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        otp = f"{secrets.randbelow(1_000_000):06d}"
        cfg.verification_code_hash = OrganizationEmailConfig.hash_otp(otp)
        cfg.verification_expires_at = timezone.now() + timedelta(minutes=15)
        cfg.verification_attempts = 0
        cfg.is_verified = False
        cfg.verified_at = None

        cfg.save(
            update_fields=[
                "verification_code_hash",
                "verification_expires_at",
                "verification_attempts",
                "is_verified",
                "verified_at",
                "updated_at",
            ]
        )

        try:
            send_mail(
                subject=f"DMS Email Verification Code ({request.user.organization.name})",
                message=(
                    f"Hello {request.user.name},\n\n"
                    f"Your DMS Attendance Report Email verification code is: {otp}\n\n"
                    "This code expires in 15 minutes. If you did not request this, ignore this email."
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[cfg.email],
                fail_silently=False,
            )
        except Exception:
            return Response(
                {
                    "detail": (
                        "Failed to send verification email. "
                        "Check SMTP configuration and try again."
                    )
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response(
            {
                "detail": f"Verification code sent to {cfg.email}.",
                "email_config": OrganizationEmailConfigSerializer(cfg).data,
            }
        )


class OrganizationEmailVerifyView(APIView):
    """Owner-only OTP verification for the organization's Attendance Report Email."""

    permission_classes = [IsOwner]

    def post(self, request):
        serializer = OrganizationEmailVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        otp = serializer.validated_data["otp"]

        cfg = OrganizationEmailConfig.objects.filter(
            organization=request.user.organization,
        ).first()

        if not cfg or not cfg.email or not cfg.verification_code_hash:
            return Response(
                {
                    "detail": (
                        "No pending email verification request found. "
                        "Request a new verification code."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if cfg.verification_attempts >= 5:
            return Response(
                {
                    "detail": (
                        "Too many failed verification attempts. "
                        "Please request a new code."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if (
            not cfg.verification_expires_at
            or timezone.now() > cfg.verification_expires_at
        ):
            return Response(
                {
                    "detail": (
                        "Verification code has expired. "
                        "Please request a new code."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        expected_hash = cfg.verification_code_hash
        provided_hash = OrganizationEmailConfig.hash_otp(otp)

        if not hmac.compare_digest(expected_hash, provided_hash):
            cfg.verification_attempts += 1
            cfg.save(
                update_fields=["verification_attempts", "updated_at"]
            )

            return Response(
                {"detail": "Invalid verification code."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        cfg.is_verified = True
        cfg.verified_at = timezone.now()
        cfg.verification_code_hash = ""
        cfg.verification_expires_at = None
        cfg.verification_attempts = 0
        cfg.updated_by = request.user
        cfg.save()

        return Response(
            {
                "detail": "Email verified successfully.",
                "email_config": OrganizationEmailConfigSerializer(cfg).data,
            }
        )


class OrganizationEmailTestView(APIView):
    """Owner-only test email sender for verified organization email addresses."""

    permission_classes = [IsOwner]

    def post(self, request):
        cfg = OrganizationEmailConfig.objects.filter(
            organization=request.user.organization,
        ).first()

        if not cfg or not cfg.email:
            return Response(
                {"detail": "No Attendance Report Email is configured."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not cfg.is_verified:
            return Response(
                {
                    "detail": (
                        "Please verify the email address before sending a test email."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            send_mail(
                subject=f"DMS Test Email ({request.user.organization.name})",
                message=(
                    f"This is a test message confirming that {cfg.email} is verified and ready "
                    f"to receive monthly attendance Excel archives for {request.user.organization.name}."
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[cfg.email],
                fail_silently=False,
            )
        except Exception:
            return Response(
                {"detail": "Failed to send test email. Check SMTP settings."},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response(
            {"detail": f"Test email sent successfully to {cfg.email}."}
        )


class AppVersionCheckView(APIView):
    """Authenticated app update check comparing installed versionCode against latest active AppRelease."""

    permission_classes = [IsOrganizationMember]

    def get(self, request):
        raw_code = request.query_params.get(
            "current_version_code",
            "0",
        ).strip()

        current_code = int(raw_code) if raw_code.isdigit() else 0

        latest = AppRelease.objects.filter(
            is_active=True,
        ).order_by("-version_code").first()

        if not latest:
            return Response(
                {
                    "current_version_code": current_code,
                    "update_available": False,
                    "is_mandatory": False,
                    "latest_release": None,
                }
            )

        update_available = latest.version_code > current_code
        is_mandatory = update_available and (
            latest.is_mandatory
            or current_code < latest.minimum_supported_version_code
        )

        return Response(
            {
                "current_version_code": current_code,
                "update_available": update_available,
                "is_mandatory": is_mandatory,
                "latest_release": AppReleaseSerializer(latest).data,
            }
        )


class AppReleaseListCreateView(APIView):
    """Owner-only management of published Android APK releases."""

    permission_classes = [IsOwner]

    def get(self, request):
        releases = AppRelease.objects.all().order_by("-version_code")[:20]

        return Response(
            {"releases": AppReleaseSerializer(releases, many=True).data}
        )

    def post(self, request):
        serializer = AppReleaseCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data

        release = AppRelease.objects.create(
            version_name=d["version_name"].strip(),
            version_code=d["version_code"],
            minimum_supported_version_code=d["minimum_supported_version_code"],
            apk_url=d["apk_url"].strip(),
            apk_sha256=d["apk_sha256"],
            release_notes=d["release_notes"].strip(),
            is_mandatory=d["is_mandatory"],
            is_active=d["is_active"],
            created_by=request.user,
        )

        return Response(
            {"release": AppReleaseSerializer(release).data},
            status=status.HTTP_201_CREATED,
        )


class AppReleaseDetailUpdateView(APIView):
    """Owner-only toggle/update of an existing APK release."""

    permission_classes = [IsOwner]

    def patch(self, request, release_id):
        release = get_object_or_404(AppRelease, pk=release_id)

        for field in (
            "is_active",
            "is_mandatory",
            "release_notes",
            "minimum_supported_version_code",
            "apk_url",
        ):
            if field in request.data:
                setattr(release, field, request.data[field])

        if (
            release.minimum_supported_version_code
            > release.version_code
        ):
            return Response(
                {
                    "detail": (
                        "minimum_supported_version_code cannot exceed version_code."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        release.save()

        return Response(
            {"release": AppReleaseSerializer(release).data}
        )
