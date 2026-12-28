# DMS – Setup, Deployment & Signed APK Build Guide

## 1. Local Backend Setup (Django + PostgreSQL)

1. Install PostgreSQL 16 and create the database/user (replace the placeholder password with a strong secret matching `backend/.env`):
   ```sql
   CREATE DATABASE dms_db;
   CREATE USER dms_user WITH PASSWORD 'replace-with-strong-password';
   GRANT ALL PRIVILEGES ON DATABASE dms_db TO dms_user;
   ```
2. Configure environment variables in `backend/.env` (copy from `backend/.env.example`):
   ```bash
   cd backend
   cp .env.example .env
   ```
3. Activate virtual environment and run migrations:
   ```bash
   python -m venv .venv
   # Windows: .venv\Scripts\activate
   # Linux/macOS: source .venv/bin/activate
   pip install -r requirements.txt
   python manage.py migrate
   ```
4. Seed an initial Organization and Owner account:
   ```bash
   python manage.py seed_demo_org
   ```
   This command runs interactively and prompts for:
   - Organization name
   - Owner name
   - Owner mobile number
   - Owner password and confirmation
   - Optional organization latitude and longitude
5. Start the development server:
   ```bash
   python manage.py runserver 0.0.0.0:8000
   ```
6. Optional: Run the 11:59 PM IST automatic absence job or monthly retention job manually:
   ```bash
   python manage.py process_auto_absence
   python manage.py purge_attendance_retention
   ```

---

## 2. Backend Deployment

### Option A: Render (`deploy/render.yaml`)
1. Push the repository to GitHub.
2. In Render Dashboard, choose **New + -> Blueprint** and select `deploy/render.yaml`.
3. Render automatically provisions:
   - `dms-postgres` (PostgreSQL database)
   - `dms-backend` (Django + Gunicorn web service)
   - `dms-auto-absence-ist` (Cron job running `python manage.py process_auto_absence` at `23:59` IST / `18:29` UTC)
4. From the backend directory in Render Shell, run the interactive setup command required to create the initial organization and Owner account:
   ```bash
   python manage.py seed_demo_org
   ```

### Option B: Docker Compose (`deploy/docker-compose.yml`)
```bash
cd deploy
docker compose up --build -d
docker compose exec backend python manage.py seed_demo_org
```
Note: `docker compose exec backend python manage.py seed_demo_org` is an interactive command and requires an available terminal with the Docker Compose `backend` service running.

---

## 3. Local Flutter Development & Signed Android APK Build

> Note: Ensure Flutter SDK (3.24+ / 3.27+) and Android SDK (API 35) are installed.

1. Generate your Android release keystore (using JDK `keytool`):
   ```bash
   keytool -genkey -v -keystore mobile/android/app/dms-release-keystore.jks \
     -alias dms_release -keyalg RSA -keysize 2048 -validity 10000
   ```
2. Create `mobile/android/key.properties` from `mobile/android/key.properties.example`:
   ```properties
   storePassword=YOUR_STORE_PASSWORD
   keyPassword=YOUR_KEY_PASSWORD
   keyAlias=dms_release
   storeFile=dms-release-keystore.jks
   ```
3. Build the signed release APK connected to your deployed backend:
   ```bash
   cd mobile
   flutter pub get
   flutter build apk --release --dart-define=DMS_API_BASE_URL=https://your-dms-backend.onrender.com/api/v1
   ```
   Output APK: `mobile/build/app/outputs/flutter-apk/app-release.apk`

---

## 4. Automated GitHub Actions Signed APK Build

The workflow in `.github/workflows/ci-and-apk.yml` automatically:
1. Runs Django migrations and the full backend test suite against PostgreSQL 16.
2. Runs `flutter analyze` and `flutter test`.
3. Builds and signs `app-release.apk` (using GitHub Secrets `DMS_KEYSTORE_BASE64`, `DMS_KEYSTORE_PASSWORD`, `DMS_KEY_ALIAS`, `DMS_KEY_PASSWORD` when configured) and uploads `dms-signed-release-apk` as a downloadable build artifact.
