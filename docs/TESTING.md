# DMS – Testing Documentation

## 1. Automated Backend Tests (Django)

Run from `backend/`:

```bash
# Linux / macOS (SQLite)
USE_SQLITE=True python manage.py check
USE_SQLITE=True python manage.py makemigrations --check --dry-run
USE_SQLITE=True python manage.py test --verbosity=2
```

```powershell
# Windows PowerShell (SQLite)
$env:USE_SQLITE="True"
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test --verbosity=2
```

To verify migrations against a local/test database:

```bash
python manage.py migrate --noinput
python manage.py migrate --check
```

When run against SQLite, `PostgresRetentionConcurrencyTests` is automatically skipped because PostgreSQL transaction-scoped advisory locks require PostgreSQL. Run against PostgreSQL (or via `.github/workflows/ci-and-apk.yml`) to execute all 19 tests.

### Test Suites (19 tests total)

1. **`accounts.tests.AccountsAndSecurityTests`** (5 tests)
   - `test_public_org_and_employee_dropdown`: Verifies organization list and org-scoped pre-login employee dropdown.
   - `test_device_binding_and_single_active_session`: Verifies single-active-device enforcement for Employees/Computer Operators (`409 Conflict` on a second device), account-switching prevention (`403 Forbidden`), same-installation token rotation, logout releasing the slot, and Owner login replacing prior Owner sessions.
   - `test_role_permissions_and_tenant_isolation`: Verifies role checks (`403` for staff on Owner-only endpoints) and cross-organization isolation.
   - `test_employee_creation_editing_and_profile`: Verifies employee CRUD, validation, read-only profile endpoint, Owner-only QR endpoints, and monthly attendance summary.
   - `test_authorized_device_reset_and_owner_recovery`: Verifies Owner-only employee device reset (`POST /api/v1/employees/<id>/reset-device/`), immediate token revocation (`401`), and `recover_owner_device` CLI recovery.

2. **`accounts.tests.AppReleaseTests`** (2 tests)
   - `test_organization_email_endpoints_removed`: Verifies removed organization email, verification, OTP, and test-email endpoints return `404`.
   - `test_app_release_version_check_and_permissions`: Verifies Owner-only APK release management, optional vs mandatory version checks, and deactivation behavior.

3. **`attendance.tests.AttendanceRulesTests`** (7 tests)
   - `test_location_100m_and_qr_sequence_rules`: Verifies 100m Haversine boundary, blocks `WORK_END` before `WORK_START` and `LUNCH_END` before `LUNCH_START`, allows `WORK_END` without lunch events, and keeps lunch events independent of `WORK_END`.
   - `test_qr_regeneration_invalidates_old_token`: Verifies Owner QR regeneration immediately invalidates prior tokens.
   - `test_work_outside_approval_and_rejection`: Verifies `PENDING` requests do not mark attendance, duplicates return `409`, Owner accept records official attendance, and reject leaves attendance unmarked.
   - `test_holidays_manual_half_day_and_auto_absence_rules`: Verifies half-day calculations, holiday exclusion, Owner exclusion, and the `23:59 IST` guard in `process_auto_absence`.
   - `test_calendar_month_attendance_retention_policy`: Verifies calendar-month retention cutoffs (April 30 retains January; May 1 deletes January; June 1 deletes February; July 1 deletes March) across all 4 attendance tables and `--dry-run` preview behavior.
   - `test_owner_excluded_from_employee_attendance`: Verifies Owners are excluded from monitoring overview, counts, reports, and manual attendance.
   - `test_manual_attendance_current_historical_status_and_audit`: Verifies current/historical manual timings, editing, Full-Day Absent confirmation and timing clearing, Half-Day calculations, QR record protection, audit trail creation, future/holiday/retention rejections, and `403` for staff.

