"""Event -> notification rules (Blueprint 15.3 / 21.3). Recipients are resolved from current data when the event is processed."""
from django.contrib.auth import get_user_model

from apps.projects.models import ProjectMembership
from apps.smartcore.dispatcher import consumer
from apps.smartcore.periodic import job

from .services import notify, send_pending

User = get_user_model()


def holders(project_id, permission, company_ids=None):
    """Active users holding `permission` in the project (optionally only members of these companies)."""
    qs = ProjectMembership.objects.effective().filter(project_id=project_id, role__role_permissions__permission__code=permission)
    if company_ids is not None:
        qs = qs.filter(company_id__in=company_ids)
    return list(User.objects.filter(id__in=qs.values("user_id"), is_active=True))


def users(ids):
    return list(User.objects.filter(id__in=[i for i in ids if i], is_active=True))


@consumer("transmittal.sent", name="notifications.transmittal_sent")
def transmittal_sent(ev):
    p = ev.payload
    if p.get("recipient_user_id"):
        rec = users([p["recipient_user_id"]])
    else:
        rec = holders(ev.project_id, "transmittal.receive", [p.get("recipient_company_id")])
    rec += holders(ev.project_id, "transmittal.receive", p.get("copy_company_ids") or []) if p.get("copy_company_ids") else []
    notify(rec, "transmittal.sent", project=ev.project, event=ev, entity_type="transmittal", entity_id=ev.aggregate_id,
           link=f"/transmittals/{ev.aggregate_id}", params=p)


@consumer("comment.created", name="notifications.comment_created")
def comment_created(ev):
    p = ev.payload
    company = p.get("responsible_company_id")
    if not company:
        return
    notify(holders(ev.project_id, "comment.reply", [company]), "comment.created", project=ev.project, event=ev, entity_type="document",
           entity_id=p.get("document_id"), link=f"/mdr/{p.get('document_id')}", params=p)


@consumer("comment.responded", name="notifications.comment_responded")
def comment_responded(ev):
    p = ev.payload
    notify(users([p.get("author_id")]), "comment.responded", project=ev.project, event=ev, entity_type="document",
           entity_id=p.get("document_id"), link=f"/mdr/{p.get('document_id')}", params=p)


@job
def email_retry(now):
    return send_pending()
