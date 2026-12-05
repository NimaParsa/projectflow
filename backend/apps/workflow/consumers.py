"""Workflow events -> notifications; SLA sweep as a periodic job."""
from apps.notifications.services import notify
from apps.smartcore.dispatcher import consumer
from apps.smartcore.periodic import job

from . import services
from .adapters import get_adapter
from .models import WorkflowInstance, WorkflowTask
from .settings_store import results


def _params(ev, task=None):
    p = dict(ev.payload)
    due = p.get("due") or ""
    p["due"] = due[:10]
    return p


@consumer("workflow.task.created", "workflow.task.reminder", "workflow.task.overdue", name="workflow.notify_assignees")
def notify_assignees(ev):
    task = WorkflowTask.objects.select_related("assigned_user").filter(pk=ev.payload.get("task_id"), status="open").first()
    if task is None:
        return
    ntype = {"workflow.task.created": "workflow.task.assigned"}.get(ev.event_type, ev.event_type)
    notify(services.task_recipients(task), ntype, project=ev.project, event=ev, entity_type="workflow_task", entity_id=task.id,
           link=ev.payload.get("link") or "/tasks", params=_params(ev))


@consumer("workflow.task.escalated", name="workflow.notify_escalation")
def notify_escalation(ev):
    task = WorkflowTask.objects.select_related("instance").filter(pk=ev.payload.get("task_id")).first()
    if task is None:
        return
    inst = task.instance
    adapter = get_adapter(inst.entity_type)
    entity = adapter.get(inst.project, inst.entity_id)
    rec = services.spec_recipients(inst.project, ev.payload.get("escalate_to") or {}, entity, adapter, inst)
    notify(rec, "workflow.task.escalated", project=ev.project, event=ev, entity_type="workflow_task", entity_id=task.id,
           link=adapter.link(entity) if entity else "/tasks", params=_params(ev))


@consumer("workflow.instance.completed", name="workflow.notify_starter")
def notify_starter(ev):
    inst = WorkflowInstance.objects.select_related("started_by", "project").filter(pk=ev.aggregate_id).first()
    if inst is None or inst.started_by is None:
        return
    res = results(inst.project).get(ev.payload.get("outcome"), {})
    lang = getattr(inst.started_by, "preferred_language", "fa")
    label = (res.get("name_fa") if lang == "fa" else None) or res.get("name") or ev.payload.get("outcome")
    notify([inst.started_by], "workflow.completed", project=inst.project, event=ev, entity_type=inst.entity_type, entity_id=inst.entity_id,
           link=ev.payload.get("link", ""), params={**ev.payload, "result": label})


@job
def workflow_sla(now):
    return services.sla_sweep(now)
