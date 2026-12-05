"""Comment sheets and comment resolution. Every write: one transaction, its audit record, and a comment history event."""
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from apps.audit import service as audit
from apps.smartcore.events import publish
from apps.core.exceptions import DomainError
from apps.engineering.services import conflict
from apps.projects.models import ProjectCompany

from .models import OUTSTANDING, Comment, CommentEvent, CommentSheet, Resolution as R, SheetStatus

SHEET_FIELDS = ["document_revision", "transmittal", "reviewer_company", "review_round", "status", "due_date", "remarks"]
COMMENT_FIELDS = ["comment_text", "comment_type", "discipline", "page_number", "drawing_reference", "priority"]

# action -> (allowed current statuses, new status, needs a reason)
TRANSITIONS = {
    "respond": ((R.OPEN, R.ANSWERED), R.ANSWERED, False),
    "resolve": ((R.OPEN, R.ANSWERED), R.RESOLVED, False),
    "reject": ((R.OPEN, R.ANSWERED), R.REJECTED, True),
    "close": ((R.RESOLVED, R.REJECTED), R.CLOSED, False),
    "reopen": ((R.ANSWERED, R.RESOLVED, R.CLOSED, R.REJECTED), R.OPEN, True),
}


def _audit(action, obj, actor, project, request=None, **kw):
    audit.record(action=action, entity_type="comment_sheet" if isinstance(obj, CommentSheet) else "comment", entity_id=obj.id, actor=actor,
                 project=project, request=request, **kw)


def _event(comment, action, actor, old="", new="", text=""):
    CommentEvent.objects.create(comment=comment, action=action, old_status=old, new_status=new, text=text or "", actor=actor)


def _open_sheet(sheet):
    if sheet.status == SheetStatus.CLOSED:
        raise conflict("This comment sheet is closed; reopen it first.", "SHEET_CLOSED")


# ================================================================== sheets
@transaction.atomic
def create_sheet(*, actor, project, revision, reviewer_company, transmittal=None, due_date=None, remarks="", request=None):
    if revision.document.project_id != project.id:
        raise DomainError("Invalid revision.", details={"document_revision": ["Revision belongs to another project."]})
    if not ProjectCompany.objects.filter(project=project, company=reviewer_company, is_active=True).exists():
        raise DomainError("Reviewer company is not an active participant of this project.", details={"reviewer_company": ["Not a project company."]})
    if transmittal is not None:
        if transmittal.project_id != project.id or not transmittal.items.filter(document_revision=revision).exists():
            raise DomainError("The transmittal does not contain this revision.", details={"transmittal": ["The transmittal does not contain this revision."]})
        if transmittal.status in ("draft", "ready", "cancelled"):
            raise conflict("Comments can only refer to an issued transmittal.", "TRANSMITTAL_NOT_ISSUED")
    last = (CommentSheet.objects.select_for_update().filter(document_revision=revision, reviewer_company=reviewer_company)
            .aggregate(m=Max("review_round"))["m"] or 0)
    try:
        with transaction.atomic():
            sheet = CommentSheet.objects.create(project=project, document_revision=revision, reviewer_company=reviewer_company, transmittal=transmittal,
                                                review_round=last + 1, due_date=due_date, remarks=remarks or "", created_by=actor)
    except IntegrityError:
        raise conflict("A comment sheet for this review round already exists; try again.", "CONFLICT")
    _audit("comment_sheet.created", sheet, actor, project, request, new=audit.snapshot(sheet, SHEET_FIELDS))
    return sheet


@transaction.atomic
def update_sheet(*, actor, sheet, data, request=None):
    _open_sheet(sheet)
    old = audit.snapshot(sheet, ["due_date", "remarks"])
    for k in ("due_date", "remarks"):
        if k in data:
            setattr(sheet, k, data[k])
    sheet.save()
    _audit("comment_sheet.updated", sheet, actor, sheet.project, request, old=old, new=audit.snapshot(sheet, ["due_date", "remarks"]))
    return sheet


