"""Publishing domain events. Application services call `publish()` inside their transaction (never from Django signals).

Event envelope: id, event_type, project_id, aggregate_type/id, created_at, payload, schema_version. Payloads carry ids and short
labels only (no file contents, passwords or other confidential data)."""
import logging
import threading

from django.conf import settings
from django.db import transaction

from .models import OutboxEvent

log = logging.getLogger(__name__)
_state = threading.local()


def publish(event_type, *, project=None, aggregate_type, aggregate_id=None, payload=None, actor=None):
    ev = OutboxEvent.objects.create(
        project=project, event_type=event_type, aggregate_type=aggregate_type, aggregate_id=aggregate_id,
        payload=payload or {}, actor_id=getattr(actor, "id", None) if actor is not None and getattr(actor, "is_authenticated", False) else None)
    if getattr(settings, "OUTBOX_DISPATCH_ON_COMMIT", True) and not getattr(_state, "dispatching", False):
        transaction.on_commit(_kick)
    return ev


def _kick():
    """Ask a worker to process the outbox now. The periodic dispatcher picks the events up anyway if this fails."""
    try:
        from .tasks import dispatch_outbox
        dispatch_outbox.delay()
    except Exception:  # broker down: events stay pending and are retried by the periodic task
        log.warning("Could not enqueue outbox dispatch; the periodic dispatcher will process the events.", exc_info=True)
