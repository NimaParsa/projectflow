from celery import shared_task


@shared_task(ignore_result=True)
def send_pending_emails():
    from .services import send_pending
    return send_pending()