@transaction.atomic
def close_sheet(*, actor, sheet, request=None):
    sheet = CommentSheet.objects.select_for_update().get(pk=sheet.pk)
    _open_sheet(sheet)
    pending = sheet.comments.filter(resolution_status__in=OUTSTANDING, carried_to__isnull=True).count()
    if pending:
        raise conflict(f"{pending} comment(s) are still open or answered; resolve, reject or carry them forward first.", "SHEET_HAS_OPEN_COMMENTS")
    sheet.status, sheet.closed_at = SheetStatus.CLOSED, timezone.now()
    sheet.save(update_fields=["status", "closed_at", "updated_at"])
    _audit("comment_sheet.closed", sheet, actor, sheet.project, request)
    return sheet


@transaction.atomic
def reopen_sheet(*, actor, sheet, reason, request=None):
    if sheet.status != SheetStatus.CLOSED:
        raise conflict("The comment sheet is not closed.", "INVALID_TRANSITION")
    if not (reason or "").strip():
        raise DomainError("A reason is required.", details={"reason": ["This field is required."]})
    sheet.status, sheet.closed_at = SheetStatus.OPEN, None
    sheet.save(update_fields=["status", "closed_at", "updated_at"])
    _audit("comment_sheet.reopened", sheet, actor, sheet.project, request, metadata={"reason": reason})
    return sheet


# ================================================================== comments
def _next_number(sheet):
    return (Comment.objects.filter(sheet=sheet).aggregate(m=Max("comment_number"))["m"] or 0) + 1


def _check_discipline(sheet, data):
    d = data.get("discipline")
    if d is not None and d.project_id != sheet.project_id:
        raise DomainError("Invalid discipline.", details={"discipline": ["Discipline belongs to another project."]})


@transaction.atomic
def add_comment(*, actor, sheet, data, request=None):
    sheet = CommentSheet.objects.select_for_update().get(pk=sheet.pk)
    _open_sheet(sheet)
    _check_discipline(sheet, data)
    if not (data.get("comment_text") or "").strip():
        raise DomainError("Comment text is required.", details={"comment_text": ["This field is required."]})
    c = Comment.objects.create(sheet=sheet, comment_number=_next_number(sheet), created_by=actor, **{k: v for k, v in data.items() if k in COMMENT_FIELDS})
    _event(c, "created", actor, new=c.resolution_status, text=c.comment_text)
    _audit("comment.created", c, actor, sheet.project, request, new={"sheet": sheet.sheet_number, "number": c.comment_number, **audit.snapshot(c, COMMENT_FIELDS)})
    _publish("comment.created", c, sheet, actor)
    return c


def _publish(name, c, sheet, actor, **extra):
    rev = sheet.document_revision
    d = rev.document
    publish(name, project=sheet.project, aggregate_type="comment", aggregate_id=c.id, actor=actor, payload={
        "document_id": str(d.id), "entity": f"{d.document_number} Rev {rev.revision_code}", "sheet": sheet.sheet_number,
        "number": c.comment_number, "company": sheet.reviewer_company.name,
        "responsible_company_id": str(d.responsible_company_id or d.originator_company_id or ""),
        "author_id": str(c.created_by_id) if c.created_by_id else "", **extra})


@transaction.atomic
def edit_comment(*, actor, comment, data, request=None):
    """Official comment text may change only while nobody has answered it; every change is kept in the history."""
    comment = Comment.objects.select_for_update().select_related("sheet").get(pk=comment.pk)
    _open_sheet(comment.sheet)
    if comment.resolution_status != R.OPEN or comment.responded_at:
        raise conflict("An answered or resolved comment can no longer be edited.", "COMMENT_NOT_EDITABLE")
    if comment.created_by_id != actor.id and not actor.is_superuser:
        raise DomainError("Only the author can edit a comment.", code="PERMISSION_DENIED", status_code=403)
    _check_discipline(comment.sheet, data)
    old = audit.snapshot(comment, COMMENT_FIELDS)
    for k, v in data.items():
        if k in COMMENT_FIELDS:
            setattr(comment, k, v)
    comment.save()
    _event(comment, "edited", actor, text=comment.comment_text)
    _audit("comment.updated", comment, actor, comment.sheet.project, request, old=old, new=audit.snapshot(comment, COMMENT_FIELDS))
    return comment


