from celery import shared_task


@shared_task(ignore_result=True)
def build_final_book(job_id):
    from .final_book import build
    build(job_id)
