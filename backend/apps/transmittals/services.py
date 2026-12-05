"""Application services for transmittals, the distribution matrix and branding. Every write: one transaction + its audit record."""
import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit import service as audit
from apps.smartcore.events import publish
from apps.core.exceptions import DomainError
from apps.engineering import numbering, storage
from apps.engineering.models import DocumentRevision, NumberingRule
from apps.engineering.services import conflict, retry_deadlocks
from apps.projects import policy
from apps.projects.models import ProjectCompany, ProjectMembership

from . import defaults
from .models import (EDITABLE_STATUSES, BrandingAsset, DistributionRule, Transmittal, TransmittalCopy, TransmittalItem, TransmittalPurpose,
                     TransmittalStatus as S, TransmittalType as T)
from .settings_store import get_settings, validate_patch

HEADER_FIELDS = ["transmittal_number", "transmittal_type", "status", "sender_company", "recipient_company", "sender_user", "recipient_user",
                 "attention", "discipline", "purpose", "subject", "message", "issue_date", "response_due_date", "revision_code", "revision_issue"]
WRITABLE = ["transmittal_type", "sender_company", "recipient_company", "sender_user", "recipient_user", "attention", "discipline", "purpose",
            "subject", "message", "issue_date", "response_due_date", "revision_code", "revision_issue", "transmittal_number"]


def _record(action, t, actor, request=None, **kw):
    audit.record(action=action, entity_type="transmittal", entity_id=t.id, actor=actor, project=t.project, request=request,
                 metadata={"number": t.transmittal_number, **kw.pop("metadata", {})}, **kw)


def actor_company_ids(user, project):
    return set(ProjectMembership.objects.effective().filter(user=user, project=project).values_list("company_id", flat=True))


def _active_company(project, company, field):
    if not ProjectCompany.objects.filter(project=project, company=company, is_active=True).exists():
        raise DomainError("Company is not an active participant of this project.", details={field: ["Company is not an active participant of this project."]})


def _member_of(project, user, company, field):
    if user is not None and not ProjectMembership.objects.effective().filter(project=project, user=user, company=company).exists():
        raise DomainError("User is not an active project member of this company.", details={field: ["User is not an active project member of this company."]})


def _validate_header(actor, project, t):
    if t.transmittal_type not in T.values:
        raise DomainError("Invalid transmittal type.", details={"transmittal_type": ["Invalid type."]})
    _active_company(project, t.sender_company, "sender_company")
    _active_company(project, t.recipient_company, "recipient_company")
    if t.sender_company_id == t.recipient_company_id and t.transmittal_type != T.INTERNAL:
        raise DomainError("Sender and recipient must be different companies.", details={"recipient_company": ["Same as sender."]})
    _member_of(project, t.sender_user, t.sender_company, "sender_user")
    _member_of(project, t.recipient_user, t.recipient_company, "recipient_user")
    if t.purpose.project_id != project.id or not t.purpose.is_active:
        raise DomainError("Invalid purpose.", details={"purpose": ["Purpose is inactive or belongs to another project."]})
    if t.discipline is not None and t.discipline.project_id != project.id:
        raise DomainError("Invalid discipline.", details={"discipline": ["Discipline belongs to another project."]})
    if not (t.subject or "").strip():
        raise DomainError("Subject is required.", details={"subject": ["This field is required."]})
    # Restricted companies (vendors, subcontractors...) may only work on transmittals that involve their own company.
    visible = policy.visible_company_ids(actor, project.id)
    if visible is not None and not ({t.sender_company_id, t.recipient_company_id} & visible):
        raise DomainError("You can only create transmittals that involve your own company.", code="PERMISSION_DENIED", status_code=403)
    if t.transmittal_number and t.transmittal_type != T.INCOMING:
        from apps.engineering.settings_store import get_settings as eng_settings
        if not eng_settings(project)["allow_manual_numbers"]:
            raise DomainError("Manual transmittal numbers are disabled for this project.", details={"transmittal_number": ["Leave empty to auto-number."]})
    t.number_scope_key = f"in:{t.sender_company_id}" if t.transmittal_type == T.INCOMING else ""


def _require_editable(t):
    if t.status not in EDITABLE_STATUSES:
        raise conflict("Only draft or ready transmittals can be changed; issued transmittals are corrected with a new transmittal.", "TRANSMITTAL_NOT_EDITABLE")


