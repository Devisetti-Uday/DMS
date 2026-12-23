
"""Custom token & device-bound single-session authentication for DMS."""

from django.utils import timezone
from rest_framework import authentication, exceptions

from accounts.models import AuthSession


class DeviceSessionAuthentication(authentication.BaseAuthentication):
    """Authenticates Bearer tokens bound to a single active AuthSession and DeviceInstallation."""

    keyword = "Bearer"

    def authenticate(self, request):
        auth_header = authentication.get_authorization_header(request).decode("utf-8").strip()

        if not auth_header:
            return None

        parts = auth_header.split()

        if len(parts) != 2 or parts[0].lower() != self.keyword.lower():
            raise exceptions.AuthenticationFailed("Invalid authorization header format.")

        raw_token = parts[1].strip()

        if not raw_token:
            raise exceptions.AuthenticationFailed("Empty authentication token.")

        token_hash = AuthSession.hash_token(raw_token)

        try:
            session = (
                AuthSession.objects.select_related(
                    "employee",
                    "organization",
                    "device_installation",
                )
                .get(token_hash=token_hash)
            )
        except AuthSession.DoesNotExist:
            raise exceptions.AuthenticationFailed("Invalid or expired session token.")

        if not session.is_active:
            raise exceptions.AuthenticationFailed(
                "Session has been terminated. Please log in again."
            )

        if session.is_expired:
            session.deactivate()
            raise exceptions.AuthenticationFailed(
                "Session expired. Please log in again."
            )

        employee = session.employee

        if not employee.is_active or not session.organization.is_active:
            raise exceptions.AuthenticationFailed("Account or organization is inactive.")

        if employee.organization_id != session.organization_id:
            raise exceptions.AuthenticationFailed("Organization mismatch.")

        # An active session must always have a valid device binding.
        # A NULL binding means the device was released or the session is invalid.
        installation = session.device_installation

        if installation is None:
            raise exceptions.AuthenticationFailed(
                "Device installation binding is no longer valid. Please log in again."
            )

        if installation.employee_id != employee.id:
            raise exceptions.AuthenticationFailed("Device installation account mismatch.")

        if installation.organization_id != session.organization_id:
            raise exceptions.AuthenticationFailed("Device installation organization mismatch.")

        # Optional strict installation UUID header check when client sends X-Installation-UUID.
        req_install_uuid = request.headers.get("X-Installation-UUID", "").strip()

        if req_install_uuid and req_install_uuid != installation.installation_uuid:
            raise exceptions.AuthenticationFailed("Device installation mismatch.")

        # Update last activity timestamps.
        now = timezone.now()

        AuthSession.objects.filter(pk=session.pk).update(last_activity_at=now)

        installation.last_seen_at = now
        installation.save(update_fields=["last_seen_at"])

        request.auth_session = session

        return (employee, session)

    def authenticate_header(self, request):
        return self.keyword
