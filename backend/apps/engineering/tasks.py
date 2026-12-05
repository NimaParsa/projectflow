from celery import shared_task


@shared_task
def run_import_job(job_id, actor_id):
    """Background execution of a validated import job (used above the synchronous row threshold)."""
    from django.contrib.auth import get_user_model

    from .import_runner import run_job

    run_job(job_id, get_user_model().objects.get(pk=actor_id), request=None)