def _save_unique(t, **kw):
    try:
        with transaction.atomic():
            t.save(**kw)
    except IntegrityError:
        raise conflict("A transmittal with this number already exists.", "DUPLICATE_TRANSMITTAL_NUMBER", "transmittal_number")


# ================================================================== header
@transaction.atomic
def create_transmittal(*, actor, project, data, request=None):
    data = {k: v for k, v in data.items() if k in WRITABLE}
    data["transmittal_number"] = (data.get("transmittal_number") or "").strip()
    if data.get("transmittal_type", T.OUTGOING) != T.INCOMING and data.get("sender_user") is None:
        companies = actor_company_ids(actor, project)
        if data.get("sender_company") is not None and data["sender_company"].id in companies:
            data["sender_user"] = actor
    t = Transmittal(project=project, created_by=actor, **data)
    _validate_header(actor, project, t)
    _save_unique(t)
    _record("transmittal.created", t, actor, request, new=audit.snapshot(t, HEADER_FIELDS))
    return t


@transaction.atomic
def update_transmittal(*, actor, transmittal, data, request=None):
    t = Transmittal.objects.select_for_update().get(pk=transmittal.pk)
    _require_editable(t)
    old = audit.snapshot(t, HEADER_FIELDS)
    for k, v in data.items():
        if k in WRITABLE:
            setattr(t, k, (v or "").strip() if k == "transmittal_number" else v)
    _validate_header(actor, t.project, t)
    _save_unique(t)
    _record("transmittal.updated", t, actor, request, old=old, new=audit.snapshot(t, HEADER_FIELDS))
    return t


@transaction.atomic
def delete_draft(*, actor, transmittal, request=None):
    t = Transmittal.objects.select_for_update().get(pk=transmittal.pk)
    if t.status != S.DRAFT or t.sent_at or t.received_at:
        raise conflict("Only drafts can be deleted; cancel an issued transmittal instead.", "TRANSMITTAL_NOT_DELETABLE")
    t.soft_delete()
    _record("transmittal.deleted", t, actor, request, metadata={"soft_delete": True})


# ================================================================== items
def _check_revision(actor, t, revision, cfg):
    from apps.engineering.selectors import revisions_for
    if not revisions_for(actor, t.project).filter(pk=revision.pk).exists():
        raise DomainError("Unknown document revision.", details={"document_revision": ["Revision not found in this project."]}, status_code=404, code="NOT_FOUND")
    if revision.document.lifecycle_status == "cancelled":
        raise conflict(f"Document {revision.document.document_number} is cancelled.", "DOCUMENT_NOT_ACTIVE")
    if cfg["require_submitted_revision"] and not revision.submitted_at:
        raise conflict(f"Revision {revision.revision_code} of {revision.document.document_number} has not been submitted.", "REVISION_NOT_SUBMITTED")


@transaction.atomic
def add_items(*, actor, transmittal, items, request=None):
    """items: [{"document_revision": DocumentRevision, "item_note": str, "response_due_date": date|None}]"""
    t = Transmittal.objects.select_for_update().get(pk=transmittal.pk)
    _require_editable(t)
    cfg = get_settings(t.project)
    existing_docs = dict(TransmittalItem.objects.filter(transmittal=t).values_list("document_revision__document_id", "document_revision__revision_code"))
    seq = (TransmittalItem.objects.filter(transmittal=t).order_by("-sequence").values_list("sequence", flat=True).first() or 0)
    created = []
    for it in items:
        rev = it["document_revision"]
        _check_revision(actor, t, rev, cfg)
        if rev.document_id in existing_docs:
            raise conflict(f"{rev.document.document_number} is already in this transmittal (revision {existing_docs[rev.document_id]}).",
                           "DUPLICATE_ITEM", "document_revision")
        seq += 1
        existing_docs[rev.document_id] = rev.revision_code
        created.append(TransmittalItem.objects.create(transmittal=t, document_revision=rev, sequence=seq, item_note=it.get("item_note", ""),
                                                      response_due_date=it.get("response_due_date")))
    _record("transmittal.items.added", t, actor, request,
            new={"items": [f"{i.document_revision.document.document_number} rev {i.document_revision.revision_code}" for i in created]})
    return created


