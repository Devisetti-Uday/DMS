   # DMS – Testing Documentation

   ## 1. Automated Backend Verification (Executed)

   Executed from `backend/`:
   ```powershell
   $env:USE_SQLITE="1"
   .\.venv\Scripts\python.exe manage.py check
   .\.venv\Scripts\python.exe manage.py test --verbosity=2
   ```

   ### Verified Test Cases (12/12 Passed)

   1. **`accounts.tests.AccountsAndSecurityTests`**
      - `test_public_org_and_employee_dropdown`: Verifies organization list & org-scoped employee login dropdown.
      - `test_device_binding_and_single_active_session`: Verifies Phone B is blocked (`409 Conflict`) while Phone A is active, device installation cannot switch employees (`403 Forbidden`), same-installation re-login rotates tokens, and explicit logout frees Phone B.
      - `test_authorized_device_reset_and_owner_recovery`: Verifies Owner-only device reset (`POST /api/v1/employees/<id>/reset-device/`), immediate revocation of prior tokens (`401`), unauthorized reset prevention (`403`/`404`), re-login with new installation UUID, and `recover_owner_device` Owner recovery.
      - `test_role_permissions_and_tenant_isolation`: Verifies Employee & Computer Operator receive `403` on Owner-only endpoints and Org A Owner cannot view Org B records.
      - `test_employee_creation_editing_and_profile`: Verifies password-mismatch validation, employee creation/editing, read-only `GET /api/v1/auth/profile/` across all 3 roles (`405` on `PATCH`/`PUT`), `404` on `/api/v1/auth/profile/picture/`, Owner-only persistent Organization QR endpoint (`403` for staff), and monthly summary inclusion.
   2. **`attendance.tests.AttendanceRulesTests`**
      - `test_location_100m_and_qr_sequence_rules`: Verifies 100m Haversine boundary, blocks `WORK_END` before `WORK_START` and `LUNCH_END` before `LUNCH_START`, allows `WORK_END` without lunch events, and keeps lunch events independent of `WORK_END`.
      - `test_qr_regeneration_invalidates_old_token`: Verifies Owner QR regeneration immediately invalidates prior QR tokens.
      - `test_work_outside_approval_and_rejection`: Verifies `PENDING` Work Outside does not mark attendance, duplicate pending requests are rejected (`409`), Owner accept creates official attendance, and Owner reject leaves attendance unmarked.
      - `test_holidays_manual_half_day_and_auto_absence_rules`: Verifies manual half-day (`0.5` present / `0.5` absent), holiday exclusion (`0` present / `0` absent) and skip in `process_auto_absence` (excluding Owner), and guard preventing auto-absence before `23:59 IST`.
      - `test_owner_excluded_from_employee_attendance`: Verifies Owner accounts are excluded from monitoring overview, counts, reports, and manual attendance while Employee & Computer Operator remain included.
      - `test_manual_attendance_current_historical_status_and_audit`: Verifies current/historical manual timings, editing, Full-Day Absent clearing conflicting timings with confirmation, Half-Day Absent calculations, QR record protection, audit trail creation, future/holiday/retention rejections, and `403` for staff.
      - `test_calendar_month_attendance_retention_policy`: Verifies calendar-month retention across all 4 attendance tables and `--dry-run` preview behavior.

   ## 2. Flutter Widget Tests

   - `mobile/test/navigation_test.dart`: Verifies Owner (`Attendance`, `Employees`, `Calculator`, `Profile`) and Employee/Computer Operator (`Attendance`, `Calculator`, `Profile`) bottom navigation, Owner-only `View Organization QR Code`, and strictly read-only profiles without profile picture controls.
   - `mobile/test/calculator_test.dart`: Verifies the 7 fixed INR denominations (`₹2,000`–`₹10`), live `Notes Total` (sum of quantities) and `Complete Total` (sum of amounts), invalid input prevention, and `Clear`.

   To run locally once Flutter SDK is installed:
   ```bash
   cd mobile
   flutter analyze
   flutter test
   ```
   Or trigger `.github/workflows/ci-and-apk.yml` in GitHub Actions to run PostgreSQL backend tests, Flutter tests, and signed APK generation automatically.
