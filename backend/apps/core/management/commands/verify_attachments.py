import hashlib

from django.core.management.base import BaseCommand

from apps.engineering import storage
from apps.engineering.models import Attachment


class Command(BaseCommand):
    help = "Verify that every stored attachment exists and matches its SHA-256 checksum."

    def handle(self, *args, **o):
        ok = missing = bad = 0
        for a in Attachment.all_objects.all().iterator(chunk_size=500):
            try:
                h = hashlib.sha256()
                with storage.storage().open(a.storage_key, "rb") as fh:
                    for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                        h.update(chunk)
            except FileNotFoundError:
                missing += 1
                self.stdout.write(self.style.ERROR(f"MISSING {a.id} {a.original_filename}"))
                continue
            if a.checksum and h.hexdigest() != a.checksum:
                bad += 1
                self.stdout.write(self.style.ERROR(f"CHECKSUM {a.id} {a.original_filename}"))
            else:
                ok += 1
        self.stdout.write(f"ok={ok} missing={missing} checksum_mismatch={bad}")
        if missing or bad:
            raise SystemExit(1)