@transaction.atomic
def update_item(*, actor, item, data, request=None):
    t = Transmittal.objects.select_for_update().get(pk=item.transmittal_id)
    _require_editable(t)
    old = audit.snapshot(item, ["item_note", "response_due_date"])
    for k in ("item_note", "response_due_date"):
        if k in data:
            setattr(item, k, data[k])
    item.save()
    _record("transmittal.item.updated", t, actor, request, old=old, new=audit.snapshot(item, ["item_note", "response_due_date"]))
    return item


@transaction.atomic
def remove_item(*, actor, item, request=None):
    t = Transmittal.objects.select_for_update().get(pk=item.transmittal_id)
    _require_editable(t)
    label = f"{item.document_revision.document.document_number} rev {item.document_revision.revision_code}"
    item.delete()
    for i, it in enumerate(TransmittalItem.objects.filter(transmittal=t).order_by("sequence"), start=1):
        if it.sequence != i:
            it.sequence = i
            it.save(update_fields=["sequence"])
    _record("transmittal.item.removed", t, actor, request, old={"item": label})


@transaction.atomic
def set_copies(*, actor, transmittal, copies, request=None):
    """copies: [{"company": Company, "user": User|None, "method": str}] replaces the copy list."""
    t = Transmittal.objects.select_for_update().get(pk=transmittal.pk)
    _require_editable(t)
    seen = set()
    for c in copies:
        _active_company(t.project, c["company"], "copies")
        _member_of(t.project, c.get("user"), c["company"], "copies")
        if c["company"].id in seen or c["company"].id == t.recipient_company_id:
            raise DomainError("Each company may appear once and not as the main recipient.", details={"copies": ["Duplicate company."]})
        seen.add(c["company"].id)
    TransmittalCopy.objects.filter(transmittal=t).delete()
    for c in copies:
        TransmittalCopy.objects.create(transmittal=t, company=c["company"], user=c.get("user"), method=c.get("method") or "copy")
    _record("transmittal.copies.set", t, actor, request, new={"copies": [c["company"].company_code for c in copies]})


# ================================================================== lifecycle
def _person(u):
    if u is None:
        return None
    return {"id": str(u.id), "name": (u.get_full_name() or u.username), "email": u.email, "phone": getattr(u, "phone", "")}


def _company(c):
    return {"id": str(c.id), "code": c.company_code, "name": c.name}


def build_snapshot(t):
    """Everything printed on the transmittal, as it is now."""
    project = t.project
    items = (TransmittalItem.objects.filter(transmittal=t).order_by("sequence")
             .select_related("document_revision__document__discipline", "document_revision__document__document_type", "document_revision__issue_status"))
    rows = []
    for it in items:
        rev = it.document_revision
        doc = rev.document
        rows.append({
            "sequence": it.sequence, "document_id": str(doc.id), "revision_id": str(rev.id), "document_number": doc.document_number,
            "title": doc.title, "discipline": doc.discipline.name if doc.discipline else "", "discipline_code": doc.discipline.code if doc.discipline else "",
            "document_type": doc.document_type.name if doc.document_type else "", "document_type_code": doc.document_type.code if doc.document_type else "",
            "revision_code": rev.revision_code, "status": rev.issue_status.code if rev.issue_status else "", "item_note": it.item_note,
            "response_due_date": it.response_due_date.isoformat() if it.response_due_date else None,
        })
    client = project.client_company
    recipient_role = ProjectCompany.objects.filter(project=project, company=t.recipient_company).values_list("project_role", flat=True).first()
    return {
        "project": {"code": project.project_code, "name": project.name, "client": client.name if client else ""},
        "transmittal_number": t.transmittal_number, "transmittal_type": t.transmittal_type,
        "issue_date": t.issue_date.isoformat() if t.issue_date else None,
        "response_due_date": t.response_due_date.isoformat() if t.response_due_date else None,
        "sender_company": _company(t.sender_company), "recipient_company": _company(t.recipient_company), "recipient_role": recipient_role or "",
        "sender_user": _person(t.sender_user), "recipient_user": _person(t.recipient_user), "attention": t.attention,
        "purpose": {"code": t.purpose.code, "name": t.purpose.name, "issue_description": t.purpose.issue_description},
        "discipline": t.discipline.name if t.discipline else "", "subject": t.subject, "message": t.message,
        "revision": {"code": t.revision_code, "issue": t.revision_issue},
        "copies": [{"company": _company(c.company), "user": _person(c.user), "method": c.method} for c in t.copies.select_related("company", "user")],
        "items": rows,
    }


