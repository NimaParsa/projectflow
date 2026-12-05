from apps.audit import service as audit
from apps.core.exceptions import DomainError

from . import exchange, storage
from .models import ImportJob


def read_job_table(job):
    f = storage.storage().open(job.storage_key, "rb")
    try:
        return exchange.load_table(f, job.original_filename, job.sheet or None)
    finally:
        f.close()


def run_job(job_id, actor, request=None):
    job = ImportJob.objects.select_related("project").get(pk=job_id)
    job.status = "running"
    job.save(update_fields=["status", "updated_at"])
    try:
        summary, errors, ok = exchange.execute(job.project, read_job_table(job), job.mapping, job.mode, actor, request,
                                               create_missing=bool(job.summary.get("create_missing")))
    except DomainError as e:
        job.status, job.errors, job.summary = "failed", [{"row": None, "field": "", "message": e.message}], {**job.summary, "failed": e.message}
        job.save()
        audit.record(action="import.failed", entity_type="import_job", entity_id=job.id, actor=actor, project=job.project, request=request,
                     metadata={"message": e.message})
        return job
    job.summary, job.errors = summary, errors
    job.status = "completed" if ok else "failed"
    job.save()
    audit.record(action="import.completed" if ok else "import.failed", entity_type="import_job", entity_id=job.id, actor=actor,
                 project=job.project, request=request, metadata={**summary, "file": job.original_filename, "mode": job.mode})
    return job
