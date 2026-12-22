"""Dedicated blocking scheduler process for Docker deployments (separate from Gunicorn web workers)."""

import signal
import sys

from apscheduler.schedulers.blocking import BlockingScheduler
from django.core.management.base import BaseCommand

from attendance.services import process_auto_absence, purge_expired_attendance


class Command(BaseCommand):
    help = (
        "Runs the dedicated IST attendance scheduler (23:59 IST auto-absence daily, "
        "00:15 IST monthly archive + retention on day 1). "
        "Do NOT run simultaneously with GitHub Actions cron or ENABLE_IN_PROCESS_SCHEDULER=True."
    )

    def handle(self, *args, **options):
        scheduler = BlockingScheduler(timezone="Asia/Kolkata")
        scheduler.add_job(
            process_auto_absence,
            trigger="cron",
            hour=23,
            minute=59,
            id="dms_docker_auto_absence_2359_ist",
            replace_existing=True,
        )
        scheduler.add_job(
            purge_expired_attendance,
            trigger="cron",
            day=1,
            hour=0,
            minute=15,
            id="dms_docker_retention_monthly_ist",
            replace_existing=True,
        )

        def _shutdown(signum, frame):
            self.stdout.write("Shutting down attendance scheduler...")
            scheduler.shutdown(wait=False)
            sys.exit(0)

        signal.signal(signal.SIGTERM, _shutdown)
        signal.signal(signal.SIGINT, _shutdown)

        self.stdout.write(self.style.SUCCESS("Started DMS dedicated IST attendance scheduler."))
        scheduler.start()