def _allocate_number(t):
    rule = numbering.active_rule(t.project, "transmittal")
    if rule is None:
        raise DomainError("No active transmittal numbering rule; configure one or enter the number manually.", code="NUMBERING_NOT_CONFIGURED", status_code=409)
    if "DISCIPLINE" in (set(numbering.TOKEN_RE.findall(rule.pattern)) | set(rule.sequence_scope or [])) and t.discipline is None:
        raise DomainError("This numbering rule needs a discipline.", details={"discipline": ["Required for auto-numbering."]})
    values = numbering.token_values(t.project, t.discipline, None, None, t.sender_company,
                                    year=(t.issue_date or timezone.localdate()).year)
    exists = lambda n: Transmittal.objects.filter(project=t.project, number_scope_key="", transmittal_number=n).exists()  # noqa: E731
    return numbering.allocate(t.project, rule, values, exists)


def _freeze(t, cfg):
    days = cfg["default_response_days"]
    for it in TransmittalItem.objects.filter(transmittal=t):
        due = it.response_due_date or t.response_due_date or ((t.issue_date + datetime.timedelta(days=days)) if days else None)
        if due != it.response_due_date:
            it.response_due_date = due
            it.save(update_fields=["response_due_date"])
    snap = build_snapshot(t)
    t.snapshot = snap
    for it in TransmittalItem.objects.filter(transmittal=t):
        it.snapshot = next((r for r in snap["items"] if r["revision_id"] == str(it.document_revision_id)), None)
        it.save(update_fields=["snapshot"])


def _check_items(t):
    if not TransmittalItem.objects.filter(transmittal=t).exists():
        raise conflict("Add at least one document before issuing the transmittal.", "TRANSMITTAL_EMPTY")
    cfg = get_settings(t.project)
    for it in TransmittalItem.objects.filter(transmittal=t).select_related("document_revision__document"):
        if it.document_revision.document.deleted_at is not None or it.document_revision.document.lifecycle_status == "cancelled":
            raise conflict(f"Document {it.document_revision.document.document_number} is no longer active.", "DOCUMENT_NOT_ACTIVE")
        if cfg["require_submitted_revision"] and not it.document_revision.submitted_at:
            raise conflict(f"Revision {it.document_revision.revision_code} of {it.document_revision.document.document_number} has not been submitted.",
                           "REVISION_NOT_SUBMITTED")
    return cfg


@transaction.atomic
def mark_ready(*, actor, transmittal, request=None):
    t = Transmittal.objects.select_for_update().get(pk=transmittal.pk)
    if t.status != S.DRAFT:
        raise conflict("Only drafts can be marked ready.", "INVALID_TRANSITION")
    _check_items(t)
    t.status = S.READY
    t.save(update_fields=["status", "updated_at"])
    _record("transmittal.ready", t, actor, request)
    return t


@transaction.atomic
def back_to_draft(*, actor, transmittal, request=None):
    t = Transmittal.objects.select_for_update().get(pk=transmittal.pk)
    if t.status != S.READY:
        raise conflict("Only ready transmittals can go back to draft.", "INVALID_TRANSITION")
    t.status = S.DRAFT
    t.save(update_fields=["status", "updated_at"])
    _record("transmittal.draft", t, actor, request)
    return t


