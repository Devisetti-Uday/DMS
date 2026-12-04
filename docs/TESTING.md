   # DMS – Testing Documentation

   ## 1. Automated Backend Verification (Executed)

   Executed from `backend/`:
   ```powershell
   $env:USE_SQLITE="1"
   .\.venv\Scripts\python.exe manage.py check
   .\.venv\Scripts\python.exe manage.py test --verbosity=2
   ```

   ### Verified Test Cases (9/9 Passed)

   1. **`accounts.tests.AccountsAndSecurityTests`**
      - `test_public_org_and_employee_dropdown`: Verifies organization list & org-scoped employee login dropdown.
      - `test_device_binding_and_single_active_session`: Verifies Phone B is blocked (`409 Conflict`) while Phone A is active, device installation cannot switch employees (`403 Forbidden`), same-installation re-login rotates tokens, and explicit logout frees Phone B.
      - `test_role_permissions_and_tenant_isolation`: Verifies Employee & Computer Operator receive `403` on Owner-only endpoints and Org A Owner cannot view Org B records.
      - `test_employee_creation_editing_and_profile`: Verifies password-mismatch validation, employee creation/editing, read-only `GET /api/v1/auth/profile/` across all 3 roles (`405` on `PATCH`/`PUT`), `404` on `/api/v1/auth/profile/picture/`, Owner-only persistent Organization QR endpoint (`403` for staff), and monthly summary inclusion.
   2. **`attendance.tests.AttendanceRulesTests`**
      - `test_location_100m_and_qr_sequence_rules`: Verifies 100m Haversine boundary, blocks `WORK_END` before `WORK_START` and `LUNCH_END` before `LUNCH_START`, allows `WORK_END` without lunch events, and keeps lunch events independent of `WORK_END`.
      - `test_qr_regeneration_invalidates_old_token`: Verifies Owner QR regeneration immediately invalidates prior QR tokens.
      - `test_work_outside_approval_and_rejection`: Verifies `PENDING` Work Outside does not mark attendance, duplicate pending requests are rejected (`409`), Owner accept creates official attendance, and Owner reject leaves attendance unmarked.
      - `test_holidays_manual_half_day_and_auto_absence_rules`: Verifies manual half-day (`0.5` present / `0.5` absent), holiday exclusion (`0` present / `0` absent) and skip in `process_auto_absence`, and guard preventing auto-absence before `23:59 IST`.
      - `test_calendar_month_attendance_retention_policy`: Verifies calendar-month retention (January deleted on May 1, February on June 1, March on July 1; April 30 keeps January).

   ## 2. Flutter Widget Tests (Included, Pending Local Flutter SDK)

   `mobile/test/navigation_test.dart` verifies:
   - Owner bottom navigation displays Attendance, Employees, and Profile only
   - Employee and Computer Operator bottom navigation display Attendance and Profile only
   - No Orders or Calculator tabs remain

   To run locally once Flutter SDK is installed:
   ```bash
   cd mobile
   flutter analyze
   flutter test
   ```
   Or trigger `.github/workflows/ci-and-apk.yml` in GitHub Actions to run PostgreSQL backend tests, Flutter tests, and signed APK generation automatically.