@transaction.atomic
def transition(*, actor, comment, action, text="", request=None):
    comment = Comment.objects.select_for_update().select_related("sheet").get(pk=comment.pk)
    _open_sheet(comment.sheet)
    allowed, new, needs_reason = TRANSITIONS[action]
    if comment.resolution_status not in allowed:
        raise conflict(f"Cannot {action} a comment that is {comment.resolution_status}.", "INVALID_TRANSITION")
    text = (text or "").strip()
    if action == "respond" and not text:
        raise DomainError("Response text is required.", details={"text": ["This field is required."]})
    if needs_reason and not text:
        raise DomainError("A reason is required.", details={"text": ["This field is required."]})
    old = comment.resolution_status
    now = timezone.now()
    if action == "respond":
        comment.response_text, comment.responded_by, comment.responded_at = text, actor, now
    if action in ("resolve", "reject", "close"):
        comment.resolved_by, comment.resolved_at = actor, now
    if action == "reopen":
        comment.resolved_by, comment.resolved_at = None, None
    comment.resolution_status = new
    comment.save()
    _event(comment, action, actor, old=old, new=new, text=text)
    _audit(f"comment.{action}", comment, actor, comment.sheet.project, request, old={"status": old}, new={"status": new},
           metadata={"sheet": comment.sheet.sheet_number, "number": comment.comment_number, "text": text[:500]})
    if action in ("respond", "resolve"):
        _publish("comment.responded" if action == "respond" else "comment.resolved", comment, comment.sheet, actor, text=text[:200])
    return comment


@transaction.atomic
def carry_forward(*, actor, sheet, target_revision, request=None):
    """Copy the outstanding comments of `sheet` into a new sheet on a later revision of the same document (same reviewer).
    The originals are kept (marked in their history); the copies link back via carried_from."""
    sheet = CommentSheet.objects.select_for_update().select_related("document_revision").get(pk=sheet.pk)
    src = sheet.document_revision
    if target_revision.document_id != src.document_id or target_revision.revision_sequence <= src.revision_sequence:
        raise DomainError("Choose a later revision of the same document.", details={"target_revision": ["Must be a later revision of the same document."]})
    pending = list(sheet.comments.filter(resolution_status__in=OUTSTANDING).order_by("comment_number"))
    if not pending:
        raise conflict("There are no open or answered comments to carry forward.", "NOTHING_TO_CARRY")
    already = set(Comment.objects.filter(carried_from__in=pending).values_list("carried_from_id", flat=True))
    pending = [c for c in pending if c.id not in already]
    if not pending:
        raise conflict("These comments have already been carried forward.", "NOTHING_TO_CARRY")
    target = create_sheet(actor=actor, project=sheet.project, revision=target_revision, reviewer_company=sheet.reviewer_company,
                          remarks=f"Carried forward from {sheet.sheet_number}", request=request)
    for c in pending:
        copy = Comment.objects.create(sheet=target, comment_number=_next_number(target), carried_from=c, created_by=actor,
                                      response_text=c.response_text, **{k: getattr(c, k) for k in COMMENT_FIELDS})
        _event(copy, "carried_in", actor, new=copy.resolution_status, text=f"From {sheet.sheet_number} #{c.comment_number}")
        _event(c, "carried_forward", actor, text=f"To {target.sheet_number} #{copy.comment_number}")
    _audit("comment_sheet.carried_forward", sheet, actor, sheet.project, request, metadata={"target": target.sheet_number, "comments": len(pending)})
    return target
