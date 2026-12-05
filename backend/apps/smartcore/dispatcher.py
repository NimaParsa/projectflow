"""Outbox dispatcher: locks a batch of due events (SELECT ... FOR UPDATE SKIP LOCKED, MariaDB 10.6+), runs every registered
consumer once per event (idempotent through ConsumerReceipt) and retries failures with back-off until they are marked dead."""
import logging
import traceback
from collections import defaultdict
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import events
from .models import ConsumerReceipt, EventStatus, OutboxEvent

log = logging.getLogger(__name__)
_CONSUMERS = defaultdict(list)   # event_type ("*" = every event) -> [(name, fn)]
_LOADED = False


def consumer(*event_types, name=None):
    """Register `fn(event)` for the given event types. Consumers must be idempotent on their own data too."""
    def deco(fn):
        cname = name or f"{fn.__module__}.{fn.__name__}"
        for et in event_types:
            if cname not in [n for n, _ in _CONSUMERS[et]]:
                _CONSUMERS[et].append((cname, fn))
        return fn
    return deco


def _load():
    """Import every app's `consumers` module once (registration happens at import time)."""
    global _LOADED
    if _LOADED:
        return
    from importlib import import_module

    from django.apps import apps
    for cfg in apps.get_app_configs():
        if cfg.name.startswith("apps."):
            try:
                import_module(f"{cfg.name}.consumers")
            except ModuleNotFoundError as e:
                if e.name != f"{cfg.name}.consumers":
                    raise
    _LOADED = True


def consumers_for(event_type):
    _load()
    return [*_CONSUMERS.get(event_type, []), *_CONSUMERS.get("*", [])]


def max_retries():
    return getattr(settings, "OUTBOX_MAX_RETRIES", 5)


def _process(ev):
    done = set(ConsumerReceipt.objects.filter(event=ev).values_list("consumer", flat=True))
    failed = None
    for cname, fn in consumers_for(ev.event_type):
        if cname in done:
            continue
        try:
            with transaction.atomic():   # savepoint: a failing consumer rolls back only its own work
                fn(ev)
                ConsumerReceipt.objects.create(event=ev, consumer=cname)
        except Exception:
            failed = f"{cname}: {traceback.format_exc(limit=5)}"
            log.exception("Outbox consumer %s failed for event %s", cname, ev.id)
    now = timezone.now()
    if failed is None:
        ev.status, ev.processed_at, ev.last_error = EventStatus.PROCESSED, now, ""
    else:
        ev.retry_count += 1
        ev.last_error = failed[-4000:]
        if ev.retry_count >= max_retries():
            ev.status = EventStatus.DEAD
        else:
            ev.status = EventStatus.FAILED
            ev.available_at = now + timedelta(seconds=min(3600, 30 * 2 ** (ev.retry_count - 1)))
    ev.save(update_fields=["status", "processed_at", "last_error", "retry_count", "available_at"])


def dispatch_pending(batch_size=100, max_batches=50):
    """Process due events. Returns the number of events handled. Safe to run in several workers at once."""
    handled = 0
    events._state.dispatching = True
    try:
        for _ in range(max_batches):
            with transaction.atomic():
                qs = (OutboxEvent.objects.select_for_update(skip_locked=True)
                      .filter(status__in=[EventStatus.PENDING, EventStatus.FAILED], available_at__lte=timezone.now())
                      .order_by("created_at")[:batch_size])
                batch = list(qs)
                if not batch:
                    break
                for ev in batch:
                    _process(ev)
                handled += len(batch)
    finally:
        events._state.dispatching = False
    return handled


@transaction.atomic
def retry_event(ev):
    """Manual retry of a dead/failed event (keeps receipts: consumers that already succeeded are not repeated)."""
    ev.status, ev.available_at, ev.retry_count = EventStatus.PENDING, timezone.now(), 0
    ev.save(update_fields=["status", "available_at", "retry_count"])
    return ev