4. **`attendance.tests.NotificationsAndRetentionTests`** (2 tests)
   - `test_owner_notifications_workflow_permissions_and_persistence`: Verifies persistent in-app Owner notifications across logins, unread counts, mark-read, request-decision sync, `403` for staff, and `404` on removed archive endpoints (`/api/v1/attendance/archives/` and `/retry-email/`).
   - `test_direct_retention_cleanup_deletes_eligible_preserves_notifications_and_rolls_back_on_error`: Verifies dry-run preview counts, atomic rollback when deletion fails, non-zero `CommandError` exit from `purge_attendance_retention` on error, safe retry deleting expired rows across all 4 tables, `OwnerNotification` preservation (`work_outside_request=None`), untouched recent/holiday/employee/QR data, and CLI execution with `--date` and `--dry-run`.

5. **`attendance.tests.OrganizationAttendanceRulesTests`** (2 tests)
   - `test_new_and_existing_organizations_default_to_normal_and_permissions`: Verifies default `NORMAL` rules for all weekdays, auto-initialization, validation, org isolation, and `403` for staff.
   - `test_double_deduction_calculations_reports_and_holidays`: Verifies `NORMAL` vs `DOUBLE` absence deductions across reports and staff profile summaries, with holidays excluded.

6. **`attendance.tests.PostgresRetentionConcurrencyTests`** (1 test, PostgreSQL only)
   - `test_advisory_lock_key_distinct_and_postgres_serializes_same_org_month`: Verifies distinct lock keys and blocking behavior of `pg_advisory_xact_lock` across concurrent transactions sharing `(organization_id, year, month)`.

---

## 2. Attendance Retention Cleanup Verification

Retention cleanup permanently deletes records strictly older than the 3-full-prior-calendar-month cutoff (evaluated in `Asia/Kolkata` IST) from:

- `AttendanceRecord`
- `AttendanceDailyStatus`
- `WorkOutsideRequest` (`OwnerNotification` rows are preserved with `work_outside_request=None`)
- `ManualAttendanceAudit`

To verify safely against a local/test database:

```bash
cd backend

# 1. Dry-run preview (no deletions)
python manage.py purge_attendance_retention --dry-run

# 2. Dry-run for a specific IST evaluation date (e.g. May 1 deletes Jan records < Feb 1)
python manage.py purge_attendance_retention --date 2026-05-01 --dry-run

# 3. Actual deletion
python manage.py purge_attendance_retention
```

Each `(organization, year, month)` runs inside its own `transaction.atomic()` block with the PostgreSQL advisory lock. Failures are logged, rolled back without partial corruption, and cause `purge_attendance_retention` to exit non-zero (`CommandError`) so retries can run safely.

---

## 3. Flutter Tests

Run from `mobile/`:

```bash
flutter analyze
flutter test
```

### Widget Test Files (10 tests total)

- `mobile/test/attendance_rules_test.dart`: Verifies Owner `AttendanceRulesScreen` loads saved weekday rules, toggles days independently, and saves via `PUT /attendance/rules/`.
- `mobile/test/calculator_test.dart`: Verifies the 7 fixed INR denominations (`₹2,000`–`₹10`), live `Notes Total` and `Complete Total`, invalid input rejection, and `Clear`.
- `mobile/test/manual_attendance_test.dart`: Verifies `ManualAttendanceScreen` excludes Owners, shows 4 timings and attendance status options, and displays the confirmation dialog.
- `mobile/test/navigation_test.dart`: Verifies role-specific bottom navigation (`Owner`, `Employee`, `Computer Operator`), Owner Profile settings (including absence of `Organization Email`), staff read-only profile restrictions, and read-only `MyProfileScreen`.

---

## 4. CI Verification

`.github/workflows/ci-and-apk.yml` automatically runs:

1. `python manage.py check`, `python manage.py migrate --noinput`, and `python manage.py test --verbosity=2` against PostgreSQL 16.
2. `flutter analyze --no-fatal-infos` and `flutter test`.
3. Signed release APK build and artifact upload.
