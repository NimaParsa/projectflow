from django.core.management.base import BaseCommand

from apps.core.system import all_checks, outbox_stats


class Command(BaseCommand):
    help = "Check that this installation is configured correctly (database, charset, migrations, storage, secret key, PDF, cron...)."

    def handle(self, *args, **opts):
        bad = 0
        for c in all_checks():
            mark = {"ok": self.style.SUCCESS("OK  "), "warning": self.style.WARNING("WARN"), "error": self.style.ERROR("FAIL")}[c["level"]]
            self.stdout.write(f"[{mark}] {c['name']}: {c['detail']}")
            bad += c["level"] == "error"
        try:
            self.stdout.write(f"Outbox events: {outbox_stats()}")
        except Exception:
            pass
        if bad:
            self.stdout.write(self.style.ERROR(f"{bad} problem(s) must be fixed."))
            raise SystemExit(1)
        self.stdout.write(self.style.SUCCESS("Everything required is in place."))