@retry_deadlocks
@transaction.atomic
def send(*, actor, transmittal, request=None):
    t = Transmittal.objects.select_for_update().get(pk=transmittal.pk)
    if t.transmittal_type == T.INCOMING:
        raise conflict("Incoming transmittals are registered, not sent.", "INVALID_TRANSITION")
    if t.status not in EDITABLE_STATUSES:
        raise conflict(f"A {t.status} transmittal cannot be sent.", "INVALID_TRANSITION")
    visible = policy.visible_company_ids(actor, t.project_id)
    if visible is not None and t.sender_company_id not in visible:
        raise DomainError("Only the sender company can issue this transmittal.", code="PERMISSION_DENIED", status_code=403)
    cfg = _check_items(t)
    t.issue_date = t.issue_date or timezone.localdate()
    if not t.transmittal_number:
        t.transmittal_number = _allocate_number(t)
    t.status, t.sent_at = S.SENT, timezone.now()
    _save_unique(t)
    _freeze(t, cfg)
    t.save(update_fields=["snapshot"])
    _record("transmittal.sent", t, actor, request, new={"items": len(t.snapshot["items"]), "recipient": t.recipient_company.company_code})
    _publish("transmittal.sent", t, actor)
    return t


def _publish(name, t, actor):
    publish(name, project=t.project, aggregate_type="transmittal", aggregate_id=t.id, actor=actor, payload={
        "number": t.transmittal_number, "subject": t.subject[:200], "sender": t.sender_company.name, "sender_company_id": str(t.sender_company_id),
        "recipient_company_id": str(t.recipient_company_id), "recipient_user_id": str(t.recipient_user_id) if t.recipient_user_id else "",
        "copy_company_ids": [str(c) for c in t.copies.values_list("company_id", flat=True)],
        "revision_ids": [str(r) for r in t.items.values_list("document_revision_id", flat=True)]})


@transaction.atomic
def register_incoming(*, actor, transmittal, request=None):
    t = Transmittal.objects.select_for_update().get(pk=transmittal.pk)
    if t.transmittal_type != T.INCOMING:
        raise conflict("Only incoming transmittals are registered.", "INVALID_TRANSITION")
    if t.status not in EDITABLE_STATUSES:
        raise conflict(f"A {t.status} transmittal cannot be registered.", "INVALID_TRANSITION")
    if not t.transmittal_number:
        raise DomainError("Enter the sender's transmittal number.", details={"transmittal_number": ["Required for incoming transmittals."]})
    cfg = _check_items(t)
    now = timezone.now()
    t.issue_date = t.issue_date or timezone.localdate()
    t.status, t.received_at, t.received_by = S.RECEIVED, now, actor
    _save_unique(t)
    _freeze(t, cfg)
    t.save(update_fields=["snapshot"])
    _record("transmittal.received", t, actor, request, metadata={"incoming": True})
    return t


@transaction.atomic
def acknowledge(*, actor, transmittal, note="", request=None):
    t = Transmittal.objects.select_for_update().get(pk=transmittal.pk)
    if t.status != S.SENT:
        raise conflict("Only sent transmittals can be acknowledged.", "INVALID_TRANSITION")
    visible = policy.visible_company_ids(actor, t.project_id)
    if visible is not None and t.recipient_company_id not in visible:
        raise DomainError("Only the recipient company can acknowledge this transmittal.", code="PERMISSION_DENIED", status_code=403)
    t.status, t.received_at, t.received_by, t.receipt_note = S.RECEIVED, timezone.now(), actor, note or ""
    t.save(update_fields=["status", "received_at", "received_by", "receipt_note", "updated_at"])
    _record("transmittal.received", t, actor, request, metadata={"note": note})
    _publish("transmittal.received", t, actor)
    return t


@transaction.atomic
def respond_item(*, actor, item, response_code, note="", request=None):
    t = Transmittal.objects.select_for_update().get(pk=item.transmittal_id)
    if t.status not in (S.SENT, S.RECEIVED):
        raise conflict("Responses can only be recorded on sent or received transmittals.", "INVALID_TRANSITION")
    old = {"response_code": item.response_code, "response_note": item.response_note}
    item.response_code, item.response_note, item.responded_at = (response_code or "").strip(), note or "", timezone.now()
    item.save(update_fields=["response_code", "response_note", "responded_at"])
    _record("transmittal.item.responded", t, actor, request, old=old, new={"response_code": item.response_code, "response_note": item.response_note},
            metadata={"document": item.document_revision.document.document_number})
    return item


@transaction.atomic
def close(*, actor, transmittal, request=None):
    t = Transmittal.objects.select_for_update().get(pk=transmittal.pk)
    if t.status != S.RECEIVED:
        raise conflict("Only received transmittals can be closed.", "INVALID_TRANSITION")
    t.status, t.closed_at = S.CLOSED, timezone.now()
    t.save(update_fields=["status", "closed_at", "updated_at"])
    _record("transmittal.closed", t, actor, request)
    return t


