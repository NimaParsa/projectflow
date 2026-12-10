"""TQ application services. Every write: one transaction, an audit record and an outbox event.

Lifecycle (Blueprint 13.3):
    draft -> submitted -> assigned -> under_review -> answered -> closed
    answered -> clarification_required -> (under_review | answered)
    draft / submitted / assigned -> cancelled (with reason)
    closed -> under_review only through `reopen` (reason, audited)
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.audit import service as audit
from apps.core.exceptions import DomainError
from apps.engineering import numbering, storage
from apps.engineering.models import Attachment, NumberingRule
from apps.engineering.services import conflict, retry_deadlocks
from apps.engineering.settings_store import get_settings as eng_settings
from apps.projects.models import ProjectCompany, ProjectMembership
from apps.projects.policy import has_permission, visible_company_ids
from apps.smartcore.events import publish

from .models import OPEN_STATUSES, ResponseKind, TechnicalQuery, TQResponse, TQStatus as S
from .settings_store import get_settings

FIELDS = ["tq_number", "subject", "description", "proposed_solution", "discipline", "package", "purchase_package", "raised_by_company",
          "assigned_to_company", "assigned_to_user", "priority", "status", "cost_impact", "schedule_impact", "raised_date", "response_due_date",
          "answered_date", "closed_date", "review_result"]
TQ_RULE = {"pattern": "TQ-{SEQUENCE}", "sequence_scope": [], "sequence_padding": 4}


def _snap(tq):
    return audit.snapshot(tq, FIELDS)


def _event(name, tq, actor, **extra):
    publish(name, project=tq.project, aggregate_type="technical_query", aggregate_id=tq.id, actor=actor, payload={
        "number": tq.tq_number, "subject": tq.subject[:200], "status": tq.status, "priority": tq.priority,
        "due": str(tq.response_due_date or ""), "created_by_id": str(tq.created_by_id or ""),
        "assigned_to_user_id": str(tq.assigned_to_user_id or ""), "assigned_to_company_id": str(tq.assigned_to_company_id or ""),
        "raised_by_company_id": str(tq.raised_by_company_id or ""), **extra})


def _record(action, tq, actor, request=None, old=None, **meta):
    audit.record(action=f"tq.{action}", entity_type="technical_query", entity_id=tq.id, actor=actor, project=tq.project, request=request,
                 old=old, new=_snap(tq), metadata=meta or None)


def _check_refs(project, data):
    for key, value in data.items():
        if value is None or not hasattr(value, "_meta"):
            continue
        name = value._meta.model_name
        if name == "company":
            if not ProjectCompany.objects.filter(project=project, company=value, is_active=True).exists():
                raise DomainError("Company is not an active participant of this project.", details={key: ["Not a project participant."]})
        elif name == "user":
            if not (value.is_superuser or ProjectMembership.objects.effective().filter(project=project, user=value).exists()):
                raise DomainError("User is not a member of this project.", details={key: ["Not a project member."]})
        elif hasattr(value, "project_id") and value.project_id != project.id:
            raise DomainError("Invalid reference.", details={key: ["Belongs to another project."]})


def _check_documents(project, documents):
    for d in documents or []:
        if d.project_id != project.id or d.deleted_at is not None:
            raise DomainError("Invalid related document.", details={"related_documents": ["Belongs to another project."]})


def _actor_company(actor, project):
    m = ProjectMembership.objects.effective().filter(project=project, user=actor).select_related("company").first()
    return m.company if m else getattr(actor, "company", None)


def _restricted_company_guard(actor, project, company, field):
    """Members of restricted companies (vendors...) may only act in the name of their own company."""
    visible = visible_company_ids(actor, project.id)
    if visible is not None and company is not None and company.id not in visible:
        raise DomainError("You can only act for your own company.", details={field: ["Not your company."]}, code="FORBIDDEN_COMPANY",
                          status_code=403)


def tq_rule(project):
    rule = numbering.active_rule(project, "technical_query")
    if rule is None and not NumberingRule.objects.filter(project=project, entity_type="technical_query").exists():
        rule = NumberingRule.objects.create(project=project, entity_type="technical_query", **TQ_RULE)
    return rule


def default_due(project, priority, start=None):
    days = get_settings(project)["response_days"].get(priority, 7)
    return (start or timezone.localdate()) + timedelta(days=days)


@retry_deadlocks
@transaction.atomic
def create_tq(*, actor, project, data, related_documents=(), request=None):
    data = dict(data)
    if not data.get("raised_by_company"):
        data["raised_by_company"] = _actor_company(actor, project)
        if data["raised_by_company"] is None:
            raise DomainError("Select the raising company.", details={"raised_by_company": ["Required."]})
    _check_refs(project, data)
    _restricted_company_guard(actor, project, data["raised_by_company"], "raised_by_company")
    _check_documents(project, related_documents)
    number = (data.pop("tq_number", "") or "").strip()
    if not number:
        rule = tq_rule(project)
        if rule is None:
            raise DomainError("No active TQ numbering rule; enter the number.", details={"tq_number": ["Required."]})
        values = numbering.token_values(project, data.get("discipline"), None, data.get("package"), data.get("raised_by_company"))
        number = numbering.allocate(project, rule, values, lambda n: TechnicalQuery.objects.filter(project=project, tq_number=n).exists())
    elif TechnicalQuery.objects.filter(project=project, tq_number=number).exists():
        raise conflict("This TQ number is already used in this project.", "DUPLICATE", "tq_number")
    for k in ("status", "answered_date", "closed_date", "review_result", "submitted_at"):
        data.pop(k, None)
    tq = TechnicalQuery.objects.create(project=project, tq_number=number, created_by=actor, **data)
    if related_documents:
        tq.related_documents.set(related_documents)
    _record("created", tq, actor, request)
    _event("tq.created", tq, actor)
    return tq


def _editable(tq):
    if tq.status not in (S.DRAFT, S.SUBMITTED, S.ASSIGNED, S.UNDER_REVIEW, S.CLARIFICATION):
        raise conflict(f"A TQ that is {tq.status} cannot be edited (reopen it first).", "TQ_NOT_EDITABLE")


@transaction.atomic
def update_tq(*, actor, tq, data, related_documents=None, request=None):
    tq = TechnicalQuery.objects.select_for_update().get(pk=tq.pk)
    _editable(tq)
    data = dict(data)
    for k in ("tq_number", "status", "answered_date", "closed_date", "review_result", "submitted_at"):
        data.pop(k, None)
    if tq.status != S.DRAFT:   # after submission only descriptive fields may change; routing goes through actions
        for k in ("raised_by_company", "assigned_to_company", "assigned_to_user"):
            data.pop(k, None)
    _check_refs(tq.project, data)
    if "raised_by_company" in data:
        _restricted_company_guard(actor, tq.project, data["raised_by_company"], "raised_by_company")
    old = _snap(tq)
    if "response_due_date" in data and data["response_due_date"] != tq.response_due_date:
        tq.overdue_notified_at = None
    for k, v in data.items():
        setattr(tq, k, v)
    tq.save()
    if related_documents is not None:
        _check_documents(tq.project, related_documents)
        tq.related_documents.set(related_documents)
    _record("updated", tq, actor, request, old)
    return tq


def _set_status(tq, new, actor, request, action, old=None, event=None, **meta):
    old = old or _snap(tq)
    tq.status = new
    tq.save()
    _record(action, tq, actor, request, old, **meta)
    publish("tq.status.changed", project=tq.project, aggregate_type="technical_query", aggregate_id=tq.id, actor=actor,
            payload={"number": tq.tq_number, "old": old.get("status"), "new": new})
    if event:
        _event(event, tq, actor, **{k: v for k, v in meta.items() if isinstance(v, str)})
    return tq


def _next_response_number(tq):
    return (tq.responses.aggregate(m=Max("response_number"))["m"] or 0) + 1


def _add_response(tq, actor, text, kind, official):
    return TQResponse.objects.create(technical_query=tq, response_number=_next_response_number(tq), kind=kind, response_text=text.strip(),
                                     responded_by=actor, responded_by_company=_actor_company(actor, tq.project), is_official=official)


def _need(actor, project, perm):
    if not has_permission(actor, project.id, perm):
        raise DomainError("You do not have permission for this action.", code="PERMISSION_DENIED", status_code=403)


@transaction.atomic
def tq_action(*, actor, tq, action, data=None, request=None):
    """Lifecycle actions. data: reason, text, assigned_to_company, assigned_to_user, response_due_date."""
    from apps.workflow.services import cancel_running_for, running_instance, start_if_configured
    data = data or {}
    tq = TechnicalQuery.objects.select_for_update().select_related("project").get(pk=tq.pk)
    project = tq.project
    reason = (data.get("reason") or "").strip()
    text = (data.get("text") or "").strip()

    if action == "submit":
        _need(actor, project, "tq.create")
        if tq.status != S.DRAFT:
            raise conflict("Only draft TQs can be submitted.", "INVALID_TRANSITION")
        old = _snap(tq)
        tq.submitted_at = timezone.now()
        tq.review_result = ""
        if tq.response_due_date is None:
            tq.response_due_date = default_due(project, tq.priority)
        new = S.ASSIGNED if tq.assigned_to_company_id or tq.assigned_to_user_id else S.SUBMITTED
        _set_status(tq, new, actor, request, "submitted", old, event="tq.submitted")
        if new == S.ASSIGNED:
            _event("tq.assigned", tq, actor)
        start_if_configured(actor=actor, project=project, entity_type="technical_query", entity=tq, request=request)
        return tq

    if action == "assign":
        _need(actor, project, "tq.close")
        if tq.status not in (S.SUBMITTED, S.ASSIGNED, S.UNDER_REVIEW, S.CLARIFICATION):
            raise conflict("Only submitted or open TQs can be (re)assigned.", "INVALID_TRANSITION")
        company, user = data.get("assigned_to_company"), data.get("assigned_to_user")
        if company is None and user is None:
            raise DomainError("Select a company or a user.", details={"assigned_to_company": ["Required."]})
        _check_refs(project, {"assigned_to_company": company, "assigned_to_user": user})
        if user is not None and company is None:
            m = ProjectMembership.objects.effective().filter(project=project, user=user).first()
            company = m.company if m else None
        old = _snap(tq)
        tq.assigned_to_company, tq.assigned_to_user = company, user
        if data.get("response_due_date"):
            tq.response_due_date = data["response_due_date"]
            tq.overdue_notified_at = None
        elif tq.response_due_date is None:
            tq.response_due_date = default_due(project, tq.priority)
        new = S.ASSIGNED if tq.status == S.SUBMITTED else tq.status
        return _set_status(tq, new, actor, request, "assigned", old, event="tq.assigned")

    if action == "start_review":
        _need(actor, project, "tq.respond")
        if tq.status != S.ASSIGNED:
            raise conflict("Only assigned TQs can be taken under review.", "INVALID_TRANSITION")
        _restricted_company_guard(actor, project, tq.assigned_to_company, "assigned_to_company")
        return _set_status(tq, S.UNDER_REVIEW, actor, request, "review_started")

    if action == "respond":
        _need(actor, project, "tq.respond")
        if tq.status not in (S.ASSIGNED, S.UNDER_REVIEW, S.CLARIFICATION):
            raise conflict("This TQ cannot be answered in its current status.", "INVALID_TRANSITION")
        if running_instance("technical_query", tq.id):
            raise conflict("The TQ approval workflow is still running.", "WORKFLOW_RUNNING")
        if not text:
            raise DomainError("The answer text is required.", details={"text": ["This field is required."]})
        _restricted_company_guard(actor, project, tq.assigned_to_company, "assigned_to_company")
        old = _snap(tq)
        resp = _add_response(tq, actor, text, ResponseKind.RESPONSE, official=True)
        tq.answered_date = timezone.localdate()
        tq.overdue_notified_at = None
        _set_status(tq, S.ANSWERED, actor, request, "answered", old, event="tq.answered", response_number=resp.response_number)
        return tq

    if action == "request_clarification":
        _need(actor, project, "tq.create")
        if tq.status != S.ANSWERED:
            raise conflict("Clarification can only be requested on an answered TQ.", "INVALID_TRANSITION")
        if not text:
            raise DomainError("Describe what needs clarification.", details={"text": ["This field is required."]})
        _restricted_company_guard(actor, project, tq.raised_by_company, "raised_by_company")
        old = _snap(tq)
        _add_response(tq, actor, text, ResponseKind.CLARIFICATION_REQUEST, official=False)
        tq.answered_date = None
        if data.get("response_due_date"):
            tq.response_due_date = data["response_due_date"]
        else:
            tq.response_due_date = default_due(project, tq.priority)
        tq.overdue_notified_at = None
        return _set_status(tq, S.CLARIFICATION, actor, request, "clarification_requested", old, event="tq.clarification_requested")

    if action == "add_note":
        if not (has_permission(actor, project.id, "tq.create") or has_permission(actor, project.id, "tq.respond")
                or has_permission(actor, project.id, "tq.close")):
            raise DomainError("You do not have permission for this action.", code="PERMISSION_DENIED", status_code=403)
        if tq.status in (S.CANCELLED,):
            raise conflict("Cancelled TQs cannot be changed.", "INVALID_TRANSITION")
        if tq.status == S.CLOSED:
            raise conflict("Reopen the TQ first.", "TQ_CLOSED")
        if not text:
            raise DomainError("Text is required.", details={"text": ["This field is required."]})
        r = _add_response(tq, actor, text, ResponseKind.NOTE, official=False)
        _record("note_added", tq, actor, request, response_number=r.response_number)
        return tq

    if action == "close":
        _need(actor, project, "tq.close")
        if tq.status != S.ANSWERED:
            raise conflict("Only answered TQs can be closed.", "INVALID_TRANSITION")
        old = _snap(tq)
        tq.closed_date = timezone.localdate()
        return _set_status(tq, S.CLOSED, actor, request, "closed", old, event="tq.closed", reason=reason)

    if action == "reopen":
        _need(actor, project, "tq.close")
        if tq.status != S.CLOSED:
            raise conflict("Only closed TQs can be reopened.", "INVALID_TRANSITION")
        if not reason:
            raise DomainError("A reason is required.", details={"reason": ["This field is required."]})
        old = _snap(tq)
        tq.closed_date = None
        tq.answered_date = None
        tq.response_due_date = default_due(project, tq.priority)
        tq.overdue_notified_at = None
        return _set_status(tq, S.UNDER_REVIEW, actor, request, "reopened", old, event="tq.reopened", reason=reason)

    if action == "cancel":
        if tq.status not in (S.DRAFT, S.SUBMITTED, S.ASSIGNED):
            raise conflict("Only draft, submitted or assigned TQs can be cancelled.", "INVALID_TRANSITION")
        own_draft = tq.status == S.DRAFT and tq.created_by_id == actor.id and has_permission(actor, project.id, "tq.create")
        if not own_draft:
            _need(actor, project, "tq.close")
        if not reason:
            raise DomainError("A reason is required.", details={"reason": ["This field is required."]})
        cancel_running_for("technical_query", tq.id, actor, "TQ cancelled")
        return _set_status(tq, S.CANCELLED, actor, request, "cancelled", reason=reason)

    raise DomainError("Unknown action.")


def apply_tq_workflow_result(tq, outcome, positive):
    """The optional TQ approval workflow (internal check before the TQ goes out) finished."""
    tq = TechnicalQuery.objects.select_for_update().get(pk=tq.pk)
    old = _snap(tq)
    tq.review_result = outcome or ""
    if positive:
        tq.save(update_fields=["review_result", "updated_at"])
        _record("approved", tq, None, None, old, result=outcome)
        return tq
    tq.submitted_at = None
    return _set_status(tq, S.DRAFT, None, None, "returned", old, result=outcome or "")


# ================================================================== attachments
@transaction.atomic
def add_attachment(*, actor, tq, upload, description="", request=None):
    if tq.status in (S.CLOSED, S.CANCELLED):
        raise conflict("Files cannot be added to a closed or cancelled TQ.", "TQ_CLOSED")
    project = tq.project
    name, _ = storage.validate_upload(upload, eng_settings(project)["attachments"])
    storage.scan(upload)
    digest = storage.checksum(upload)
    key = storage.save(project.id, upload)
    try:
        att = Attachment.objects.create(
            project=project, document_revision=None, entity_type="technical_query", entity_id=tq.id, original_filename=name,
            stored_filename=key.rsplit("/", 1)[-1], storage_key=key, mime_type=storage.guess_mime(name), file_size=upload.size,
            checksum=digest, uploaded_by=actor, description=description)
        audit.record(action="attachment.uploaded", entity_type="attachment", entity_id=att.id, actor=actor, project=project, request=request,
                     new={"filename": name, "size": upload.size, "sha256": digest, "tq": tq.tq_number})
    except Exception:
        storage.delete_quietly(key)
        raise
    return att


@transaction.atomic
def delete_attachment(*, actor, tq, attachment, request=None):
    if tq.status in (S.CLOSED, S.CANCELLED):
        raise conflict("Files of a closed or cancelled TQ cannot be removed.", "TQ_CLOSED")
    if attachment.uploaded_by_id != actor.id and not has_permission(actor, tq.project_id, "tq.close"):
        raise DomainError("Only the uploader or a TQ coordinator can remove a file.", code="PERMISSION_DENIED", status_code=403)
    attachment.soft_delete()
    audit.record(action="attachment.deleted", entity_type="attachment", entity_id=attachment.id, actor=actor, project=tq.project,
                 request=request, metadata={"soft_delete": True, "filename": attachment.original_filename, "tq": tq.tq_number})


def overdue_q(today):
    from django.db.models import Q
    return Q(response_due_date__lt=today, status__in=list(OPEN_STATUSES))
