"""Periodic jobs. Other apps register a callable here; `run_all()` runs them and then flushes the outbox."""
import logging

from django.utils import timezone

log = logging.getLogger(__name__)
_JOBS = []


def job(fn):
    if fn not in _JOBS:
        _JOBS.append(fn)
    return fn


def run_all(now=None):
    from .dispatcher import _load, dispatch_pending
    _load()   # importing consumers modules also imports the apps' periodic jobs
    now = now or timezone.now()
    out = {}
    for fn in _JOBS:
        try:
            out[f"{fn.__module__}.{fn.__name__}"] = fn(now)
        except Exception:
            log.exception("Periodic job %s failed", fn.__name__)
            out[f"{fn.__module__}.{fn.__name__}"] = "error"
    out["outbox"] = dispatch_pending()
    from apps.core.system import record_heartbeat
    record_heartbeat(out)
    return out