@transaction.atomic
def cancel(*, actor, transmittal, reason="", request=None):
    from apps.projects.policy import has_permission
    t = Transmittal.objects.select_for_update().get(pk=transmittal.pk)
    if t.status in (S.RECEIVED, S.CLOSED, S.CANCELLED):
        raise conflict(f"A {t.status} transmittal cannot be cancelled.", "INVALID_TRANSITION")
    if t.status == S.SENT:
        if not has_permission(actor, t.project_id, "transmittal.close"):
            raise DomainError("Cancelling an issued transmittal needs the transmittal.close permission.", code="PERMISSION_DENIED", status_code=403)
        if not (reason or "").strip():
            raise DomainError("A reason is required to cancel an issued transmittal.", details={"reason": ["This field is required."]})
    old_status = t.status
    t.status, t.cancelled_at, t.cancel_reason = S.CANCELLED, timezone.now(), reason or ""
    t.save(update_fields=["status", "cancelled_at", "cancel_reason", "updated_at"])
    _record("transmittal.cancelled", t, actor, request, old={"status": old_status}, metadata={"reason": reason})
    return t


# ================================================================== distribution matrix
DIST_FIELDS = ["company", "user", "discipline", "document_type", "package", "distribution_method", "priority", "is_active", "note"]


def _validate_rule(project, r):
    _active_company(project, r.company, "company")
    _member_of(project, r.user, r.company, "user")
    for f in ("discipline", "document_type", "package"):
        v = getattr(r, f)
        if v is not None and v.project_id != project.id:
            raise DomainError(f"Invalid {f}.", details={f: ["Belongs to another project."]})


@transaction.atomic
def save_rule(*, actor, project, data, rule=None, request=None):
    old = audit.snapshot(rule, DIST_FIELDS) if rule else None
    rule = rule or DistributionRule(project=project)
    for k, v in data.items():
        if k in DIST_FIELDS:
            setattr(rule, k, v)
    _validate_rule(project, rule)
    rule.save()
    audit.record(action="distribution.rule.updated" if old else "distribution.rule.created", entity_type="distribution_rule", entity_id=rule.id,
                 actor=actor, project=project, old=old, new=audit.snapshot(rule, DIST_FIELDS), request=request)
    return rule


@transaction.atomic
def delete_rule(*, actor, rule, request=None):
    audit.record(action="distribution.rule.deleted", entity_type="distribution_rule", entity_id=rule.id, actor=actor, project=rule.project,
                 old=audit.snapshot(rule, DIST_FIELDS), request=request)
    rule.delete()


def suggest_recipients(project, revisions, exclude_company_ids=()):
    """For the given revisions: which companies/users the matrix says should receive them, and how.

    A rule matches a document when each of its discipline/type/package is empty or equal. Per company the highest-priority
    matching rule decides the method (ties: official > copy > information)."""
    rank = {"official": 3, "copy": 2, "information": 1}
    rules = list(DistributionRule.objects.filter(project=project, is_active=True).select_related("company", "user"))
    out = {}
    for rev in revisions:
        doc = rev.document
        for r in rules:
            if r.company_id in exclude_company_ids:
                continue
            if any(getattr(r, f + "_id") is not None and getattr(r, f + "_id") != getattr(doc, f + "_id") for f in ("discipline", "document_type", "package")):
                continue
            cur = out.get(r.company_id)
            key = (r.priority, rank[r.distribution_method])
            if cur is None or key > cur["_key"]:
                users = cur["users"] if cur else set()
                cur = {"_key": key, "company": r.company, "method": r.distribution_method, "users": users, "documents": cur["documents"] if cur else set()}
                out[r.company_id] = cur
            if r.user_id:
                cur["users"].add(r.user)
            cur["documents"].add(doc.document_number)
    result = []
    for c in sorted(out.values(), key=lambda x: (-rank[x["method"]], x["company"].name)):
        result.append({"company": _company(c["company"]), "method": c["method"],
                       "users": [_person(u) for u in sorted(c["users"], key=lambda u: u.username)], "documents": sorted(c["documents"])})
    return result


