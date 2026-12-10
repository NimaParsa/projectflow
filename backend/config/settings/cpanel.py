"""Shared hosting with cPanel (Passenger + MariaDB), no Redis, no Celery worker, no root access.

Differences from prod.py:
- Settings are read from backend/.env (cPanel's "Environment variables" page also works).
- MySQL driver: mysqlclient when it could be compiled, otherwise pure-Python PyMySQL (no compiler needed).
- Cache: files on disk (shared by all Passenger processes) instead of Redis.
- Celery tasks run inline; periodic jobs (outbox, SLA, overdue checks, e-mail retries, Final Book queue) run from a cron job:
      */5 * * * * cd ~/pmis/backend && ~/virtualenv/pmis/backend/3.12/bin/python manage.py run_periodic
- The React build is served by Django/WhiteNoise from FRONTEND_DIST (one domain/subdomain for UI + API + admin).
"""
import os
from pathlib import Path

import environ

_BASE = Path(__file__).resolve().parent.parent.parent
_env_file = os.environ.get("PMIS_ENV_FILE", str(_BASE / ".env"))
if os.path.exists(_env_file):
    environ.Env.read_env(_env_file, overwrite=False)

try:  # noqa: SIM105
    import MySQLdb  # noqa: F401  (mysqlclient)
except ImportError:  # pragma: no cover - depends on the host
    import pymysql

    pymysql.install_as_MySQLdb()

from .prod import *  # noqa: E402,F401,F403
from .base import env  # noqa: E402

# Passenger runs behind Apache on the same host; HTTPS is terminated by Apache (AutoSSL / Let's Encrypt).
# Passenger reports the real scheme itself, so no proxy header is trusted unless a front proxy (e.g. nginx/Engintron) is used.
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if env.bool("BEHIND_PROXY", default=False) else None
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=86400)   # raise to 31536000 once HTTPS works everywhere

CACHE_DIR = env("CACHE_DIR", default=str(Path.home() / "pmis_cache"))
CACHES = {"default": {"BACKEND": "django.core.cache.backends.filebased.FileBasedCache", "LOCATION": CACHE_DIR,
                      "OPTIONS": {"MAX_ENTRIES": 5000}}}

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = False
CELERY_BROKER_URL = "memory://"
CELERY_RESULT_BACKEND = "cache+memory://"
IMPORT_SYNC_MAX_ROWS = env.int("IMPORT_SYNC_MAX_ROWS", default=20000)   # no worker: imports run in the request

DB_CONN_MAX_AGE = env.int("DB_CONN_MAX_AGE", default=0)
DATABASES["default"]["CONN_MAX_AGE"] = DB_CONN_MAX_AGE  # noqa: F405 - shared hosts limit connections per user

LOGGING = {  # noqa: F811
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"file": {"class": "logging.handlers.RotatingFileHandler", "filename": env("LOG_FILE", default=str(Path.home() / "pmis_logs" / "app.log")),
                          "maxBytes": 5 * 1024 * 1024, "backupCount": 5, "formatter": "plain", "delay": True}},
    "root": {"handlers": ["file"], "level": env("LOG_LEVEL", default="WARNING")},
}
os.makedirs(os.path.dirname(LOGGING["handlers"]["file"]["filename"]), exist_ok=True)
