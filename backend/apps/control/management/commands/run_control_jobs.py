"""
Cron entry point (every minute): run queued Control Center jobs, re-queue stuck ones and fire
whatever is due (report schedules, daily snapshot, nightly reconciliation, the registers' daily alerts).

    * * * * *  capimax  cd /opt/capimax-brx/backend && .venv/bin/python manage.py run_control_jobs
"""
from django.core.management.base import BaseCommand

from apps.control import jobs


class Command(BaseCommand):
    help = "Run queued Control Center jobs and fire due schedules."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50)

    def handle(self, *args, **opts):
        jobs._load_handlers()
        stuck = jobs.requeue_stuck()
        from apps.control import schedules

        fired = schedules.fire_due()
        ran = jobs.run_pending(limit=opts["limit"])
        from apps.registers.services import daily_if_due

        registers = daily_if_due()   # once a day: renewal / expiry / due alerts and recurring expenses
        self.stdout.write(f"requeued={stuck} scheduled={fired} ran={ran}" + (f" registers={registers}" if registers else ""))
