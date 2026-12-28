# Distributor Management System (DMS)

A full-stack, multi-organization **Distributor Management System** for managing employees, attendance, work-outside approvals, reporting, in-app notifications, and scheduled attendance retention cleanup.

DMS consists of a **Flutter** Android application and a **Django + Django REST Framework** backend backed by **PostgreSQL**.

---

## Contents

- [Overview](#overview)
- [Core capabilities](#core-capabilities)
- [Roles and permissions](#roles-and-permissions)
- [Technology stack](#technology-stack)
- [Architecture](#architecture)
- [Repository structure](#repository-structure)
- [How attendance works](#how-attendance-works)
- [Attendance deduction rules](#attendance-deduction-rules)
- [Authentication and device security](#authentication-and-device-security)
- [Attendance retention cleanup](#attendance-retention-cleanup)
- [Local development setup](#local-development-setup)
- [Configuration](#configuration)
- [Running the backend](#running-the-backend)
- [Running the Flutter application](#running-the-flutter-application)
- [Testing](#testing)
- [Docker and deployment](#docker-and-deployment)
- [API overview](#api-overview)
- [Security and operational notes](#security-and-operational-notes)
- [Documentation](#documentation)

---

## Overview

DMS provides a centralized, organization-isolated platform for distributor businesses to manage employee attendance and day-to-day workflows from a mobile application:

- Multiple organizations with isolated tenant data.
- Role-based access control (`OWNER`, `COMPUTER_OPERATOR`, `EMPLOYEE`).
- QR-based attendance with 100-meter GPS proximity validation.
- Manual attendance entry and corrections with an immutable audit trail.
- Work-outside requests with Owner approval and persistent in-app notifications.
- Monthly attendance summaries and employee reports.
- Automated calendar-month attendance retention cleanup directly in PostgreSQL.

Email features (SMTP delivery, organization email settings, OTP verification, test emails, Excel archives, and archive email retries) are intentionally not part of this application.

## Core capabilities

### Organization and employee management

- Organization-scoped employee accounts (`OWNER`, `COMPUTER_OPERATOR`, `EMPLOYEE`).
- Employee creation, editing, deactivation, password resets, and device resets by Owners.
- Organization reference GPS location (100-meter radius).
- Organization-specific QR code display and regeneration.
- Organization-specific weekday absence deduction rules.
- Organization holiday management.

### Attendance

- Camera-based QR scanning in the Flutter mobile application.
- Location validation against the organization's configured reference coordinates (100-meter radius).
- Employee GPS coordinates are used only for validation and are not stored.
- Fixed sequence enforcement across `WORK_START`, `LUNCH_START`, `LUNCH_END`, and `WORK_END`.
- Daily attendance status and monthly attendance summaries.
- Owner manual attendance entry/correction for current and historical dates within the retention window (Full-Day Absent, Half-Day Absent, or Normal timings) with `ManualAttendanceAudit` history.
- Automatic absence processing after `23:59 IST` for employees without a `WORK_START` record (skipping holidays and excluding Owners).
- Owner attendance monitoring (Owners are excluded from employee attendance counts and reports).

### Work Outside and in-app notifications

- Employees and Computer Operators can submit Work Outside requests with an optional reason.
- Requests remain `PENDING` without marking official attendance until reviewed by an Owner.
- Approving a request records official attendance; rejecting leaves attendance unmarked.
- Persistent PostgreSQL-backed in-app `OwnerNotification` records notify Owners of pending requests and sync read/handled status on decision.

### Other application features

- INR cash denomination calculator.
- Backend-managed Android APK release/update checks (`/api/v1/app/version/`).
- Role-aware Flutter navigation and read-only profile screens.

---

## Roles and permissions

| Role | Main responsibilities |
|---|---|
| **OWNER** | Organization administration, employee management, password/device resets, attendance monitoring, manual attendance, holidays, attendance rules, work-outside decisions, in-app notifications, QR/location settings, and app release management. |
| **COMPUTER_OPERATOR** | Personal attendance workflows, work-outside requests, calculator, and read-only profile with monthly attendance summary. |
| **EMPLOYEE** | Personal attendance workflows, work-outside requests, calculator, and read-only profile with monthly attendance summary. |

Authorization is enforced on the Django backend (`accounts/permissions.py`). All organization-owned records are scoped to the authenticated user's organization.

---

## Technology stack

### Mobile application

- Flutter & Dart (`sdk: ">=3.4.0 <4.0.0"`)
- Android (`min_sdk_android: 23` for launcher icons; APK distributed via release signing)
- `http`, `provider`, `flutter_secure_storage`, `shared_preferences`, `uuid`, `geolocator`, `mobile_scanner`, `intl`

### Backend

- Python 3.13
- Django (`>=5.1,<5.2`)
- Django REST Framework (`>=3.15,<3.16`)
- `psycopg[binary]` (`>=3.2,<3.3`) and `dj-database-url` (`>=2.2,<3.0`)
- `django-cors-headers`, `whitenoise`, `gunicorn`, `python-dotenv`
- `qrcode` and `Pillow` (for organization QR code PNG generation)
- `APScheduler` (for optional in-process or dedicated Docker scheduling)

### Database and infrastructure

- PostgreSQL (PostgreSQL 16 in Docker/CI; Neon PostgreSQL supported via `DATABASE_URL`)
- SQLite option (`USE_SQLITE=True`) for local testing/development
- Render (`deploy/render.yaml`) or Docker Compose (`deploy/docker-compose.yml`, `deploy/docker-compose.prod.yml`) + Nginx (`deploy/nginx.conf`)
- GitHub Actions for CI/signed APK builds (`.github/workflows/ci-and-apk.yml`) and scheduled jobs (`.github/workflows/attendance-cron.yml`)

---

## Architecture

```text
                  ┌──────────────────────────┐
                  │      Flutter Android     │
                  │       Mobile App         │
                  └────────────┬─────────────┘
                               │ HTTPS / REST
                               ▼
                  ┌──────────────────────────┐
                  │  Nginx Proxy / Render    │
                  │   TLS termination        │
                  └────────────┬─────────────┘
                               │
                               ▼
                  ┌──────────────────────────┐
                  │  Django + DRF Backend    │
                  │  (Gunicorn WSGI server)  │
                  │                          │
                  │  accounts/               │
                  │  attendance/             │
                  │  dms_config/             │
                  └────────────┬─────────────┘
                               │ psycopg / SQL
                               ▼
                  ┌──────────────────────────┐
                  │    PostgreSQL / Neon     │
                  └──────────────────────────┘
```

### Backend request flow

1. Flutter sends an HTTPS request to `/api/v1/...`.
2. `DeviceSessionAuthentication` validates the `Bearer` token (and optional `X-Installation-UUID` header) against `AuthSession` and `DeviceInstallation`.
3. DRF permissions (`IsOrganizationMember` or `IsOwner`) enforce role and organization isolation.
4. Views validate payloads with serializers and call domain logic in `attendance/services.py` or account views.
5. Responses are returned as JSON (`JSONRenderer`).

---

## Repository structure

```text
dms-django-main/
├── .github/
│   └── workflows/
│       ├── attendance-cron.yml    # Scheduled auto-absence and monthly retention cleanup
│       └── ci-and-apk.yml         # Backend PostgreSQL tests, Flutter checks, signed APK
├── backend/
│   ├── accounts/                  # Organizations, Employees, AuthSessions, DeviceInstallation,
│   │   ├── management/commands/   #   seed_demo_org, recover_owner_device
│   │   └── migrations/            # Django migrations
│   ├── attendance/                # Records, DailyStatus, WorkOutside, Holidays, Rules,
│   │   ├── management/commands/   #   process_auto_absence, purge_attendance_retention,
│   │   │                          #   run_attendance_scheduler
│   │   └── migrations/            # Django migrations
│   ├── dms_config/                # Django settings, URLs, WSGI/ASGI
│   ├── .env.example
│   ├── manage.py
│   ├── Procfile
│   └── requirements.txt
├── deploy/
│   ├── docker-compose.yml         # Local Docker stack (PostgreSQL + backend)
│   ├── docker-compose.prod.yml    # Production Docker stack (+ optional scheduler & nginx profiles)
│   ├── Dockerfile
│   ├── entrypoint.sh
│   ├── nginx.conf
│   └── render.yaml                # Render web + cron blueprint
├── docs/
│   ├── API_DOCUMENTATION.md
│   ├── SETUP_AND_DEPLOYMENT.md
│   └── TESTING.md
├── mobile/
│   ├── android/                   # Android project & signing template
│   ├── lib/                       # Flutter source (core, models, providers, screens, widgets)
│   ├── test/                      # Flutter widget tests
│   └── pubspec.yaml
└── README.md
```

---

## How attendance works

### QR attendance

1. The employee scans the organization's QR code using the mobile camera.
2. The app reads the current GPS location and submits it with the scanned token.
3. The backend checks the Haversine distance against `OrganizationLocation` (`ATTENDANCE_RADIUS_METERS = 100.0`) without storing employee coordinates, verifies `OrganizationQR.qr_token`, and enforces event sequence rules.
4. Valid requests insert an `AttendanceRecord` (and create/update `AttendanceDailyStatus` on `WORK_START`).

### Attendance sequence rules

- `WORK_START` must be recorded before any other event.
- `WORK_END` cannot be recorded before `WORK_START`.
- `LUNCH_END` cannot be recorded before `LUNCH_START`.
- Lunch events are independent of `WORK_END` (`WORK_END` is allowed without lunch events).
- Duplicate events on the same IST date are blocked.

### Automatic absence

`process_auto_absence` marks active non-Owner employees who have no `WORK_START` record (and no existing status) as `FULL_ABSENT` (`AUTO_ABSENCE`) after `23:59 IST`, skipping organization holidays. Employees created after the target date are skipped.

### Manual attendance

Owners can enter or update attendance for current or historical dates within the retention window. Changes to QR or Work Outside-verified timings are protected from overwriting, Full-Day Absent and status changes require confirmation, and every edit records a `ManualAttendanceAudit` entry.

---

## Attendance deduction rules

Each organization configures independent weekday rules (`OrganizationAttendanceRule`):

| Mode | Full-day absence | Half-day absence |
|---|---:|---:|
| `NORMAL` | 1 day | 0.5 day |
| `DOUBLE` | 2 days | 1 day |

- All seven weekdays default to `NORMAL`.
- Only Owners can view or modify rules (`/api/v1/attendance/rules/`).
- Holidays always count as `0` present / `0` absent regardless of weekday rules.

---

## Authentication and device security

- Passwords are hashed and verified with Django's authentication framework (`AUTH_USER_MODEL = "accounts.Employee"`, minimum length 6).
- Authenticated requests use `Authorization: Bearer <token>`.
- The mobile client sends a persistent installation identifier in `installation_uuid` at login and can include `X-Installation-UUID` on requests (validated against the session's bound `DeviceInstallation` when present).
- Each `DeviceInstallation` is bound to one employee and cannot be used to switch accounts (`403 Forbidden`).
- **Owner policy:** Logging in on a new device replaces all previous active Owner sessions and releases previous device installations, keeping the new installation active.
- **Employee & Computer Operator policy:** Only one active device installation/session is permitted at a time; a login attempt from another device returns `409 Conflict` (`ACTIVE_SESSION_EXISTS`).
- **Reset & recovery:** Owners can reset an employee's device binding via `POST /api/v1/employees/<id>/reset-device/`. Locked-out Owners (or accounts via `--allow-any-role`) can be recovered via `python manage.py recover_owner_device`.
- Session lifetime defaults to `30` days (`SESSION_EXPIRY_DAYS`).

---

## Attendance retention cleanup

DMS retains **3 full prior calendar months** of attendance data, evaluated in `Asia/Kolkata` (IST).

The exclusive cutoff date (`get_retention_cutoff_date()` in `backend/attendance/services.py`) is the **1st day of `(current_month - 3)`**:

- On April 30 → cutoff `< Jan 1` (January retained)
- On May 1 → cutoff `< Feb 1` (January permanently deleted; Feb, Mar, Apr retained)
- On June 1 → cutoff `< Mar 1` (February permanently deleted; Mar, Apr, May retained)
- On July 1 → cutoff `< Apr 1` (March permanently deleted; Apr, May, Jun retained)

When executed, `purge_attendance_retention`:

1. Logs the IST evaluation date, exclusive cutoff date, affected months, and eligible row counts.
2. When `--dry-run` is passed, previews counts and exits without deleting any data.
3. Permanently deletes eligible rows strictly older than the cutoff date across the 4 attendance tables:
   - `AttendanceRecord`
   - `AttendanceDailyStatus`
   - `WorkOutsideRequest` (`OwnerNotification.work_outside_request` uses `on_delete=SET_NULL`, preserving in-app notification history)
   - `ManualAttendanceAudit`
4. Runs each `(organization, year, month)` inside its own `transaction.atomic()` block while holding the PostgreSQL transaction-scoped advisory lock (`pg_advisory_xact_lock`).
5. On error, logs the exception, rolls back that organization/month transaction cleanly so retries are safe and idempotent, continues processing remaining months, and exits non-zero (`CommandError`).
6. Leaves recent attendance data, holidays, employees, organizations, QR configs, and Owner notifications untouched.

### Manual retention commands

From `backend/`:

```bash
# Preview eligible deletions without modifying data
python manage.py purge_attendance_retention --dry-run

# Preview for a specific IST date
python manage.py purge_attendance_retention --date 2026-05-01 --dry-run

# Permanently delete eligible expired records
python manage.py purge_attendance_retention
```

### Scheduled execution

Only **one** scheduling mechanism should be active per environment to avoid duplicate runs:

- **GitHub Actions** (`.github/workflows/attendance-cron.yml`):
  - Auto-absence: daily at `19:05 UTC` (`00:35 IST`) → `python manage.py process_auto_absence`
  - Retention cleanup: monthly on the 1st at `00:15 UTC` (`05:45 IST`) → `python manage.py purge_attendance_retention`
- **Render Blueprint** (`deploy/render.yaml`):
  - Auto-absence: daily at `18:29 UTC` (`23:59 IST`) → `python manage.py process_auto_absence`
  - Retention cleanup: monthly on the 1st at `00:05 UTC` (`05:35 IST`) → `python manage.py purge_attendance_retention`
- **Dedicated Docker scheduler** (`deploy/docker-compose.prod.yml --profile scheduler`):
  - Runs `python manage.py run_attendance_scheduler` (`23:59 IST` daily auto-absence, `00:15 IST` day 1 monthly retention cleanup).
- **Optional in-process scheduler** (`ENABLE_IN_PROCESS_SCHEDULER=True` in `backend/attendance/apps.py`):
  - `23:59 IST` daily auto-absence, `00:05 IST` day 1 monthly retention cleanup (keep `False` when using GitHub Actions, Render cron, or the dedicated Docker scheduler).

---

## Local development setup

### Prerequisites

- Python 3.13
- PostgreSQL 16 (or SQLite via `USE_SQLITE=True` for quick local checks/tests)
- Flutter SDK (`>=3.4.0 <4.0.0` Dart constraint; CI uses Flutter `3.50.2`) and Android SDK
- Git
- Docker (optional, for containerized local/production runs)

### 1. Clone the repository

```bash
git clone https://github.com/Devisetti-Uday/DMS.git
cd DMS
```

### 2. Configure the backend environment

```bash
cd backend
cp .env.example .env
```

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Edit `backend/.env` with your local values. Never commit `.env` or secret credentials.

### 3. Install dependencies and apply migrations

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
```

### 4. Seed an initial organization and Owner (optional, local/initial setup)

`seed_demo_org` prompts interactively for organization name, Owner details, password, and optional coordinates:

```bash
python manage.py seed_demo_org
```

### 5. Install Flutter dependencies

```bash
cd ../mobile
flutter pub get
```

---

## Configuration

Variables referenced by `backend/.env.example` and `backend/dms_config/settings.py`:

| Variable | Default in `settings.py` | Purpose |
|---|---|---|
| `SECRET_KEY` | `dev-insecure-change-me-in-production` | Django cryptographic secret key (override in production) |
| `DEBUG` | `False` | Enable Django debug mode (`True`/`False`) |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1,10.0.2.2` | Comma-separated allowed hostnames |
| `USE_SQLITE` | `False` | Use local `backend/db.sqlite3` instead of PostgreSQL |
| `DATABASE_URL` | *(unset)* | PostgreSQL connection URL (parsed by `dj-database-url`, e.g. Neon) |
| `DB_NAME` | `dms_db` | PostgreSQL database name (used when `DATABASE_URL` and `USE_SQLITE` are unset) |
| `DB_USER` | `dms_user` | PostgreSQL username |
| `DB_PASSWORD` | `dms_password` | PostgreSQL password |
| `DB_HOST` | `localhost` | PostgreSQL host |
| `DB_PORT` | `5432` | PostgreSQL port |
| `STATIC_ROOT` | `backend/staticfiles` | Collected static files directory (served via WhiteNoise) |
| `CORS_ALLOW_ALL_ORIGINS` | `False` | Allow all CORS origins (`True`/`False`) |
| `CORS_ALLOWED_ORIGINS` | *(empty)* | Comma-separated allowed CORS origins |
| `CSRF_TRUSTED_ORIGINS` | *(empty)* | Comma-separated trusted CSRF origins |
| `SESSION_EXPIRY_DAYS` | `30` | Auth session expiry duration in days |
| `ENABLE_IN_PROCESS_SCHEDULER` | `False` | Start APScheduler inside the web process (`False` recommended with external cron/scheduler) |
| `SECURE_SSL_REDIRECT` | `False` | Redirect HTTP requests to HTTPS |
| `SECURE_HSTS_SECONDS` | `0` | HTTP Strict Transport Security max-age |
| `SESSION_COOKIE_SECURE` | `False` | Mark session cookies as HTTPS-only (`True` in production) |
| `CSRF_COOKIE_SECURE` | `False` | Mark CSRF cookies as HTTPS-only (`True` in production) |

Notes:
- `TIME_ZONE` is hard-coded to `"Asia/Kolkata"` in `backend/dms_config/settings.py` (deployment manifests also pass `TIME_ZONE=Asia/Kolkata` explicitly).
- `ATTENDANCE_RADIUS_METERS` is fixed at `100.0` in `backend/dms_config/settings.py`.
- `deploy/entrypoint.sh` also reads `RUN_MIGRATIONS_ON_START` and `RUN_COLLECTSTATIC_ON_START` (both default to `true`).
- Flutter accepts `--dart-define=DMS_API_BASE_URL=<url>` at build/run time (defaults to `http://10.0.2.2:8000/api/v1` in `mobile/lib/core/config/app_config.dart`).

### Secrets

Never commit `.env` files, database credentials, `SECRET_KEY` values, Android release keystores, or `mobile/android/key.properties`.

---

## Running the backend

From `backend/`:

```bash
python manage.py runserver 0.0.0.0:8000
```

Production WSGI command (used in `backend/Procfile` and `deploy/render.yaml`):

```bash
gunicorn dms_config.wsgi:application --bind 0.0.0.0:$PORT
```

Health check endpoint:

```text
GET http://localhost:8000/api/v1/health/
```

Returns JSON containing `status`, `service`, `database`, and `timezone` (`503` if the database check fails).

Useful management commands:

```bash
python manage.py migrate
python manage.py seed_demo_org
python manage.py recover_owner_device --org-code <org_slug> --mobile <owner_mobile>
python manage.py process_auto_absence [--date YYYY-MM-DD]
python manage.py purge_attendance_retention [--date YYYY-MM-DD] [--dry-run]
python manage.py run_attendance_scheduler
```

---

## Running the Flutter application

From `mobile/`:

```bash
flutter pub get
flutter run --dart-define=DMS_API_BASE_URL=http://10.0.2.2:8000/api/v1
```

`10.0.2.2` maps to the host machine from an Android emulator. On a physical device, use the host's reachable LAN IP address. Always include the `/api/v1` suffix.

For a signed release APK (with `mobile/android/key.properties` and keystore configured):

```bash
flutter build apk --release --dart-define=DMS_API_BASE_URL=https://YOUR_API_HOST/api/v1
```

Preserve the existing release keystore and `key.properties` across updates so signing certificates match installed builds.

---

## Testing

### Backend (Django)

From `backend/`:

```bash
# Quick local run using SQLite
USE_SQLITE=True python manage.py check
USE_SQLITE=True python manage.py makemigrations --check --dry-run
USE_SQLITE=True python manage.py test --verbosity=2
```

On Windows PowerShell:

```powershell
$env:USE_SQLITE="True"
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test --verbosity=2
```

To run the PostgreSQL-specific advisory lock concurrency test (`PostgresRetentionConcurrencyTests`), run the test suite against PostgreSQL (as CI does in `.github/workflows/ci-and-apk.yml`).

### Flutter

From `mobile/`:

```bash
flutter analyze
flutter test
```

See [docs/TESTING.md](docs/TESTING.md) for the test suite breakdown and retention cleanup verification steps.

---

## Docker and deployment

### Local Docker Compose (`deploy/docker-compose.yml`)

Starts PostgreSQL 16 and the Django backend on port `8000`:

```bash
cd deploy
docker compose up --build -d
```

### Production Docker Compose (`deploy/docker-compose.prod.yml`)

Uses `backend/.env` and exposes optional profiles:

```bash
docker compose -f deploy/docker-compose.prod.yml up --build -d
# Optional dedicated scheduler (only when external cron is disabled):
docker compose -f deploy/docker-compose.prod.yml --profile scheduler up -d
# Optional Nginx reverse proxy (ports 80/443):
docker compose -f deploy/docker-compose.prod.yml --profile proxy up -d
```

### Render Blueprint (`deploy/render.yaml`)

Provisions:

- `dms-backend` — Django + Gunicorn web service (runs `collectstatic` and `migrate --noinput` on build).
- `dms-auto-absence-ist` — daily cron (`29 18 * * *` / `23:59 IST`).
- `dms-attendance-retention-ist` — monthly cron (`5 0 1 * *` / `05:35 IST` on the 1st).

Set `DATABASE_URL` in Render before deploying.

### GitHub Actions

- `.github/workflows/ci-and-apk.yml`: Runs `manage.py check`, `manage.py migrate --noinput`, and `manage.py test --verbosity=2` against PostgreSQL 16, followed by `flutter analyze --no-fatal-infos`, `flutter test`, and signed release APK build.
- `.github/workflows/attendance-cron.yml`: Scheduled daily auto-absence and monthly retention cleanup (supports manual `workflow_dispatch` with `job` and `dry_run` inputs).

---

## API overview

All API endpoints are versioned under `/api/v1/`:

| Prefix | Responsibility |
|---|---|
| `/api/v1/health/` | Service and database health check |
| `/api/v1/auth/` | Login, session validation, logout, profile |
| `/api/v1/organizations/` | Organization list, login employee dropdown, location, QR view/regenerate |
| `/api/v1/employees/` | Employee CRUD, password reset, device binding reset |
| `/api/v1/attendance/` | Today's attendance, location/QR check & submit, work outside, monitoring, manual entry, reports, holidays, weekday rules, Owner in-app notifications |
| `/api/v1/app/` | App version check and APK release metadata management |

---

## Security and operational notes

- Enforce organization isolation and role permissions on the backend for every endpoint.
- Keep `DEBUG=False`, strong `SECRET_KEY`, HTTPS proxy settings, and restricted `ALLOWED_HOSTS` / `CORS_ALLOWED_ORIGINS` in production.
- Do not commit secrets, `.env` files, or Android signing files.
- Never persist employee GPS coordinates collected solely for proximity verification.
- Run only one active scheduler for `process_auto_absence` and `purge_attendance_retention`.
- Always apply migrations via `python manage.py migrate --noinput`; never modify historical migrations already applied in production.
- Back up PostgreSQL before destructive schema or retention operations.

---

## Documentation

- [docs/TESTING.md](docs/TESTING.md) — backend/Flutter test suites and retention cleanup testing.
- [docs/SETUP_AND_DEPLOYMENT.md](docs/SETUP_AND_DEPLOYMENT.md) — setup, deployment, and APK signing guide.
- [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) — API endpoint reference.
