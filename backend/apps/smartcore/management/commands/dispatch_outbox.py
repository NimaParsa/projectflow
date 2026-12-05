from django.core.management.base import BaseCommand

from apps.smartcore.dispatcher import dispatch_pending


class Command(BaseCommand):
    help = "Process pending outbox events once."

    def handle(self, *args, **opts):
        self.stdout.write(f"processed {dispatch_pending()} events")
