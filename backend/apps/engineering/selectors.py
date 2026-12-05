from django.db.models import Q
from django.utils import timezone

from apps.projects.policy import visible_company_ids

from .models import Attachment, Document, DocumentRevision


def documents_for(user, project):
    """Live documents of the project that this user may see (restricted company types only see their own companies' documents)."""
    qs = Document.objects.filter(project=project).select_related(
        "discipline", "document_type", "package", "originator_company", "responsible_company", "current_status", "current_revision")
    visible = visible_company_ids(user, project.id)
    if visible is not None:
        qs = qs.filter(Q(originator_company_id__in=visible) | Q(responsible_company_id__in=visible))
    return qs


def revisions_for(user, project):
    docs = documents_for(user, project).values("id")
    return DocumentRevision.objects.filter(document_id__in=docs).select_related("document", "issue_status", "review_status", "created_by")


def attachments_for(user, project, include_transmitted=False):
    """Attachments of visible documents. With include_transmitted (read-only use: download), restricted companies also get the files of
    revisions that were sent to them by an issued transmittal (recipient or copy), even if the document belongs to another company."""
    docs = documents_for(user, project).values("id")
    cond = Q(document_revision__document_id__in=docs)
    if include_transmitted:
        from apps.transmittals.selectors import received_revision_ids

        received = received_revision_ids(user, project)
        if received is not None:
            cond |= Q(document_revision_id__in=received)
    return Attachment.objects.filter(project=project).filter(cond).select_related("uploaded_by", "document_revision")


def overdue_q(today=None):
    """Overdue = not completed (no actual date), still active, not in a terminal status and the forecast (or planned) date has passed."""
    today = today or timezone.localdate()
    return (Q(actual_date__isnull=True, lifecycle_status="active")
            & (Q(forecast_date__lt=today) | Q(forecast_date__isnull=True, planned_date__lt=today))
            & ~Q(current_status__is_terminal=True))
