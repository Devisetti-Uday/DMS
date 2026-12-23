# Distributor Management System (DMS)

A full-stack, multi-organization **Distributor Management System** for managing employees, attendance, attendance approvals, reporting, notifications, and monthly attendance archives.

DMS consists of a Flutter Android application and a REST API backend. The backend is being migrated from Django to **Java 21 + Spring Boot**, while retaining the existing PostgreSQL database model and mobile application workflows.

> **Project status:** The Spring Boot migration has been implemented and passed the current automated backend and Flutter test suites, as well as a local PostgreSQL smoke test. Production cutover and Oracle Cloud deployment are separate pending steps. Do not treat the Spring Boot backend as production-deployed until the migration, environment, and end-to-end checks are completed.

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
- [Attendance retention and archival](#attendance-retention-and-archival)
- [Local development setup](#local-development-setup)
- [Configuration](#configuration)
- [Running the backend](#running-the-backend)
- [Running the Flutter application](#running-the-flutter-application)
- [Testing](#testing)
- [Docker and deployment](#docker-and-deployment)
- [Database migration notes](#database-migration-notes)
- [API overview](#api-overview)
- [Security and operational notes](#security-and-operational-notes)
- [Known status and future work](#known-status-and-future-work)

---

## Overview

Distributor businesses often need a consistent way to manage employee attendance across an organization. Manual attendance registers and disconnected spreadsheets make it difficult to track daily attendance, review employee activity, handle off-site work, and prepare monthly records.

DMS provides a centralized, organization-aware system in which owners and computer operators can manage employee workflows while employees record attendance through the mobile application.

The system is designed around:

- Multiple organizations with isolated data.
- Role-based access control.
- QR-based attendance with location validation.
- Manual attendance correction with an audit trail.
- Owner review of work-outside requests.
- Monthly reporting and attendance archival.
- A mobile application that communicates with the backend through REST APIs.

## Core capabilities

### Organization and employee management

- Organization-scoped employee records.
- Owner, computer operator, and employee roles.
- Employee creation and management by authorized users.
- Organization settings and location configuration.
- Organization-specific QR attendance configuration.
- Organization-specific attendance deduction rules.

### Attendance

- QR-based employee check-in.
- Camera-based QR scanning in the mobile application.
- Location validation against the organization's configured location.
- A 100-metre validation radius.
- GPS coordinates are used for validation and are not stored as attendance history.
- Work-start, lunch-start, lunch-end, and work-end actions.
- Daily attendance status and monthly summaries.
- Manual attendance entry and correction for current and historical dates.
- Full-day and half-day manual attendance.
- Manual attendance audit records.
- Automatic absence processing for employees who have no work-start record for the applicable day.
- Organization holidays.
- Owner attendance monitoring, excluding the owner from employee attendance monitoring.

### Work Outside

- Employees can submit requests to work outside the organization premises.
- Owners can review requests and approve or reject them.
- Owner notifications support review of pending requests.

### Reporting and archives

- Employee attendance reports and monthly summaries.
- Excel archive exports.
- Email delivery of monthly archive files.
- Retry handling for archive email failures.
- Archive verification and safeguards against duplicate/concurrent processing.
- Attendance retention based on calendar months.

### Other application features

- In-app calculator.
- Notifications.
- App release/update support.
- Role-aware navigation and screens.

---

## Roles and permissions

| Role | Main responsibilities |
|---|---|
| **OWNER** | Organization administration, employee management, settings, attendance monitoring, holidays, attendance rules, work-outside decisions, notifications, and archive operations. |
| **COMPUTER_OPERATOR** | Authorized day-to-day employee and attendance operations, subject to role permissions. |
| **EMPLOYEE** | Personal attendance workflows, work-outside requests, and access to permitted personal attendance information. |

Authorization is enforced by the backend. Hiding a button or screen in Flutter is not considered a security boundary.

All organization-owned records must be accessed within the authenticated user's organization context.

---

## Technology stack

### Mobile application

- Flutter
- Dart
- Android
- REST API integration
- QR scanning and camera access
- Location services for attendance validation

### Backend

- Java 21
- Spring Boot 3.4.2
- Spring Web
- Spring Security
- Spring Data JPA / Hibernate
- Bean Validation
- Maven
- Flyway database migrations
- PostgreSQL JDBC driver
- Apache POI for Excel generation
- ZXing for QR-related functionality
- Spring Mail for email delivery
- Spring Scheduler for scheduled backend tasks

### Database and infrastructure

- PostgreSQL
- Neon PostgreSQL for the existing hosted database
- Docker and Docker Compose
- Nginx reverse proxy configuration
- Oracle Cloud VM is the planned Spring Boot hosting target
- GitHub Actions for CI and Android build workflows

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
                  │       Nginx Proxy        │
                  │   TLS termination       │
                  └────────────┬─────────────┘
                               │
                               ▼
                  ┌──────────────────────────┐
                  │    Spring Boot API       │
                  │                          │
                  │  Controllers             │
                  │  Services                │
                  │  Repositories / JPA      │
                  │  Spring Security         │
                  │  Scheduled jobs          │
                  │  Excel / Email services  │
                  └────────────┬─────────────┘
                               │ JDBC
                               ▼
                  ┌──────────────────────────┐
                  │    PostgreSQL / Neon     │
                  └──────────────────────────┘
```

The Spring Boot backend is structured as a modular monolith. Feature areas are separated into packages, but they run as one application and use one relational database.

### Backend request flow

1. Flutter sends an HTTPS request to the REST API.
2. Spring Security and the device-session filter validate the request.
3. The authenticated employee and organization context are established.
4. The controller validates the request and delegates to a service.
5. The service applies business rules and uses repositories for database access.
6. The API returns a JSON response.

---

## Repository structure

The main repository is organized approximately as follows:

```text
DMS/
├── .github/
│   └── workflows/
│       └──                 # CI and Android build workflows
│
├── mobile/
│   ├── lib/                # Flutter application source
│   ├── test/               # Flutter tests
│   ├── android/            # Android project and build configuration
│   └── pubspec.yaml
│
├── springboot-backend/
│   ├── src/
│   │   ├── main/
│   │   │   ├── java/com/dms/
│   │   │   │   ├── appupdates/
│   │   │   │   ├── attendance/
│   │   │   │   ├── auth/
│   │   │   │   ├── cli/
│   │   │   │   ├── common/
│   │   │   │   ├── config/
│   │   │   │   ├── email/
│   │   │   │   ├── employees/
│   │   │   │   ├── exception/
│   │   │   │   ├── health/
│   │   │   │   ├── holidays/
│   │   │   │   ├── notifications/
│   │   │   │   ├── organizations/
│   │   │   │   ├── scheduler/
│   │   │   │   ├── security/
│   │   │   │   └── workoutsiderequests/
│   │   │   └── resources/
│   │   │       └── db/migration/
│   │   └── test/
│   ├── Dockerfile
│   └── pom.xml
│
├── deploy/
│   ├── docker-compose.yml
│   └── nginx.conf
│
├── docs/
│   └── springboot/
│       ├── API_MAPPING.md
│       ├── DATABASE_MIGRATION_GUIDE.md
│       └── DEPLOYMENT_OCI_DOCKER.md
│
└── README.md
```

Some generated files, local environment files, signing material, and build outputs are intentionally excluded from Git.

---

## How attendance works

### QR attendance

1. The employee opens the attendance screen.
2. The application requests camera access and scans the organization's QR code.
3. The application obtains the current location for validation.
4. The backend validates the QR/organization context and the location requirement.
5. The backend records the permitted attendance action.
6. The employee can continue through the applicable workday actions.

Location is used to validate proximity to the configured organization location. DMS does not retain the employee's GPS coordinates as attendance history.

### Attendance actions

The attendance workflow supports:

- Work start
- Lunch start
- Lunch end
- Work end

The backend validates the order and state of attendance actions rather than relying only on the mobile interface.

### Automatic absence

A scheduled process can mark an employee absent when the employee has no qualifying work-start record for the applicable date. Scheduled processing must be configured carefully so it does not conflict with another active scheduler or deployment.

### Manual attendance

Authorized users can record or correct attendance for current and past dates. Manual changes support full-day and half-day attendance and are recorded in an audit trail.

---

## Attendance deduction rules

Each organization can configure its own weekday deduction mode.

| Mode | Full-day absence | Half-day absence |
|---|---:|---:|
| NORMAL | 1 day | 0.5 day |
| DOUBLE | 2 days | 1 day |

- Each weekday can independently be configured as `NORMAL` or `DOUBLE`.
- All weekdays default to `NORMAL`.
- Rules are organization-specific.
- Only the Owner can view or modify these rules.
- Holidays are not affected by weekday deduction multipliers.

---

## Authentication and device security

The API uses authenticated sessions and device-installation identity.

- Passwords are verified using a password encoder compatible with the existing Django password format.
- Authenticated API requests use a bearer token.
- The mobile client sends an installation identifier using `X-Installation-UUID`.
- Sessions are associated with an employee, organization, and device installation.
- Session validation checks whether a session is active and valid.
- Employee and computer-operator device access is restricted according to the device-binding policy.
- Owner-controlled employee device reset and administrator recovery are supported.

**Owner device-switch policy:** The desired policy is for a new Owner login on another device to revoke the previous Owner session and move the Owner's device binding to the new installation. This policy is a planned follow-up change and should not be assumed to be active until implemented and tested. Do not confuse this with the current employee/computer-operator single-device restriction.

---

## Attendance retention and archival

DMS is designed to retain a rolling three-calendar-month attendance window.

Before old attendance data is purged:

1. The applicable organization/month archive is prepared.
2. Attendance records are exported to an Excel file.
3. The archive is emailed using the configured mail service.
4. Archive processing records its status for verification and retry.
5. Retention cleanup removes eligible old attendance data after the archival workflow permits it.

Archive and cleanup operations must be idempotent and protected against concurrent duplicate processing. Verify scheduler configuration before enabling scheduled jobs in a new deployment.

---

## Local development setup

### Prerequisites

Install the following tools:

- Java 21 JDK
- Maven 3.9+ (the project has been verified with Maven 3.10.3)
- PostgreSQL 16, or access to a compatible PostgreSQL database
- Flutter SDK compatible with the project's Flutter configuration
- Android Studio / Android SDK for Android builds
- Git

Docker is optional for local development but is used by the deployment configuration.

### 1. Clone the repository

```bash
git clone https://github.com/Devisetti-Uday/DMS.git
cd DMS
```

Use the Spring Boot migration branch while that branch remains the active development branch:

```bash
git checkout feature/springboot-migration
```

### 2. Configure the backend environment

Create the local environment file using the example:

```bash
cd springboot-backend
```

If the repository contains an environment template:

```bash
cp .env.example .env
```

On Windows PowerShell, use:

```powershell
Copy-Item .env.example .env
```

Edit `.env` locally and configure the database and other required settings. Never commit this file or share its secret values.

The backend expects a JDBC PostgreSQL URL, for example:

```text
jdbc:postgresql://HOST:5432/DATABASE?sslmode=require
```

Do not use a `postgres://` URL unless the application configuration explicitly converts it to JDBC format.

### 3. Prepare a database

For local development, create a dedicated PostgreSQL database. Do not point local experiments at a production database.

Example using PostgreSQL:

```sql
CREATE DATABASE dms_local;
```

Configure the database URL, username, and password in the backend environment.

### 4. Build and test the backend

From `springboot-backend/`:

```bash
mvn clean verify
```

### 5. Configure Flutter

From the repository root:

```bash
cd mobile
flutter pub get
```

---

## Configuration

The exact set of required variables is defined by the backend configuration and `.env.example`. Common settings include:

| Variable | Purpose |
|---|---|
| `DMS_DB_URL` | JDBC URL for PostgreSQL |
| `DMS_DB_USER` | Database username |
| `DMS_DB_PASSWORD` | Database password |
| `DATABASE_URL` | Optional fallback database URL if supported by the active configuration; use JDBC format |
| `DMS_DDL_AUTO` | Hibernate schema behavior; use `validate` for a database whose schema is managed by migrations |
| `DMS_FLYWAY_ENABLED` | Enables/disables Flyway migrations |
| `DMS_FLYWAY_BASELINE_ON_MIGRATE` | Flyway baseline behavior for an existing schema; review before using against an existing database |
| `DMS_CORS_ALLOWED_ORIGINS` | Allowed frontend origins, where applicable |
| `DMS_SCHEDULER_ENABLED` | Enables/disables scheduled backend tasks |
| `DMS_*` mail settings | SMTP host, port, username, password, sender, and related configuration |
| `PORT` | Server port; local default is `8000` |
| `TIME_ZONE` | Application time zone; use `Asia/Kolkata` for the current deployment context |

The exact variable names and defaults must be checked against `springboot-backend/src/main/resources/application.yml` and `.env.example` before deployment.

### Secrets

Never commit:

- `.env` files
- Database passwords or connection strings containing credentials
- SMTP passwords or API keys
- JWT/session secrets
- Android signing keystores
- `key.properties`
- Production tokens

Use GitHub Actions Secrets or the deployment host's secret/environment configuration for CI and production.

---

## Running the backend

From `springboot-backend/`:

```bash
mvn spring-boot:run
```

The local API listens on port `8000` unless overridden by configuration.

Health endpoint:

```text
GET http://localhost:8000/api/v1/health/
```

A successful health response should indicate that the application and database are reachable.

To create a local demo organization and Owner account, use the CLI task documented by the backend configuration/README. Use only a local test database and temporary credentials. Never seed demo users into production.

---

## Running the Flutter application

From `mobile/`:

```bash
flutter pub get
flutter run --dart-define=DMS_API_BASE_URL=http://10.0.2.2:8000/api/v1
```

`10.0.2.2` is the Android Emulator host mapping for a backend running on the development computer. For a physical Android device, use the computer's reachable LAN IP address and ensure the firewall allows the development port.

The API base URL must include `/api/v1`.

For a locally built release APK:

```bash
flutter build apk --release --dart-define=DMS_API_BASE_URL=https://YOUR_API_HOST/api/v1
```

Replace the placeholder with the actual API host.

### Android release signing

The release signing identity must remain consistent across updates.

- Preserve the existing release keystore.
- Preserve the matching `key.properties`.
- Do not regenerate the keystore for an update to an already distributed app.
- Do not install a CI fallback-signed APK over the existing production app.
- Verify that the APK signing certificate matches the currently distributed application before publishing an update.

The signing files are local secrets and must not be committed to Git.

---

## Testing

### Backend

Run all backend verification from `springboot-backend/`:

```bash
mvn clean verify
```

The test suite uses an isolated test configuration. Tests should not connect to the production Neon database.

### Flutter

Run from `mobile/`:

```bash
flutter analyze
flutter test
```

### Previously verified results

At the time of preparing this README, the Spring Boot migration had passed:

- Maven `clean verify`: 17 tests passed.
- Flutter `flutter test`: 12 tests passed.
- Flutter analysis: no errors; informational deprecation notices remained.
- Local PostgreSQL smoke test: application started, Flyway ran on a dedicated local test database, and the health endpoint returned a successful database status.
- Local authentication smoke test: seeded test Owner login and authenticated session endpoint succeeded.

These are historical verification results, not a guarantee that every feature has been end-to-end tested on a physical device or in production. Re-run the commands after making changes.

---

## Docker and deployment

The repository contains Docker and Nginx deployment configuration.

Planned deployment topology:

- Spring Boot API runs in a Docker container on an Ubuntu VM.
- Nginx is the public reverse proxy and handles HTTPS.
- PostgreSQL remains hosted separately on Neon.
- Flutter APK distribution is handled independently from backend deployment.
- GitHub Actions can be used for automated tests and signed Android builds.

Deployment-related files:

```text
springboot-backend/Dockerfile
deploy/docker-compose.yml
deploy/nginx.conf
docs/springboot/DEPLOYMENT_OCI_DOCKER.md
```

Before deploying:

1. Configure production environment variables and secrets.
2. Confirm database network access and TLS settings.
3. Review Flyway baseline and migration behavior against the actual database schema.
4. Confirm Hibernate is configured to validate rather than automatically alter the production schema.
5. Disable duplicate schedulers so only the intended scheduler processes attendance and retention jobs.
6. Configure Nginx, HTTPS certificates, firewall rules, and health checks.
7. Verify backups and a recovery procedure.
8. Run API smoke tests against the deployment.
9. Build and test the signed Flutter APK against the new API.
10. Keep the existing backend available until the new backend has passed acceptance testing and the cutover is approved.

Oracle Cloud is the planned host for the Spring Boot deployment; deployment should be marked complete only after the VM, Docker services, HTTPS, database connectivity, and mobile end-to-end flows are verified.

---

## Database migration notes

The existing application used Django with PostgreSQL. The Spring Boot migration is intended to preserve the existing data and mobile API behavior.

Important safeguards:

- Never drop or recreate the existing database as part of a normal deployment.
- Never assume `CREATE TABLE IF NOT EXISTS` proves that an existing table has the correct columns, constraints, indexes, or foreign keys.
- Review `docs/springboot/DATABASE_MIGRATION_GUIDE.md`.
- Compare the actual database schema with the JPA entities and Flyway migrations.
- Review Flyway baseline settings before running migrations against a non-empty database.
- Test migrations on a database copy or dedicated staging database first.
- Take and verify a database backup before production schema changes.
- Do not run destructive SQL without confirming the target database and exact affected records.

The Spring Boot backend uses Flyway for schema migration management and Hibernate validation for entity/schema compatibility.

---

## API overview

The backend exposes versioned REST endpoints under:

```text
/api/v1/
```

The API areas include:

| Area | Responsibility |
|---|---|
| Health | Application/database health check |
| Authentication | Login, session validation, and logout/session operations |
| Organizations | Organization information, settings, and location |
| Employees | Employee management and device reset operations |
| Attendance | QR attendance actions, daily status, and attendance workflows |
| Attendance reports | Employee and monthly attendance summaries |
| Attendance rules | Organization weekday deduction settings |
| Holidays | Organization holiday management |
| Work Outside | Employee requests and Owner decisions |
| Notifications | Owner notifications |
| Archives | Excel archive generation, status, verification, and retry |
| App updates | App release/update metadata |

For endpoint-level request and response details, consult:

- `springboot-backend/README.md`
- `docs/springboot/API_MAPPING.md`

The API requires authentication for protected routes. Requests from the mobile application use bearer authentication and the device installation header where required.

---

## Security and operational notes

- Enforce organization isolation in backend queries and service methods.
- Enforce role permissions on the server.
- Validate all request data.
- Use parameterized database access through JPA/repositories.
- Keep credentials outside source control.
- Use HTTPS outside local development.
- Avoid logging bearer tokens, passwords, database credentials, or sensitive personal data.
- Do not persist GPS coordinates when they are only needed for proximity validation.
- Keep database backups and test restoration procedures.
- Monitor scheduled archive/retention jobs and failed email deliveries.
- Ensure only one intended scheduler is active for each scheduled responsibility.
- Preserve the Android application ID and signing certificate for compatible app updates.

---

## Known status and future work

The Spring Boot backend is a migration from the earlier Django implementation. The goal is to retain the existing DMS workflows while moving backend ownership to Java and Spring Boot.

Items that require explicit verification before production cutover include:

- Full schema compatibility with the existing PostgreSQL database.
- End-to-end testing of all attendance and role-specific flows on physical devices.
- Production mail configuration and archive delivery.
- Scheduler ownership and timing.
- Production HTTPS, monitoring, backups, and recovery.
- Owner multi-device login behavior, once the planned policy change is implemented and tested.
- Final signed APK compatibility with the existing installed application.

---

## Documentation

Additional technical documentation is maintained in:

```text
docs/springboot/
```

- `API_MAPPING.md` — mapping and reference for API endpoints.
- `DATABASE_MIGRATION_GUIDE.md` — database migration and compatibility guidance.
- `DEPLOYMENT_OCI_DOCKER.md` — Docker and Oracle Cloud deployment guide.

---

## License

Add the license and usage terms applicable to this repository before making the project publicly reusable.
