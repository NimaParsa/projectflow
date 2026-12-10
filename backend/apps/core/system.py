"""Operational checks shared by the `pmis_doctor` command, the deep health check and the System status page (Phase 8)."""
import importlib.util
import os
import shutil
import sys
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.utils import timezone

HEARTBEAT_KEY = "pmis:periodic:last_run"


def record_heartbeat(result=None):
    now = timezone.now()
    try:
        cache.set(HEARTBEAT_KEY, now.isoformat(), None)
    except Exception:
        pass
    try:  # also on disk, so it survives cache clears and is visible across processes
        Path(settings.FILE_STORAGE_ROOT).mkdir(parents=True, exist_ok=True)
        (Path(settings.FILE_STORAGE_ROOT) / ".periodic-heartbeat").write_text(now.isoformat())
    except Exception:
        pass
    return now


def last_heartbeat():
    p = Path(settings.FILE_STORAGE_ROOT) / ".periodic-heartbeat"
    try:
        return p.read_text().strip()
    except OSError:
        return cache.get(HEARTBEAT_KEY)


def _check(name, ok, detail="", level="error"):
    return {"name": name, "ok": bool(ok), "level": "ok" if ok else level, "detail": str(detail)}


def database_checks():
    out = []
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT VERSION()")
            version = cur.fetchone()[0]
            cur.execute("SELECT @@character_set_database, @@collation_database")
            charset, collation = cur.fetchone()
    except Exception as e:
        return [_check("database", False, e)]
    out.append(_check("database connection", True, version))
    is_maria = "mariadb" in version.lower()
    nums = tuple(int(x) for x in version.split("-")[0].split(".")[:2] if x.isdigit())
    out.append(_check("database version (MariaDB >= 10.6 or MySQL >= 8.0)",
                      (is_maria and nums >= (10, 6)) or (not is_maria and nums >= (8, 0)), version))
    out.append(_check("database character set utf8mb4", charset == "utf8mb4", f"{charset} / {collation}"))
    try:
        from django.db.migrations.executor import MigrationExecutor
        ex = MigrationExecutor(connection)
        pending = ex.migration_plan(ex.loader.graph.leaf_nodes())
        out.append(_check("migrations applied", not pending, f"{len(pending)} pending" if pending else "all applied"))
    except Exception as e:
        out.append(_check("migrations applied", False, e))
    return out


def storage_checks():
    out = []
    root = Path(settings.FILE_STORAGE_ROOT)
    try:
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=root, prefix=".write-test-", delete=True) as fh:
            fh.write(b"ok")
        usage = shutil.disk_usage(root)
        out.append(_check("file storage writable", True, f"{root} — free {usage.free // (1024 ** 3)} GB"))
        out.append(_check("file storage free space > 1 GB", usage.free > 1024 ** 3, f"{usage.free // (1024 ** 2)} MB", "warning"))
        static_public = Path(settings.STATIC_ROOT)
        inside_public = "public_html" in str(root.resolve()).split(os.sep)
        out.append(_check("file storage outside public_html", not inside_public, str(root)))
        out.append(_check("static files collected", (static_public / "admin").exists(), str(static_public), "warning"))
    except Exception as e:
        out.append(_check("file storage writable", False, e))
    return out


def config_checks():
    out = []
    key = getattr(settings, "SECRET_KEY", "")
    out.append(_check("secret key set (>= 32 chars, not the dev key)", len(key) >= 32 and not key.startswith("dev-only"), "", "error"))
    out.append(_check("DEBUG off", not settings.DEBUG, f"DEBUG={settings.DEBUG}"))
    hosts = settings.ALLOWED_HOSTS
    out.append(_check("ALLOWED_HOSTS configured", hosts and hosts != ["localhost", "127.0.0.1"], ", ".join(hosts), "warning"))
    dist = getattr(settings, "FRONTEND_DIST", "")
    if dist:
        out.append(_check("frontend build present", (Path(dist) / "index.html").is_file(), dist))
    try:
        cache.set("pmis:doctor", "1", 10)
        out.append(_check("cache", cache.get("pmis:doctor") == "1", settings.CACHES["default"]["BACKEND"].rsplit(".", 1)[-1]))
    except Exception as e:
        out.append(_check("cache", False, e))
    pdf_ok, pdf_detail = pdf_available()
    out.append(_check("PDF engine (WeasyPrint + Pango)", pdf_ok, pdf_detail, "warning"))
    out.append(_check("Python >= 3.10", sys.version_info >= (3, 10), sys.version.split()[0]))
    out.append(_check("MySQL driver", True, "mysqlclient" if importlib.util.find_spec("MySQLdb._mysql") else "PyMySQL"))
    hb = last_heartbeat()
    fresh = False
    if hb:
        try:
            fresh = (timezone.now() - timezone.datetime.fromisoformat(hb)).total_seconds() < 20 * 60
        except ValueError:
            pass
    out.append(_check("periodic jobs ran in the last 20 minutes (cron / Celery beat)", fresh, hb or "never", "warning"))
    email = settings.EMAIL_BACKEND.rsplit(".", 1)[-1]
    out.append(_check("e-mail notifications", True, f"{'on' if settings.NOTIFICATION_EMAIL_ENABLED else 'off'} ({email})"))
    return out


def pdf_available():
    try:
        from weasyprint import HTML
        HTML(string="<p>ok</p>").write_pdf()
        return True, "available"
    except Exception as e:  # pragma: no cover - host dependent
        return False, f"not available: {str(e)[:150]}"


def outbox_stats():
    from apps.smartcore.models import OutboxEvent
    from django.db.models import Count
    return {r["status"]: r["n"] for r in OutboxEvent.objects.values("status").annotate(n=Count("id"))}


def all_checks():
    return database_checks() + storage_checks() + config_checks()
