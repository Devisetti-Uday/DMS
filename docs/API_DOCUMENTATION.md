# DMS – REST API Documentation

Base URL: `/api/v1/`
Authentication Header: `Authorization: Bearer <token>`
Optional Device Header: `X-Installation-UUID: <uuid>`
Timezone: All timestamps and dates are evaluated and returned in `Asia/Kolkata` (IST).

---

## 1. Health & Organizations

- `GET /api/v1/health/` *(Public)* — Service health check.
- `GET /api/v1/organizations/` *(Public)* — List active organizations for initial device setup.
- `GET /api/v1/organizations/<org_id>/employees/` *(Public)* — List active employees under an organization for the Login dropdown (`id`, `name`, `category`, `category_display`).
- `GET /api/v1/organizations/current/location/` *(Owner only)* — View registered organization coordinates.
- `PUT /api/v1/organizations/current/location/` *(Owner only)* — Update organization latitude & longitude (`{ "latitude": 12.9716, "longitude": 77.5946 }`).
- `GET /api/v1/organizations/current/qr/` *(Owner only)* — Get organization QR token & base64 PNG.
- `POST /api/v1/organizations/current/qr/regenerate/` *(Owner only)* — Regenerate organization QR token (invalidates prior QR).

---

## 2. Authentication & Profile

- `POST /api/v1/auth/login/` *(Public)*
  - Body: `{ "organization_id", "employee_id", "password", "installation_uuid", "device_name" }`
  - Enforces device binding (`403` if installation is bound to another employee) and single active session (`409` if logged in on another device; rotates token if same bound installation).
- `GET /api/v1/auth/session/` *(Authenticated)* — Validate active session token and return fresh employee & organization objects.
- `POST /api/v1/auth/logout/` *(Authenticated)* — Deactivate current session token.
- `GET /api/v1/auth/profile/` *(Authenticated, read-only)* — Profile details; includes `monthly_attendance_summary` for Employee & Computer Operator. (`PATCH`/`PUT`/`POST` are disabled across all roles.)

---

## 3. Employees (Owner Only)

- `GET /api/v1/employees/` — List all employees in Owner's organization.
- `POST /api/v1/employees/` — Create employee (`name`, `mobile_number`, `category` in `OWNER|COMPUTER_OPERATOR|EMPLOYEE`, `password`, `confirm_password`).
- `GET /api/v1/employees/<employee_id>/` — Retrieve employee details.
- `PATCH /api/v1/employees/<employee_id>/` — Update `name`, `mobile_number`, `category`, `is_active`.
- `POST /api/v1/employees/<employee_id>/reset-password/` — Reset password (`password`, `confirm_password`).
- `POST /api/v1/employees/<employee_id>/reset-device/` — Revoke active session(s) and release device installation binding so the employee can log in on a new installation.

---

## 4. Attendance, Work Outside, Monitoring & Holidays

- `GET /api/v1/attendance/today/` *(All org members)* — Today's IST date, 4 timings, holiday status, eligible events, today's Work Outside requests.
- `POST /api/v1/attendance/verify-location/` — `{ "latitude", "longitude" }` -> ephemeral 100m check (never saved in DB).
- `POST /api/v1/attendance/verify-qr/` — `{ "latitude", "longitude", "qr_token" }` -> verifies 100m radius + org QR token + returns `eligible_events`.
- `POST /api/v1/attendance/qr-submit/` — `{ "latitude", "longitude", "qr_token", "event_type" }` -> records official attendance with server IST timestamp.
- `GET /api/v1/attendance/work-outside/` — List eligible Work Outside events & today's requests.
- `POST /api/v1/attendance/work-outside/` — Submit `PENDING` Work Outside request (`{ "event_type" }`). Does not mark official attendance until Owner accepts.
- `GET /api/v1/attendance/monitoring/overview/?date=YYYY-MM-DD` *(Owner only)* — Daily overview of non-Owner employees (`EMPLOYEE` and `COMPUTER_OPERATOR`), summary counts, `timing_sources`, and `pending_requests_count`.
- `GET /api/v1/attendance/monitoring/requests/?status=PENDING` *(Owner only)* — List Work Outside requests (excludes Owners).
- `POST /api/v1/attendance/monitoring/requests/<request_id>/accept/` *(Owner only)* — Approve request and create official `AttendanceRecord`.
- `POST /api/v1/attendance/monitoring/requests/<request_id>/reject/` *(Owner only)* — Reject request without marking attendance.
- `GET /api/v1/attendance/monitoring/employee-day/?employee_id=ID&date=YYYY-MM-DD` *(Owner only)* — Load existing timings (with source), status, retention window info, and manual audit history for an employee & date.
- `POST /api/v1/attendance/monitoring/manual-entry/` *(Owner only)* — Save manual timings (`work_start`, `lunch_start`, `lunch_end`, `work_end` in IST `HH:MM`) and `attendance_status` (`NORMAL` | `FULL_ABSENT` | `HALF_DAY`) with audit trail.
- `POST /api/v1/attendance/monitoring/manual-status/` *(Owner only)* — `{ "employee_id", "date", "status": "FULL_ABSENT"|"HALF_DAY" }`.
- `GET /api/v1/attendance/monitoring/employees/<employee_id>/report/?year=YYYY&month=M` *(Owner only)* — Monthly present/absent totals (`1`, `0.5`, holidays=`0`) and attendance history table.
- `GET /api/v1/attendance/holidays/` *(Owner only)* — List organization holidays.
- `POST /api/v1/attendance/holidays/` *(Owner only)* — Mark date as organization holiday (`{ "holiday_date", "title" }`).
- `DELETE /api/v1/attendance/holidays/<holiday_id>/` *(Owner only)* — Remove holiday.
