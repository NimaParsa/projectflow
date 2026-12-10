from django.db.models import Q

from apps.projects.policy import has_permission, visible_company_ids

from .models import TechnicalQuery

VIEW_PERMS = ("tq.create", "tq.respond", "tq.close", "report.view")


def can_view_tqs(user, project):
    return any(has_permission(user, project.id, p) for p in VIEW_PERMS)


def tqs_for(user, project):
    """TQs this user may see. Restricted companies (vendor/supplier/subcontractor) only see TQs raised by or assigned to their company."""
    qs = TechnicalQuery.objects.filter(project=project).select_related(
        "discipline", "package", "purchase_package", "raised_by_company", "assigned_to_company", "assigned_to_user", "created_by")
    if not can_view_tqs(user, project):
        return qs.none()
    visible = visible_company_ids(user, project.id)
    if visible is not None:
        qs = qs.filter(Q(raised_by_company_id__in=visible) | Q(assigned_to_company_id__in=visible))
    return qs
