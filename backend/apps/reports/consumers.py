from datetime import timedelta

from apps.notifications.consumers import users
from apps.notifications.services import notify
from apps.smartcore.dispatcher import consumer
from apps.smartcore.periodic import job

from .models import FinalBook, FinalBookStatus


@consumer("final_book.ready", name="reports.notify_final_book")
def notify_final_book(ev):
    notify(users([ev.payload.get("created_by_id")]), "final_book.ready", project=ev.project, event=ev, entity_type="final_book",
           entity_id=ev.aggregate_id, link="/reports", params=ev.payload)


@job
def final_book_queue(now):
    """Safety net when no worker picked a job up (e.g. broker down): build queued jobs older than 5 minutes."""
    from .final_book import build
    n = 0
    for fb in FinalBook.objects.filter(status=FinalBookStatus.QUEUED, created_at__lt=now - timedelta(minutes=5))[:3]:
        try:
            build(fb.id)
        except Exception:
            pass
        n += 1
    return n
