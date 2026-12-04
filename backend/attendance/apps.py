import os
import sys
from django.apps import AppConfig


class AttendanceConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "attendance"

    def ready(self):
        # Start in-process 11:59 PM IST scheduler only when explicitly enabled and not running management/test commands
        if os.environ.get("ENABLE_IN_PROCESS_SCHEDULER", "False").lower() not in ("1", "true", "yes"):
            return
        if any(
            arg in sys.argv
            for arg in (
                "makemigrations",
                "migrate",
                "test",
                "collectstatic",
                "process_auto_absence",
                "purge_attendance_retention",
            )
        ):
            return
        # Prevent duplicate schedulers under Django runserver autoreload
        if "runserver" in sys.argv and os.environ.get("RUN_MAIN") != "true":
            return

        from apscheduler.schedulers.background import BackgroundScheduler
        from attendance.services import process_auto_absence, purge_expired_attendance

        scheduler = BackgroundScheduler(timezone="Asia/Kolkata")
        scheduler.add_job(
            process_auto_absence,
            trigger="cron",
            hour=23,
            minute=59,
            id="dms_auto_absence_2359_ist",
            replace_existing=True,
        )
        scheduler.add_job(
            purge_expired_attendance,
            trigger="cron",
            day=1,
            hour=0,
            minute=5,
            id="dms_attendance_retention_monthly_ist",
            replace_existing=True,
        )
        scheduler.start()
