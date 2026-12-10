"""TQ notifications (assigned / answered / clarification / closed / overdue) and the periodic overdue check."""
from django.utils import timezone

from apps.notifications.consumers import holders, users
from apps.notifications.services import notify
from apps.smartcore.dispatcher import consumer
from apps.smartcore.events import publish
from apps.smartcore.periodic import job

from .models import TechnicalQuery
from .services import overdue_q


def _assignees(ev):
    p = ev.payload
    if p.get("assigned_to_user_id"):
        return users([p["assigned_to_user_id"]])
    if p.get("assigned_to_company_id"):
        return holders(ev.project_id, "tq.respond", [p["assigned_to_company_id"]])
    return holders(ev.project_id, "tq.close")


def _not_actor(rec, ev):
    return [u for u in rec if str(u.id) != str(ev.actor_id)]


def _send(rec, ntype, ev):
    notify(_not_actor(rec, ev), ntype, project=ev.project, event=ev, entity_type="technical_query", entity_id=ev.aggregate_id,
           link=f"/tq/{ev.aggregate_id}", params=ev.payload)


@consumer("tq.submitted", name="tq.notify_submitted")
def notify_submitted(ev):
    if not ev.payload.get("assigned_to_company_id") and not ev.payload.get("assigned_to_user_id"):
        _send(holders(ev.project_id, "tq.close"), "tq.submitted", ev)     # coordinators must assign it


@consumer("tq.assigned", name="tq.notify_assigned")
def notify_assigned(ev):
    _send(_assignees(ev), "tq.assigned", ev)


@consumer("tq.clarification_requested", "tq.reopened", name="tq.notify_back_to_assignee")
def notify_back(ev):
    _send(_assignees(ev), ev.event_type, ev)


@consumer("tq.answered", name="tq.notify_answered")
def notify_answered(ev):
    rec = users([ev.payload.get("created_by_id")]) + holders(ev.project_id, "tq.close")
    _send(rec, "tq.answered", ev)


@consumer("tq.closed", name="tq.notify_closed")
def notify_closed(ev):
    _send(users([ev.payload.get("created_by_id"), ev.payload.get("assigned_to_user_id")]), "tq.closed", ev)


@consumer("tq.overdue", name="tq.notify_overdue")
def notify_overdue(ev):
    rec = _assignees(ev) + holders(ev.project_id, "tq.close")
    seen, out = set(), []
    for u in rec:
        if u.id not in seen:
            seen.add(u.id)
            out.append(u)
    notify(out, "tq.overdue", project=ev.project, event=ev, entity_type="technical_query", entity_id=ev.aggregate_id,
           link=f"/tq/{ev.aggregate_id}", params=ev.payload)


@job
def tq_overdue(now):
    today = timezone.localdate(now)
    n = 0
    for tq in TechnicalQuery.objects.filter(overdue_q(today), overdue_notified_at__isnull=True).select_related("project"):
        publish("tq.overdue", project=tq.project, aggregate_type="technical_query", aggregate_id=tq.id, payload={
            "number": tq.tq_number, "subject": tq.subject[:200], "due": str(tq.response_due_date), "status": tq.status,
            "assigned_to_user_id": str(tq.assigned_to_user_id or ""), "assigned_to_company_id": str(tq.assigned_to_company_id or "")})
        TechnicalQuery.objects.filter(pk=tq.pk).update(overdue_notified_at=now)
        n += 1
    return n
