"""Backup of database + uploaded files into one zip (Phase 8).

    python manage.py backup_data [--dir ~/pmis_backups] [--keep 14]

The database is dumped with `mysqldump` when it is available (cPanel has it), otherwise with Django's dumpdata (JSON).
Restore: see docs/guides (mysql < database.sql  or  manage.py loaddata database.json; then unzip files/ into FILE_STORAGE_ROOT)."""
import datetime
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create a zip backup of the database and the uploaded files; keep the newest N backups."

    def add_arguments(self, parser):
        parser.add_argument("--dir", default=os.environ.get("BACKUP_DIR", str(Path.home() / "pmis_backups")))
        parser.add_argument("--keep", type=int, default=int(os.environ.get("BACKUP_KEEP", "14")))
        parser.add_argument("--no-files", action="store_true", help="Database only")

    def _mysqldump(self, target):
        exe = shutil.which("mysqldump") or shutil.which("mariadb-dump")
        if not exe:
            return False
        db = settings.DATABASES["default"]
        with tempfile.NamedTemporaryFile("w", suffix=".cnf", delete=False) as cnf:
            cnf.write(f"[client]\nuser={db['USER']}\npassword={db['PASSWORD']}\nhost={db.get('HOST') or 'localhost'}\n")
            if db.get("PORT"):
                cnf.write(f"port={db['PORT']}\n")
        try:
            with open(target, "wb") as out:
                r = subprocess.run([exe, f"--defaults-extra-file={cnf.name}", "--single-transaction", "--routines", "--default-character-set=utf8mb4",
                                    "--no-tablespaces", db["NAME"]], stdout=out, stderr=subprocess.PIPE, timeout=3600)
            if r.returncode != 0:
                self.stderr.write(f"mysqldump failed ({r.stderr.decode(errors='ignore')[:300]}); falling back to dumpdata.")
                return False
            return True
        finally:
            os.unlink(cnf.name)

    def handle(self, *args, **o):
        out_dir = Path(os.path.expanduser(o["dir"]))
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        target = out_dir / f"pmis-backup-{stamp}.zip"
        with tempfile.TemporaryDirectory() as tmp:
            sql = Path(tmp) / "database.sql"
            if self._mysqldump(sql):
                db_file = sql
            else:
                db_file = Path(tmp) / "database.json"
                with open(db_file, "w", encoding="utf-8") as fh:
                    call_command("dumpdata", "--natural-foreign", "--natural-primary", "--exclude=contenttypes", "--exclude=auth.permission",
                                 "--exclude=sessions", "--exclude=token_blacklist", stdout=fh)
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
                z.write(db_file, db_file.name)
                n = 0
                if not o["no_files"]:
                    root = Path(settings.FILE_STORAGE_ROOT)
                    for p in root.rglob("*"):
                        if p.is_file() and not p.name.startswith(".write-test-"):
                            z.write(p, f"files/{p.relative_to(root).as_posix()}")
                            n += 1
                z.writestr("README.txt", f"ProjectFlow backup {stamp}\nDatabase: {db_file.name}\nFiles: {n} (restore into FILE_STORAGE_ROOT)\n")
        if target.stat().st_size == 0:
            raise CommandError("Backup is empty.")
        backups = sorted(out_dir.glob("pmis-backup-*.zip"))
        for old in backups[:-o["keep"]] if o["keep"] > 0 else []:
            old.unlink()
        self.stdout.write(self.style.SUCCESS(f"Backup written: {target} ({target.stat().st_size // 1024} KB)"))
