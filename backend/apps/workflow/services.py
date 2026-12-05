"""Workflow engine (application services). Every write: one transaction, an append-only action log, an audit record and outbox
events (notifications and other side effects are consumers of those events)."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit import service as audit
from apps.core.exceptions import DomainError
from apps.organizations.models import Company
from apps.projects import policy
from apps.projects.models import ProjectCompany, ProjectMembership, Role
from apps.smartcore.events import publish

from . import schema
from .adapters import get_adapter
from .defaults import DONE, TEMPLATES
from .models import (DefinitionStatus, InstanceStatus, TaskStatus, WorkflowActionLog, WorkflowDefinition, WorkflowInstance,
                     WorkflowTask)
from .settings_store import get_settings, results

User = get_user_model()
MAX_HOPS = 50


def conflict(msg, code):
    return DomainError(msg, code=code, status_code=409)


# ================================================================== definitions
def _lookups(project):
    from apps.engineering.models import DocumentStatus
    roles = set(Role.objects.filter(Q(project__isnull=True) | Q(project=project)).values_list("code", flat=True))
    companies = {c.lower() for c in ProjectCompany.objects.filter(project=project, is_active=True).values_list("company__company_code", flat=True)}
    users = set(ProjectMembership.objects.effective().filter(project=project).values_list("user__username", flat=True))
    statuses = set(DocumentStatus.objects.filter(project=project, is_active=True).values_list("code", flat=True))
    return dict(roles=roles, companies=companies, users=users, status_codes=statuses)


def validate_definition(project, definition, strict=True):
    """strict: also check that roles/users/companies/statuses exist (done on activation)."""
    kw = _lookups(project) if strict else {}
    return schema.validate(definition, result_codes=list(results(project)), **kw)


def _def_audit(action, d, actor, request, **kw):
    audit.record(action=action, entity_type="workflow_definition", entity_id=d.id, actor=actor, project=d.project, request=request,
                 new={"key": d.key, "version": d.version, "status": d.status, **kw})


@transaction.atomic
def create_definition(*, actor, project, data, request=None):
    errs = validate_definition(project, data.get("definition") or {}, strict=False)
    if errs:
        raise DomainError("The workflow definition is not valid.", details={"definition": errs}, code="INVALID_WORKFLOW")
    if WorkflowDefinition.objects.filter(project=project, key=data["key"]).exists():
        raise DomainError("A workflow with this key exists; create a new version of it instead.", details={"key": ["Already used."]})
    types = data.pop("document_types", [])
    _check_types(project, types)
    d = WorkflowDefinition.objects.create(project=project, created_by=actor, version=1, status=DefinitionStatus.DRAFT, **data)
    d.document_types.set(types)
    _def_audit("workflow.definition.created", d, actor, request)
    return d


def _check_types(project, types):
    if any(t.project_id != project.id for t in types):
        raise DomainError("Invalid document type.", details={"document_types": ["Document type belongs to another project."]})


@transaction.atomic
def update_definition(*, actor, definition, data, request=None):
    if definition.status != DefinitionStatus.DRAFT:
        raise conflict("Only draft versions can be edited; create a new version.", "WORKFLOW_NOT_DRAFT")
    if "definition" in data:
        errs = validate_definition(definition.project, data["definition"], strict=False)
        if errs:
            raise DomainError("The workflow definition is not valid.", details={"definition": errs}, code="INVALID_WORKFLOW")
    types = data.pop("document_types", None)
    data.pop("key", None)
    for k, v in data.items():
        setattr(definition, k, v)
    definition.save()
    if types is not None:
        _check_types(definition.project, types)
        definition.document_types.set(types)
    _def_audit("workflow.definition.updated", definition, actor, request)
    return definition


@transaction.atomic
def new_version(*, actor, definition, request=None):
    if WorkflowDefinition.objects.filter(project=definition.project, key=definition.key, status=DefinitionStatus.DRAFT).exists():
        raise conflict("A draft version of this workflow already exists.", "DRAFT_EXISTS")
    last = WorkflowDefinition.objects.filter(project=definition.project, key=definition.key).order_by("-version").first()
    d = WorkflowDefinition.objects.create(
        project=definition.project, key=definition.key, name=definition.name, description=definition.description,
        entity_type=definition.entity_type, auto_start=definition.auto_start, version=last.version + 1, definition=definition.definition,
        status=DefinitionStatus.DRAFT, created_by=actor)
    d.document_types.set(definition.document_types.all())
    _def_audit("workflow.definition.version_created", d, actor, request, from_version=definition.version)
    return d


@transaction.atomic
def activate(*, actor, definition, request=None):
    if definition.status == DefinitionStatus.ACTIVE:
        raise conflict("This version is already active.", "ALREADY_ACTIVE")
    project = definition.project
    errs = validate_definition(project, definition.definition, strict=True)
    if errs:
        raise DomainError("The workflow definition is not valid.", details={"definition": errs}, code="INVALID_WORKFLOW")
    # Auto-start selection must stay unambiguous: per entity type, at most one active definition per document type (and one default).
    if definition.auto_start:
        mine = set(definition.document_types.values_list("id", flat=True))
        others = WorkflowDefinition.objects.filter(project=project, entity_type=definition.entity_type, status=DefinitionStatus.ACTIVE,
                                                   auto_start=True).exclude(key=definition.key)
        for o in others:
            theirs = set(o.document_types.values_list("id", flat=True))
            if (not mine and not theirs) or (mine & theirs):
                raise conflict(f"Workflow '{o.key}' already starts automatically for the same document types; deactivate it or "
                               "restrict the document types.", "WORKFLOW_OVERLAP")
    WorkflowDefinition.objects.filter(project=project, key=definition.key, status=DefinitionStatus.ACTIVE).update(status=DefinitionStatus.RETIRED)
    definition.status, definition.activated_at, definition.activated_by = DefinitionStatus.ACTIVE, timezone.now(), actor
    definition.save(update_fields=["status", "activated_at", "activated_by", "updated_at"])
    _def_audit("workflow.definition.activated", definition, actor, request)
    return definition


@transaction.atomic
def deactivate(*, actor, definition, request=None):
    if definition.status != DefinitionStatus.ACTIVE:
        raise conflict("Only an active version can be deactivated.", "NOT_ACTIVE")
    definition.status = DefinitionStatus.RETIRED
    definition.save(update_fields=["status", "updated_at"])
    _def_audit("workflow.definition.deactivated", definition, actor, request)
    return definition


def seed_workflow_templates(project, actor=None):
    """Standard templates as DRAFT definitions (a project administrator reviews and activates them). Idempotent."""
    made = 0
    for key, name, entity_type, body in TEMPLATES:
        if not WorkflowDefinition.objects.filter(project=project, key=key).exists():
            WorkflowDefinition.objects.create(project=project, key=key, name=name, entity_type=entity_type, definition=body,
                                              status=DefinitionStatus.DRAFT, created_by=actor)
            made += 1
    return {"workflows": made}


def find_definition(project, entity_type, document_type_id=None):
    qs = WorkflowDefinition.objects.filter(project=project, entity_type=entity_type, status=DefinitionStatus.ACTIVE, auto_start=True)
    if document_type_id:
        specific = qs.filter(document_types__id=document_type_id).first()
        if specific:
            return specific
    return qs.filter(document_types__isnull=True).first()


# ================================================================== instances
def _log(instance, action, actor=None, task=None, old="", new="", **meta):
    WorkflowActionLog.objects.create(instance=instance, task=task, action=action, actor=actor if actor and actor.is_authenticated else None,
                                     old_state=old or "", new_state=new or "", metadata=meta)


def _step(instance, step_id):
    for s in instance.definition.definition.get("steps", []):
        if s.get("id") == step_id:
            return s
    raise DomainError(f"Step '{step_id}' is missing from the workflow definition.", code="WORKFLOW_BROKEN", status_code=409)


def _event(name, instance, actor=None, **payload):
    publish(name, project=instance.project, aggregate_type="workflow_instance", aggregate_id=instance.id, actor=actor,
            payload={"entity_type": instance.entity_type, "entity_id": str(instance.entity_id), "entity": instance.entity_label,
                     "workflow": instance.definition.key, **payload})


def running_instance(entity_type, entity_id):
    return WorkflowInstance.objects.filter(entity_type=entity_type, entity_id=entity_id, status=InstanceStatus.RUNNING).first()


@transaction.atomic
def start(*, actor, project, entity_type, entity_id, definition=None, request=None, entity=None):
    adapter = get_adapter(entity_type)
    entity = entity or adapter.get(project, entity_id, lock=True)
    if entity is None:
        raise DomainError("Not found.", code="NOT_FOUND", status_code=404)
    adapter.can_start(entity)
    if definition is None:
        definition = find_definition(project, entity_type, adapter.document_type_id(entity))
        if definition is None:
            raise conflict("No active workflow applies to this item.", "NO_WORKFLOW")
    if definition.project_id != project.id or definition.entity_type != entity_type or definition.status != DefinitionStatus.ACTIVE:
        raise DomainError("Invalid workflow.", details={"definition": ["Must be an active workflow of this project for this kind of item."]})
    try:
        with transaction.atomic():
            inst = WorkflowInstance.objects.create(definition=definition, project=project, entity_type=entity_type, entity_id=entity.id,
                                                   entity_label=adapter.label(entity)[:255], started_by=actor if actor and actor.is_authenticated else None)
    except IntegrityError:
        raise conflict("A workflow is already running for this item.", "WORKFLOW_RUNNING")
    _log(inst, "started", actor, new=definition.definition["initial_step"], workflow=definition.key, version=definition.version)
    audit.record(action="workflow.started", entity_type=entity_type, entity_id=entity.id, actor=actor, project=project, request=request,
                 new={"workflow": definition.key, "version": definition.version, "instance": inst.id})
    _event("workflow.instance.started", inst, actor)
    adapter.on_start(inst, entity, actor)
    _enter(inst, definition.definition["initial_step"], actor, entity, adapter)
    return inst


def start_if_configured(*, actor, project, entity_type, entity, document_type_id=None, request=None):
    """Called by services when an item is submitted: starts the matching active auto-start workflow, if any."""
    definition = find_definition(project, entity_type, document_type_id)
    if definition is None or running_instance(entity_type, entity.id):
        return None
    return start(actor=actor, project=project, entity_type=entity_type, entity_id=entity.id, definition=definition, request=request, entity=entity)


def _enter(inst, step_id, actor, entity, adapter, hops=0, last_result=None):
    if hops > MAX_HOPS:
        raise conflict("The workflow loops without creating tasks; check its transitions.", "WORKFLOW_LOOP")
    if step_id == schema.END:
        return _finish(inst, last_result or "", actor, entity, adapter)
    step = _step(inst, step_id)
    old = inst.current_state
    inst.current_state = step_id
    inst.save(update_fields=["current_state"])
    ctx = {**adapter.context(entity), "result": last_result}
    if step.get("type") == "condition":
        target = next((b["to"] for b in step["branches"] if schema.evaluate(b["when"], ctx)), step["default"])
        _log(inst, "condition", actor, old=old, new=step_id, target=target)
        return _enter(inst, target, actor, entity, adapter, hops + 1, last_result)
    if step.get("skip_if") and schema.evaluate(step["skip_if"], ctx):
        _log(inst, "step_skipped", actor, old=old, new=step_id)
        return _transition(inst, step, "skipped", actor, entity, adapter, hops + 1, ctx)
    _log(inst, "step_entered", actor, old=old, new=step_id)
    _create_tasks(inst, step, actor, entity, adapter)


def _resolve_role(project, code):
    return Role.objects.filter(project=project, code=code).first() or Role.objects.filter(project__isnull=True, code=code).first()


def _resolve(inst, spec, entity, adapter):
    """Assignee spec -> list of (user, role, company) tuples (one task each)."""
    project = inst.project
    if "user" in spec:
        u = User.objects.filter(username=spec["user"], is_active=True).first()
        ok = u and (u.is_superuser or ProjectMembership.objects.effective().filter(user=u, project=project).exists())
        return [(u, None, None)] if ok else []
    role = _resolve_role(project, spec["role"]) if "role" in spec else None
    if "role" in spec and role is None:
        return []
    if "company" in spec:
        c = Company.objects.filter(company_code=spec["company"]).first()
        companies = [c] if c and ProjectCompany.objects.filter(project=project, company=c, is_active=True).exists() else []
    elif "project_company_role" in spec:
        companies = [pc.company for pc in ProjectCompany.objects.filter(project=project, project_role=spec["project_company_role"],
                                                                         is_active=True).select_related("company")]
    elif "entity_company" in spec:
        c = adapter.company(entity, spec["entity_company"])
        companies = [c] if c else []
    else:
        companies = [None]
    if not companies:
        return []
    return [(None, role, c) for c in companies]


def _due(step, start):
    d = step.get("due_days")
    return start + timedelta(days=d) if d is not None else None


def _create_tasks(inst, step, actor, entity, adapter):
    visit = WorkflowTask.objects.filter(instance=inst, step_id=step["id"]).values("visit").order_by("-visit").first()
    visit = (visit["visit"] + 1) if visit else 1
    seen, targets = set(), []
    for spec in step["assignees"]:
        for t in _resolve(inst, spec, entity, adapter):
            key = tuple(getattr(x, "id", None) for x in t)
            if key not in seen:
                seen.add(key)
                targets.append(t)
    fallback = False
    if not targets:   # nobody matches (e.g. no company with that project role yet): the project administrators get the task
        targets, fallback = [(None, _resolve_role(inst.project, "project_admin"), None)], True
    now = timezone.now()
    for user, role, company in targets:
        task = WorkflowTask.objects.create(instance=inst, project=inst.project, step_id=step["id"], step_name=step.get("name", step["id"])[:255],
                                           task_type=step.get("type", "review"), visit=visit, assigned_user=user, assigned_role=role,
                                           assigned_company=company, due_date=_due(step, now))
        _log(inst, "task_created", actor, task=task, new=step["id"], assignee=_assignee_label(task), fallback=fallback)
        _event("workflow.task.created", inst, actor, task_id=str(task.id), step=task.step_name, due=task.due_date.isoformat() if task.due_date else "",
               link=adapter.link(entity))


def _assignee_label(task):
    parts = []
    if task.assigned_user_id:
        parts.append(task.assigned_user.username)
    if task.assigned_role_id:
        parts.append(f"role:{task.assigned_role.code}")
    if task.assigned_company_id:
        parts.append(f"company:{task.assigned_company.company_code}")
    return " ".join(parts)


def _severity(project):
    res = results(project)
    return lambda code: res[code]["severity"] if code in res else (0 if code == DONE else 9)


def _transition(inst, step, result, actor, entity, adapter, hops=0, ctx=None):
    ctx = ctx or {**adapter.context(entity), "result": result}
    ctx["result"] = result
    for t in step.get("transitions", []):
        on = t.get("on", "*")
        if (on == "*" or result in on) and ("when" not in t or schema.evaluate(t["when"], ctx)):
            outcome = t.get("outcome", result)
            _log(inst, "transition", actor, old=step["id"], new=t["to"], result=result)
            return _enter(inst, t["to"], actor, entity, adapter, hops, outcome)
    _log(inst, "transition", actor, old=step["id"], new=schema.END, result=result)
    return _finish(inst, result, actor, entity, adapter)


def _finish(inst, outcome, actor, entity, adapter):
    old = inst.current_state
    inst.status, inst.outcome, inst.completed_at, inst.running_marker, inst.current_state = (
        InstanceStatus.COMPLETED, outcome or "", timezone.now(), None, schema.END)
    inst.save(update_fields=["status", "outcome", "completed_at", "running_marker", "current_state"])
    WorkflowTask.objects.filter(instance=inst, status=TaskStatus.OPEN).update(status=TaskStatus.CANCELLED, completed_at=timezone.now())
    _log(inst, "completed", actor, old=old, new=schema.END, outcome=outcome)
    adapter.on_complete(inst, entity, outcome, actor)
    audit.record(action="workflow.completed", entity_type=inst.entity_type, entity_id=inst.entity_id, actor=actor, project=inst.project,
                 new={"workflow": inst.definition.key, "outcome": outcome, "instance": inst.id})
    _event("workflow.instance.completed", inst, actor, outcome=outcome,
           started_by=str(inst.started_by_id) if inst.started_by_id else "", link=adapter.link(entity))
    return inst


# ================================================================== tasks
def eligible_q(user, project_ids=None):
    """Open tasks this user may act on: own user tasks; role tasks of a role they hold in that project (and company, if set);
    company tasks of their company when they hold workflow.execute there."""
    m = ProjectMembership.objects.effective().filter(user=user)
    if project_ids is not None:
        m = m.filter(project_id__in=project_ids)
    rows = list(m.values_list("project_id", "role_id", "company_id"))
    execute = set(ProjectMembership.objects.effective().filter(user=user, role__role_permissions__permission__code="workflow.execute")
                  .values_list("project_id", "company_id"))
    q = Q(assigned_user=user)
    for project_id, role_id, company_id in rows:
        q |= Q(project_id=project_id, assigned_user__isnull=True, assigned_role_id=role_id) & (Q(assigned_company__isnull=True) | Q(assigned_company_id=company_id))
    for project_id, company_id in execute:
        q |= Q(project_id=project_id, assigned_user__isnull=True, assigned_role__isnull=True, assigned_company_id=company_id)
    return q


def can_act(user, task):
    if task.status != TaskStatus.OPEN:
        return False
    if user.is_superuser:
        return True
    if task.assigned_user_id == user.id:
        return True
    return WorkflowTask.objects.filter(pk=task.pk).filter(eligible_q(user, [task.project_id])).exists()


@transaction.atomic
def complete_task(*, actor, task, decision, comments="", request=None):
    task = WorkflowTask.objects.select_for_update().select_related("instance__definition", "instance__project").get(pk=task.pk)
    inst = WorkflowInstance.objects.select_for_update().get(pk=task.instance_id)
    if task.status != TaskStatus.OPEN or inst.status != InstanceStatus.RUNNING:
        raise conflict("This task is no longer open.", "TASK_NOT_OPEN")
    if not can_act(actor, task):
        raise DomainError("You are not an assignee of this task.", code="NOT_ASSIGNEE", status_code=403)
    step = _step(inst, task.step_id)
    allowed = [DONE] if step.get("type") == "action" else (step.get("results") or list(results(inst.project)))
    if decision not in allowed:
        raise DomainError("Invalid decision.", details={"decision": [f"Allowed: {allowed}"]})
    project = inst.project
    task.status, task.decision, task.comments, task.completed_at, task.completed_by = TaskStatus.COMPLETED, decision, comments, timezone.now(), actor
    task.save(update_fields=["status", "decision", "comments", "completed_at", "completed_by"])
    _log(inst, "task_completed", actor, task=task, old=task.step_id, new=task.step_id, decision=decision, comments=comments[:500])
    audit.record(action="workflow.task.completed", entity_type="workflow_task", entity_id=task.id, actor=actor, project=project, request=request,
                 new={"decision": decision, "step": task.step_id, "entity": inst.entity_label})
    _event("workflow.task.completed", inst, actor, task_id=str(task.id), step=task.step_name, decision=decision)
    siblings = WorkflowTask.objects.filter(instance=inst, step_id=task.step_id, visit=task.visit).exclude(pk=task.pk)
    if step.get("mode", "any") == "any":
        siblings.filter(status=TaskStatus.OPEN).update(status=TaskStatus.CANCELLED, completed_at=timezone.now())
        result = decision
    else:
        if siblings.filter(status=TaskStatus.OPEN).exists():
            return task   # parallel review: wait for the others
        decisions = [decision, *siblings.filter(status=TaskStatus.COMPLETED).values_list("decision", flat=True)]
        result = max(decisions, key=_severity(project))
    adapter = get_adapter(inst.entity_type)
    entity = adapter.get(project, inst.entity_id, lock=True)
    _transition(inst, step, result, actor, entity, adapter)
    return task


@transaction.atomic
def reassign(*, actor, task, user=None, role=None, company=None, reason="", request=None):
    if task.status != TaskStatus.OPEN:
        raise conflict("Only open tasks can be reassigned.", "TASK_NOT_OPEN")
    project = task.project
    if user is None and role is None and company is None:
        raise DomainError("Choose a user, a role or a company.", details={"user": ["Required."]})
    if user is not None and not (user.is_superuser or ProjectMembership.objects.effective().filter(user=user, project=project).exists()):
        raise DomainError("The user is not a member of this project.", details={"user": ["Not a project member."]})
    if role is not None and role.project_id not in (None, project.id):
        raise DomainError("Invalid role.", details={"role": ["Role belongs to another project."]})
    if company is not None and not ProjectCompany.objects.filter(project=project, company=company, is_active=True).exists():
        raise DomainError("Invalid company.", details={"company": ["Not an active participant of this project."]})
    old = _assignee_label(task)
    task.assigned_user, task.assigned_role, task.assigned_company = user, role, company
    task.reminded_at = task.overdue_notified_at = None
    task.save(update_fields=["assigned_user", "assigned_role", "assigned_company", "reminded_at", "overdue_notified_at"])
    _log(task.instance, "task_reassigned", actor, task=task, old=task.step_id, new=task.step_id, frm=old, to=_assignee_label(task), reason=reason)
    audit.record(action="workflow.task.reassigned", entity_type="workflow_task", entity_id=task.id, actor=actor, project=project, request=request,
                 old={"assignee": old}, new={"assignee": _assignee_label(task)}, metadata={"reason": reason})
    inst = task.instance
    _event("workflow.task.created", inst, actor, task_id=str(task.id), step=task.step_name, due=task.due_date.isoformat() if task.due_date else "",
           link=get_adapter(inst.entity_type).link(get_adapter(inst.entity_type).get(project, inst.entity_id)) if inst.entity_id else "",
           reassigned=True)
    return task


@transaction.atomic
def cancel(*, actor, instance, reason, request=None):
    inst = WorkflowInstance.objects.select_for_update().get(pk=instance.pk)
    if inst.status != InstanceStatus.RUNNING:
        raise conflict("The workflow is not running.", "WORKFLOW_NOT_RUNNING")
    inst.status, inst.completed_at, inst.running_marker = InstanceStatus.CANCELLED, timezone.now(), None
    inst.save(update_fields=["status", "completed_at", "running_marker"])
    WorkflowTask.objects.filter(instance=inst, status=TaskStatus.OPEN).update(status=TaskStatus.CANCELLED, completed_at=timezone.now())
    _log(inst, "cancelled", actor, old=inst.current_state, reason=reason)
    adapter = get_adapter(inst.entity_type)
    entity = adapter.get(inst.project, inst.entity_id)
    if entity is not None:
        adapter.on_cancel(inst, entity, actor)
    audit.record(action="workflow.cancelled", entity_type=inst.entity_type, entity_id=inst.entity_id, actor=actor, project=inst.project,
                 request=request, metadata={"reason": reason, "instance": str(inst.id)})
    _event("workflow.instance.cancelled", inst, actor, reason=reason)
    return inst


def cancel_running_for(entity_type, entity_id, actor, reason):
    inst = running_instance(entity_type, entity_id)
    if inst is not None:
        cancel(actor=actor, instance=inst, reason=reason)


# ================================================================== SLA
def sla_sweep(now=None):
    """Reminders before the due date, overdue notices and escalations (each sent once per task assignment)."""
    now = now or timezone.now()
    counts = {"reminders": 0, "overdue": 0, "escalated": 0}
    open_tasks = WorkflowTask.objects.filter(status=TaskStatus.OPEN, due_date__isnull=False, instance__status=InstanceStatus.RUNNING) \
        .select_related("instance__definition", "instance__project")
    for task in open_tasks.iterator(chunk_size=500):
        try:
            step = _step(task.instance, task.step_id)
        except DomainError:
            continue
        with transaction.atomic():
            t = WorkflowTask.objects.select_for_update().get(pk=task.pk)
            inst = task.instance
            due = t.due_date
            payload = dict(task_id=str(t.id), step=t.step_name, due=due.isoformat())
            rem = step.get("reminder_days")
            if rem is not None and t.reminded_at is None and due - timedelta(days=rem) <= now < due:
                t.reminded_at = now
                t.save(update_fields=["reminded_at"])
                _log(inst, "reminder", None, task=t)
                _event("workflow.task.reminder", inst, None, **payload)
                counts["reminders"] += 1
            if now >= due and t.overdue_notified_at is None:
                t.overdue_notified_at = now
                t.save(update_fields=["overdue_notified_at"])
                _log(inst, "overdue", None, task=t)
                _event("workflow.task.overdue", inst, None, **payload)
                counts["overdue"] += 1
            esc = step.get("escalation_days")
            if esc is not None and step.get("escalate_to") and t.escalated_at is None and now >= due + timedelta(days=esc):
                t.escalated_at = now
                t.save(update_fields=["escalated_at"])
                _log(inst, "escalated", None, task=t, to=step["escalate_to"])
                _event("workflow.task.escalated", inst, None, escalate_to=step["escalate_to"], **payload)
                counts["escalated"] += 1
    return counts


def is_overdue(task, now=None):
    return task.status == TaskStatus.OPEN and task.due_date is not None and task.due_date < (now or timezone.now())


def task_recipients(task):
    """Users who should hear about an open task: the assigned user, or the members matching role/company."""
    if task.assigned_user_id:
        return [task.assigned_user] if task.assigned_user.is_active else []
    m = ProjectMembership.objects.effective().filter(project_id=task.project_id)
    if task.assigned_role_id:
        m = m.filter(role_id=task.assigned_role_id)
    else:
        m = m.filter(role__role_permissions__permission__code="workflow.execute")
    if task.assigned_company_id:
        m = m.filter(company_id=task.assigned_company_id)
    return list(User.objects.filter(id__in=m.values("user_id"), is_active=True))


def spec_recipients(project, spec, entity=None, adapter=None, inst=None):
    """Users matching an assignee spec (used for escalation)."""
    out = []
    fake = inst or WorkflowInstance(project=project)
    for user, role, company in _resolve(fake, spec, entity, adapter) if (entity is not None or "entity_company" not in spec) else []:
        if user:
            out.append(user)
            continue
        m = ProjectMembership.objects.effective().filter(project=project)
        if role:
            m = m.filter(role=role)
        if company:
            m = m.filter(company=company)
        out += list(User.objects.filter(id__in=m.values("user_id"), is_active=True))
    return out


def has_workflow_permission(user, project_id, code):
    return policy.has_permission(user, project_id, code)
