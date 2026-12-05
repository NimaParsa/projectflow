from celery import shared_task


@shared_task(ignore_result=True)
def dispatch_outbox():
    from .dispatcher import dispatch_pending
    return dispatch_pending()


@shared_task(ignore_result=True)
def run_periodic():
    """Every few minutes (Celery beat, or `manage.py run_periodic` from a scheduler): outbox, SLA timers, overdue checks, e-mail retries."""
    from .periodic import run_all
    return run_all()
