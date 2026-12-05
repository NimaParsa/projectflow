import time

from django.core.management.base import BaseCommand

from apps.smartcore.periodic import run_all


class Command(BaseCommand):
    help = ("Run the periodic jobs (outbox, workflow SLA reminders/escalations, procurement overdue checks, e-mail retries). "
            "Use --loop on hosts without Celery beat (e.g. the Windows server) or schedule it every 5 minutes.")

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true")
        parser.add_argument("--interval", type=int, default=300)

    def handle(self, *args, **opts):
        while True:
            self.stdout.write(str(run_all()))
            if not opts["loop"]:
                break
            time.sleep(opts["interval"])
