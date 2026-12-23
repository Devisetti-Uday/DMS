
"""Comprehensive tests for Organization, Auth, Device Binding, Single Session, Profile & Employee Management."""

import re
from datetime import timedelta

from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import (
    AppRelease,
    AuthSession,
    DeviceInstallation,
    Employee,
    Organization,
    OrganizationEmailConfig,
)


class AccountsAndSecurityTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.org_a = Organization.objects.create(name="Alpha Distributors", code="alpha")
        self.org_b = Organization.objects.create(name="Beta Distributors", code="beta")

        self.owner_a = Employee.objects.create_employee(
            organization=self.org_a,
            name="Owner A",
            mobile_number="9876543210",
            category=Employee.CategoryChoices.OWNER,
            password="Password123",
        )
        self.operator_a = Employee.objects.create_employee(
            organization=self.org_a,
            name="Operator A",
            mobile_number="9876543211",
            category=Employee.CategoryChoices.COMPUTER_OPERATOR,
            password="Password123",
        )
        self.emp_a = Employee.objects.create_employee(
            organization=self.org_a,
            name="Employee A",
            mobile_number="9876543212",
            category=Employee.CategoryChoices.EMPLOYEE,
            password="Password123",
        )
        self.owner_b = Employee.objects.create_employee(
            organization=self.org_b,
            name="Owner B",
            mobile_number="9876543299",
            category=Employee.CategoryChoices.OWNER,
            password="Password123",
        )

    def _login(self, org, emp, password, install_uuid):
        return self.client.post(
            "/api/v1/auth/login/",
            {
                "organization_id": org.id,
                "employee_id": emp.id,
                "password": password,
                "installation_uuid": install_uuid,
                "device_name": "Pixel Test",
            },
            format="json",
        )

    def test_public_org_and_employee_dropdown(self):
        res = self.client.get("/api/v1/organizations/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data["organizations"]), 2)

        res2 = self.client.get(f"/api/v1/organizations/{self.org_a.id}/employees/")
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        names = [e["name"] for e in res2.data["employees"]]
        self.assertIn("Employee A", names)
        self.assertNotIn("Owner B", names)

    def test_device_binding_and_single_active_session(self):
        # Phone A logs in as Employee A.
        r1 = self._login(
            self.org_a,
            self.emp_a,
            "Password123",
            "install-phone-a-001",
        )
        self.assertEqual(r1.status_code, status.HTTP_200_OK)
        token_a = r1.data["token"]

        # Phone B cannot log in as Employee A while Phone A is active.
        r2 = self._login(
            self.org_a,
            self.emp_a,
            "Password123",
            "install-phone-b-002",
        )
        self.assertEqual(r2.status_code, status.HTTP_409_CONFLICT)

        # Phone A cannot switch to Operator A using the same installation.
        r_switch = self._login(
            self.org_a,
            self.operator_a,
            "Password123",
            "install-phone-a-001",
        )
        self.assertEqual(r_switch.status_code, status.HTTP_403_FORBIDDEN)

        # Computer Operator also remains restricted to one active device.
        op_login_a = self._login(
            self.org_a,
            self.operator_a,
            "Password123",
            "operator-phone-a",
        )
        self.assertEqual(op_login_a.status_code, status.HTTP_200_OK)

        op_login_b = self._login(
            self.org_a,
            self.operator_a,
            "Password123",
            "operator-phone-b",
        )
        self.assertEqual(op_login_b.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(
            op_login_b.data["code"],
            "ACTIVE_SESSION_EXISTS",
        )

        # Employee A re-logs in on the same installation.
        # This should rotate the session token.
        r_relogin = self._login(
            self.org_a,
            self.emp_a,
            "Password123",
            "install-phone-a-001",
        )
        self.assertEqual(r_relogin.status_code, status.HTTP_200_OK)

        new_token_a = r_relogin.data["token"]
        self.assertNotEqual(token_a, new_token_a)

        # The previous Employee A token must now be invalid.
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token_a}")
        self.assertEqual(
            self.client.get("/api/v1/auth/session/").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        # Logging out frees Phone B to log in.
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {new_token_a}")
        self.assertEqual(
            self.client.post("/api/v1/auth/logout/").status_code,
            status.HTTP_200_OK,
        )
        self.client.credentials()

        r3 = self._login(
            self.org_a,
            self.emp_a,
            "Password123",
            "install-phone-b-002",
        )
        self.assertEqual(r3.status_code, status.HTTP_200_OK)

    def test_role_permissions_and_tenant_isolation(self):
        emp_token = self._login(
            self.org_a,
            self.emp_a,
            "Password123",
            "emp-install-1",
        ).data["token"]

        op_token = self._login(
            self.org_a,
            self.operator_a,
            "Password123",
            "op-install-1",
        ).data["token"]

        owner_a_token = self._login(
            self.org_a,
            self.owner_a,
            "Password123",
            "own-a-install-1",
        ).data["token"]

        # Employee and Computer Operator cannot access Owner-only APIs.
        for tok in (emp_token, op_token):
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tok}")

            self.assertEqual(
                self.client.get("/api/v1/employees/").status_code,
                status.HTTP_403_FORBIDDEN,
            )
            self.assertEqual(
                self.client.put(
                    "/api/v1/organizations/current/location/",
                    {"latitude": 12.9, "longitude": 77.5},
                    format="json",
                ).status_code,
                status.HTTP_403_FORBIDDEN,
            )

        # Owner A sees only employees belonging to Organization A.
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {owner_a_token}")

        res = self.client.get("/api/v1/employees/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        emp_ids = [e["id"] for e in res.data["employees"]]
        self.assertIn(self.emp_a.id, emp_ids)
        self.assertNotIn(self.owner_b.id, emp_ids)

        # Owner A cannot view or edit Owner B.
        self.assertEqual(
            self.client.get(f"/api/v1/employees/{self.owner_b.id}/").status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_employee_creation_editing_and_profile(self):
        owner_token = self._login(
            self.org_a,
            self.owner_a,
            "Password123",
            "own-a-install-2",
        ).data["token"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {owner_token}")

        # Password mismatch is rejected.
        bad = self.client.post(
            "/api/v1/employees/",
            {
                "name": "New Guy",
                "mobile_number": "9988776655",
                "category": "EMPLOYEE",
                "password": "Password123",
                "confirm_password": "DifferentPassword",
            },
            format="json",
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

        # Valid employee creation.
        good = self.client.post(
            "/api/v1/employees/",
            {
                "name": "New Guy",
                "mobile_number": "9988776655",
                "category": "EMPLOYEE",
                "password": "Password123",
                "confirm_password": "Password123",
            },
            format="json",
        )
        self.assertEqual(good.status_code, status.HTTP_201_CREATED)
        new_id = good.data["employee"]["id"]

        # Edit employee and change category.
        patch_res = self.client.patch(
            f"/api/v1/employees/{new_id}/",
            {"name": "Updated Guy", "category": "COMPUTER_OPERATOR"},
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            patch_res.data["employee"]["category"],
            "COMPUTER_OPERATOR",
        )

        # Read-only profiles across all roles.
        for role_emp, install_id, expect_summary in (
            (self.emp_a, "emp-install-2", True),
            (self.operator_a, "op-install-2", True),
            (self.owner_a, "own-a-install-2", False),
        ):
            tok = self._login(
                self.org_a,
                role_emp,
                "Password123",
                install_id,
            ).data["token"]

            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tok}")

            prof = self.client.get("/api/v1/auth/profile/")
            self.assertEqual(prof.status_code, status.HTTP_200_OK)
            self.assertNotIn("profile_picture_url", prof.data["employee"])

            if expect_summary:
                self.assertIn("monthly_attendance_summary", prof.data)
            else:
                self.assertNotIn("monthly_attendance_summary", prof.data)

            # Profile PATCH, PUT and POST must be rejected.
            deny_patch = self.client.patch(
                "/api/v1/auth/profile/",
                {"name": "Changed Name"},
                format="json",
            )
            self.assertEqual(
                deny_patch.status_code,
                status.HTTP_405_METHOD_NOT_ALLOWED,
            )

            deny_put = self.client.put(
                "/api/v1/auth/profile/",
                {"mobile_number": "9999999999"},
                format="json",
            )
            self.assertEqual(
                deny_put.status_code,
                status.HTTP_405_METHOD_NOT_ALLOWED,
            )

            # Profile picture endpoint must remain unavailable.
            pic_res = self.client.post(
                "/api/v1/auth/profile/picture/",
                {},
                format="multipart",
            )
            self.assertEqual(
                pic_res.status_code,
                status.HTTP_404_NOT_FOUND,
            )

            # Organization QR endpoint is strictly Owner-only.
            qr_res = self.client.get("/api/v1/organizations/current/qr/")

            if role_emp.is_owner:
                self.assertEqual(qr_res.status_code, status.HTTP_200_OK)
                self.assertTrue(
                    qr_res.data["qr"]["qr_token"].startswith(
                        f"DMS-QR-{self.org_a.id}-"
                    )
                )
                self.assertTrue(qr_res.data["qr_image_base64"])

                qr_res_2 = self.client.get("/api/v1/organizations/current/qr/")
                self.assertEqual(
                    qr_res_2.data["qr"]["qr_token"],
                    qr_res.data["qr"]["qr_token"],
                )
            else:
                self.assertEqual(
                    qr_res.status_code,
                    status.HTTP_403_FORBIDDEN,
                )

    def test_authorized_device_reset_and_owner_recovery(self):
        # 1. Employee logs in on the original installation.
        emp_login = self._login(
            self.org_a,
            self.emp_a,
            "Password123",
            "emp-reinstall-old",
        )
        self.assertEqual(emp_login.status_code, status.HTTP_200_OK)
        old_emp_token = emp_login.data["token"]

        # 2. Employee gets a new installation UUID.
        # The second device must remain blocked.
        blocked = self._login(
            self.org_a,
            self.emp_a,
            "Password123",
            "emp-reinstall-new",
        )
        self.assertEqual(blocked.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(blocked.data["code"], "ACTIVE_SESSION_EXISTS")

        # 3. Unauthorized device reset attempts are blocked.
        op_token = self._login(
            self.org_a,
            self.operator_a,
            "Password123",
            "op-reset-test",
        ).data["token"]

        for unauth_tok in (old_emp_token, op_token):
            self.client.credentials(
                HTTP_AUTHORIZATION=f"Bearer {unauth_tok}"
            )
            self.assertEqual(
                self.client.post(
                    f"/api/v1/employees/{self.emp_a.id}/reset-device/"
                ).status_code,
                status.HTTP_403_FORBIDDEN,
            )

        # Cross-organization Owner cannot reset Employee A's device.
        owner_b_tok = self._login(
            self.org_b,
            self.owner_b,
            "Password123",
            "own-b-reset-test",
        ).data["token"]

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {owner_b_tok}"
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/employees/{self.emp_a.id}/reset-device/"
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # 4. Owner A performs an authorized device reset for Employee A.
        owner_a_tok = self._login(
            self.org_a,
            self.owner_a,
            "Password123",
            "own-a-install-old",
        ).data["token"]

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {owner_a_tok}"
        )

        reset_res = self.client.post(
            f"/api/v1/employees/{self.emp_a.id}/reset-device/"
        )
        self.assertEqual(reset_res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            DeviceInstallation.objects.filter(employee=self.emp_a).count(),
            0,
        )

        # 5. Old Employee A token is immediately revoked.
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {old_emp_token}"
        )
        self.assertEqual(
            self.client.get("/api/v1/auth/session/").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.client.credentials()

        # 6. Employee A can now log in with the new installation UUID.
        relogin = self._login(
            self.org_a,
            self.emp_a,
            "Password123",
            "emp-reinstall-new",
        )
        self.assertEqual(relogin.status_code, status.HTTP_200_OK)

        # 7. Owner logs in on the original installation.
        owner_old_login = self._login(
            self.org_a,
            self.owner_a,
            "Password123",
            "own-a-install-old",
        )
        self.assertEqual(
            owner_old_login.status_code,
            status.HTTP_200_OK,
        )
        old_owner_token = owner_old_login.data["token"]

        # 8. Owner can log in on a new installation without administrator recovery.
        owner_new_login = self._login(
            self.org_a,
            self.owner_a,
            "Password123",
            "own-a-install-new",
        )
        self.assertEqual(
            owner_new_login.status_code,
            status.HTTP_200_OK,
        )
        new_owner_token = owner_new_login.data["token"]

        # 9. The previous Owner token must immediately stop working.
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {old_owner_token}"
        )
        self.assertEqual(
            self.client.get("/api/v1/auth/session/").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        # 10. Previous installation binding must be released.
        self.assertFalse(
            DeviceInstallation.objects.filter(
                installation_uuid="own-a-install-old",
                employee=self.owner_a,
            ).exists()
        )

        # New installation must be bound to Owner A.
        new_installation = DeviceInstallation.objects.get(
            installation_uuid="own-a-install-new",
            employee=self.owner_a,
        )
        self.assertEqual(
            new_installation.organization_id,
            self.org_a.id,
        )

        # 11. Old AuthSession history must be preserved, but inactive
        # and detached from the deleted device installation.
        old_session = AuthSession.objects.get(
            token_hash=AuthSession.hash_token(old_owner_token)
        )
        self.assertFalse(old_session.is_active)
        self.assertIsNone(old_session.device_installation)

        # 12. Administrator recovery must remain available.
        # This also verifies that recovery revokes the current Owner session.
        call_command(
            "recover_owner_device",
            org_code=self.org_a.code,
            mobile=self.owner_a.mobile_number,
        )

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {new_owner_token}"
        )
        self.assertEqual(
            self.client.get("/api/v1/auth/session/").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.client.credentials()

        # 13. Owner can log in again after administrator recovery.
        owner_recovered = self._login(
            self.org_a,
            self.owner_a,
            "Password123",
            "own-a-install-recovered",
        )
        self.assertEqual(
            owner_recovered.status_code,
            status.HTTP_200_OK,
        )


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class OrganizationEmailAndAppReleaseTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.org_a = Organization.objects.create(
            name="Alpha Distributors",
            code="alpha",
        )

        self.owner_a = Employee.objects.create_employee(
            organization=self.org_a,
            name="Owner A",
            mobile_number="9876543210",
            category=Employee.CategoryChoices.OWNER,
            password="Password123",
        )
        self.operator_a = Employee.objects.create_employee(
            organization=self.org_a,
            name="Operator A",
            mobile_number="9876543211",
            category=Employee.CategoryChoices.COMPUTER_OPERATOR,
            password="Password123",
        )
        self.emp_a = Employee.objects.create_employee(
            organization=self.org_a,
            name="Employee A",
            mobile_number="9876543212",
            category=Employee.CategoryChoices.EMPLOYEE,
            password="Password123",
        )

    def _auth(self, user, uuid):
        res = self.client.post(
            "/api/v1/auth/login/",
            {
                "organization_id": user.organization_id,
                "employee_id": user.id,
                "password": "Password123",
                "installation_uuid": uuid,
                "device_name": "Pixel 8",
            },
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {res.data['token']}"
        )

    def test_organization_email_configuration_verification_and_permissions(self):
        # Unauthorized roles cannot access or mutate email configuration.
        for user, uuid in (
            (self.emp_a, "emp-email-1"),
            (self.operator_a, "op-email-1"),
        ):
            self._auth(user, uuid)

            self.assertEqual(
                self.client.get(
                    "/api/v1/organizations/current/email/"
                ).status_code,
                status.HTTP_403_FORBIDDEN,
            )

            self.assertEqual(
                self.client.put(
                    "/api/v1/organizations/current/email/",
                    {"email": "reports@alpha.example"},
                    format="json",
                ).status_code,
                status.HTTP_403_FORBIDDEN,
            )

        self._auth(self.owner_a, "owner-email-1")

        # Invalid email is rejected.
        invalid_res = self.client.put(
            "/api/v1/organizations/current/email/",
            {"email": "not-an-email"},
            format="json",
        )
        self.assertEqual(
            invalid_res.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Add email address; verification is initially false.
        add_res = self.client.put(
            "/api/v1/organizations/current/email/",
            {"email": "Owner.Reports@Alpha.example"},
            format="json",
        )
        self.assertEqual(add_res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            add_res.data["email_config"]["email"],
            "owner.reports@alpha.example",
        )
        self.assertFalse(
            add_res.data["email_config"]["is_verified"]
        )

        # Cannot send test email before verification.
        unverified_test = self.client.post(
            "/api/v1/organizations/current/email/test/"
        )
        self.assertEqual(
            unverified_test.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Request verification sends OTP email.
        mail.outbox.clear()

        req_otp = self.client.post(
            "/api/v1/organizations/current/email/request-verification/"
        )
        self.assertEqual(req_otp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)

        match = re.search(r"\b(\d{6})\b", mail.outbox[0].body)
        self.assertIsNotNone(match)
        otp_code = match.group(1)

        # Wrong OTP fails.
        bad_verify = self.client.post(
            "/api/v1/organizations/current/email/verify/",
            {
                "otp": (
                    "000000"
                    if otp_code != "000000"
                    else "111111"
                )
            },
            format="json",
        )
        self.assertEqual(
            bad_verify.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Correct OTP verifies the email address.
        ok_verify = self.client.post(
            "/api/v1/organizations/current/email/verify/",
            {"otp": otp_code},
            format="json",
        )
        self.assertEqual(ok_verify.status_code, status.HTTP_200_OK)
        self.assertTrue(
            ok_verify.data["email_config"]["is_verified"]
        )

        # Test email succeeds once verified.
        mail.outbox.clear()

        test_res = self.client.post(
            "/api/v1/organizations/current/email/test/"
        )
        self.assertEqual(test_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            ["owner.reports@alpha.example"],
        )

        # Updating email resets verification status.
        update_res = self.client.put(
            "/api/v1/organizations/current/email/",
            {"email": "new@alpha.example"},
            format="json",
        )
        self.assertEqual(update_res.status_code, status.HTTP_200_OK)
        self.assertFalse(
            update_res.data["email_config"]["is_verified"]
        )

        # Expired OTP is rejected.
        self.client.post(
            "/api/v1/organizations/current/email/request-verification/"
        )

        cfg = OrganizationEmailConfig.objects.get(
            organization=self.org_a
        )
        cfg.verification_expires_at = (
            timezone.now() - timedelta(minutes=1)
        )
        cfg.save(update_fields=["verification_expires_at"])

        expired_verify = self.client.post(
            "/api/v1/organizations/current/email/verify/",
            {"otp": "123456"},
            format="json",
        )
        self.assertEqual(
            expired_verify.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_app_release_version_check_and_permissions(self):
        # Staff cannot create releases.
        self._auth(self.emp_a, "emp-app-1")

        deny_create = self.client.post(
            "/api/v1/app/releases/",
            {
                "version_name": "1.1.0",
                "version_code": 2,
                "minimum_supported_version_code": 1,
                "apk_url": (
                    "https://github.com/Devisetti-Uday/DMS/releases/"
                    "download/v1.1.0/app.apk"
                ),
            },
            format="json",
        )
        self.assertEqual(
            deny_create.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Owner publishes optional release v2.
        self._auth(self.owner_a, "owner-app-1")

        create_res = self.client.post(
            "/api/v1/app/releases/",
            {
                "version_name": "1.1.0",
                "version_code": 2,
                "minimum_supported_version_code": 1,
                "apk_url": (
                    "https://github.com/Devisetti-Uday/DMS/releases/"
                    "download/v1.1.0/app.apk"
                ),
                "release_notes": "Bug fixes",
                "is_mandatory": False,
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(
            create_res.status_code,
            status.HTTP_201_CREATED,
        )
        rel_id = create_res.data["release"]["id"]

        # Employee on versionCode 1 gets optional update.
        self._auth(self.emp_a, "emp-app-1")

        opt_check = self.client.get(
            "/api/v1/app/version/?current_version_code=1"
        )
        self.assertEqual(opt_check.status_code, status.HTTP_200_OK)
        self.assertTrue(opt_check.data["update_available"])
        self.assertFalse(opt_check.data["is_mandatory"])

        # Employee on versionCode 2 does not need an update.
        up_to_date = self.client.get(
            "/api/v1/app/version/?current_version_code=2"
        )
        self.assertFalse(up_to_date.data["update_available"])
        self.assertFalse(up_to_date.data["is_mandatory"])

        # Raising minimum_supported_version_code forces mandatory update.
        self._auth(self.owner_a, "owner-app-1")

        patch_res = self.client.patch(
            f"/api/v1/app/releases/{rel_id}/",
            {"minimum_supported_version_code": 2},
            format="json",
        )
        self.assertEqual(
            patch_res.status_code,
            status.HTTP_200_OK,
        )

        forced_check = self.client.get(
            "/api/v1/app/version/?current_version_code=1"
        )
        self.assertTrue(forced_check.data["update_available"])
        self.assertTrue(forced_check.data["is_mandatory"])

        # Deactivating release hides it from version checks.
        self.client.patch(
            f"/api/v1/app/releases/{rel_id}/",
            {"is_active": False},
            format="json",
        )

        self.assertFalse(
            AppRelease.objects.get(pk=rel_id).is_active
        )

        after_deactivate = self.client.get(
            "/api/v1/app/version/?current_version_code=1"
        )
        self.assertFalse(after_deactivate.data["update_available"])
        self.assertIsNone(after_deactivate.data["latest_release"])