# ================================================================== settings, purposes, branding
@transaction.atomic
def update_settings(*, actor, project, patch, request=None):
    validate_patch(patch)
    old = get_settings(project)
    project.settings = {**(project.settings or {}), "transmittals": {**(project.settings or {}).get("transmittals", {}), **patch}}
    project.save(update_fields=["settings", "updated_at"])
    audit.record(action="transmittal.settings.updated", entity_type="project", entity_id=project.id, actor=actor, project=project,
                 old=old, new=get_settings(project), request=request)
    return get_settings(project)


@transaction.atomic
def save_purpose(*, actor, project, data, purpose=None, request=None):
    fields = ["code", "name", "issue_description", "is_active", "sort_order"]
    old = audit.snapshot(purpose, fields) if purpose else None
    if purpose is not None:
        data = {k: v for k, v in data.items() if k != "code"}  # codes are identifiers
    purpose = purpose or TransmittalPurpose(project=project)
    for k, v in data.items():
        if k in fields:
            setattr(purpose, k, v)
    try:
        with transaction.atomic():
            purpose.save()
    except IntegrityError:
        raise conflict("A purpose with this code already exists in the project.", "CONFLICT", "code")
    audit.record(action="transmittal.purpose.updated" if old else "transmittal.purpose.created", entity_type="transmittal_purpose",
                 entity_id=purpose.id, actor=actor, project=project, old=old, new=audit.snapshot(purpose, fields), request=request)
    return purpose


def seed_transmittal_defaults(project):
    """Idempotent: standard purposes and the transmittal numbering rule (like the sample form: TR-001)."""
    made = {"purposes": 0, "numbering_rules": 0}
    for i, (code, name, desc) in enumerate(defaults.PURPOSES):
        _, created = TransmittalPurpose.objects.get_or_create(project=project, code=code, defaults={"name": name, "issue_description": desc, "sort_order": i})
        made["purposes"] += int(created)
    if not NumberingRule.objects.filter(project=project, entity_type="transmittal").exists():
        NumberingRule.objects.create(project=project, entity_type="transmittal", **defaults.NUMBERING)
        made["numbering_rules"] = 1
    return made


def _validate_image(upload):
    name = storage.clean_filename(upload.name)
    ext = storage.extension(name)
    if ext not in defaults.BRANDING_EXTENSIONS:
        raise DomainError("Use a PNG or JPEG image.", details={"file": ["Use a PNG or JPEG image."]}, code="FILE_TYPE_NOT_ALLOWED")
    if upload.size > defaults.BRANDING_MAX_BYTES:
        raise DomainError("Image is too large.", details={"file": ["Maximum size is 2 MB."]}, code="FILE_TOO_LARGE", status_code=413)
    head = upload.read(8)
    upload.seek(0)
    if not head.startswith(defaults.BRANDING_EXTENSIONS[ext]):
        raise DomainError("File content does not match its extension.", details={"file": [f"Content is not a valid .{ext} file."]}, code="FILE_CONTENT_MISMATCH")
    return name, ("image/png" if ext == "png" else "image/jpeg")


@transaction.atomic
def upload_branding(*, actor, project, kind, upload, user=None, request=None):
    name, mime = _validate_image(upload)
    key = storage.save(project.id, upload)
    try:
        old = BrandingAsset.objects.filter(project=project, kind=kind, scope=str(user.id) if user else "").first()
        if old is not None:
            storage.delete_quietly(old.storage_key)
            old.delete()
        asset = BrandingAsset.objects.create(project=project, kind=kind, user=user, storage_key=key, mime_type=mime, original_filename=name, uploaded_by=actor)
    except Exception:
        storage.delete_quietly(key)
        raise
    audit.record(action="branding.uploaded", entity_type="branding_asset", entity_id=asset.id, actor=actor, project=project, request=request,
                 new={"kind": kind, "filename": name, "user": str(user.id) if user else None})
    return asset


@transaction.atomic
def delete_branding(*, actor, asset, request=None):
    storage.delete_quietly(asset.storage_key)
    audit.record(action="branding.deleted", entity_type="branding_asset", entity_id=asset.id, actor=actor, project=asset.project, request=request,
                 old={"kind": asset.kind, "filename": asset.original_filename})
    asset.delete()
