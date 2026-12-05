from django.db.models import Count, Q

from apps.projects.policy import has_permission, visible_company_ids

from .models import EDITABLE_STATUSES, Transmittal


def transmittals_for(user, project):
    """Transmittals of the project the user may see.

    Members of restricted companies (vendors, subcontractors, suppliers) see transmittals their company sends, and those it
    receives (as recipient or copy) once they have been issued; drafts of other companies stay hidden."""
    qs = (Transmittal.objects.filter(project=project)
          .select_related("sender_company", "recipient_company", "sender_user", "recipient_user", "purpose", "discipline", "received_by", "created_by")
          .annotate(item_count=Count("items", distinct=True)))
    if user.is_superuser or has_permission(user, project.id, "project.manage"):
        return qs
    visible = visible_company_ids(user, project.id)
    if visible is None:
        return qs
    issued = ~Q(status__in=EDITABLE_STATUSES) & ~Q(status="cancelled", sent_at__isnull=True)
    ids = Transmittal.objects.filter(project=project).filter(
        Q(sender_company_id__in=visible) | (issued & (Q(recipient_company_id__in=visible) | Q(copies__company_id__in=visible)))).values("id")
    return qs.filter(id__in=ids)


def received_revision_ids(user, project):
    """Revisions a restricted-company user received by transmittal (issued, company is recipient or copy).

    Returns None when the user is not restricted (they already see every document of the project)."""
    from .models import TransmittalItem

    if user.is_superuser or has_permission(user, project.id, "project.manage"):
        return None
    visible = visible_company_ids(user, project.id)
    if visible is None:
        return None
    issued = ~Q(transmittal__status__in=EDITABLE_STATUSES) & ~Q(transmittal__status="cancelled", transmittal__sent_at__isnull=True)
    return TransmittalItem.objects.filter(transmittal__project=project).filter(
        issued & (Q(transmittal__recipient_company_id__in=visible) | Q(transmittal__copies__company_id__in=visible))
    ).values("document_revision_id")
