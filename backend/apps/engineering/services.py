"""Application services for the engineering core. Every write: one transaction + its audit record."""
import functools
import random
import time

from django.db import OperationalError, connection, IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit import service as audit
from apps.core.exceptions import DomainError
from apps.projects.models import ProjectCompany
from apps.smartcore.events import publish

from . import defaults, numbering, revision_rules, storage
from .models import (Attachment, Discipline, Document, DocumentRevision, DocumentStatus, DocumentStatusHistory, DocumentType,
                     NumberingRule, ProjectPackage)
from .settings_store import get_settings, merged_for_storage, validate_patch

DOC_FIELDS = ["document_number", "title", "package", "discipline", "document_type", "originator_company", "responsible_company",
              "planned_date", "forecast_date", "actual_date", "document_priority", "document_weight", "lifecycle_status", "metadata"]
REV_FIELDS = ["revision_code", "revision_sequence", "revision_type", "revision_date", "description", "change_summary"]


def retry_deadlocks(fn, attempts=5):
    """Retry a whole service call when InnoDB picks it as a deadlock/lock-wait victim (the transaction is rolled back).
    Only possible at the outermost level; inside an outer transaction the error is re-raised."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        for attempt in range(attempts):
            try:
                return fn(*args, **kwargs)
            except OperationalError as exc:
                retryable = exc.args and exc.args[0] in (1213, 1205)
                if not retryable or connection.in_atomic_block or attempt == attempts - 1:
                    raise
                time.sleep(random.uniform(0.01, 0.05) * (attempt + 1))
    return wrapper


def conflict(message, code="CONFLICT", field=None):
    return DomainError(message, details={field: [message]} if field else {}, code=code, status_code=409)


def _scope_key(project, package):
    return str(package.id) if (get_settings(project)["numbering_scope"] == "package" and package) else ""


def _initial_status(project):
    code = get_settings(project)["initial_status_code"]
    status = DocumentStatus.objects.filter(project=project, code=code, is_active=True).first()
    if status is None:
        raise DomainError(f"Initial status '{code}' does not exist or is inactive; fix it in engineering settings.",
                          code="INITIAL_STATUS_MISSING", status_code=409)
    return status


def _require_project_company(project, company, field):
    if not ProjectCompany.objects.filter(project=project, company=company, is_active=True).exists():
        raise DomainError("Company is not an active participant of this project.", details={field: ["Company is not an active participant of this project."]})


def _validate_refs(project, data):
    d = {k: v for k, v in data.items() if v is not None}  # empty classification fields are allowed (legacy imports)
    if "discipline" in d and (d["discipline"].project_id != project.id or not d["discipline"].is_active):
        raise DomainError("Invalid discipline.", details={"discipline": ["Discipline is inactive or belongs to another project."]})
    if "document_type" in d and (d["document_type"].project_id != project.id or not d["document_type"].is_active):
        raise DomainError("Invalid document type.", details={"document_type": ["Document type is inactive or belongs to another project."]})
    pkg = d.get("package")
    if pkg is not None and (pkg.project_id != project.id or not pkg.is_active):
        raise DomainError("Invalid package.", details={"package": ["Package is inactive or belongs to another project."]})
    for f in ("originator_company", "responsible_company"):
        if f in d:
            _require_project_company(project, d[f], f)
    # A document type's discipline is only its usual/default discipline: any discipline may use any type (e.g. a safety P&ID,
    # discipline SF with type PID). Changed in Phase 4 at the user's request.


def _check_required_metadata(doc_type, metadata):
    missing = [k for k in (doc_type.required_metadata or []) if not str((metadata or {}).get(k, "")).strip()]
    if missing:
        raise DomainError("Required metadata is missing.", details={"metadata": [f"Required for this document type: {missing}"]})


# ================================================================== documents
@retry_deadlocks
@transaction.atomic
def create_document(*, actor, project, data, revision_code=None, request=None, allow_manual=False, enforce_metadata=True, initial_status=None):
    data = dict(data)
    _validate_refs(project, data)
    dtype = data.get("document_type")
    if enforce_metadata and dtype is not None:
        _check_required_metadata(dtype, data.get("metadata"))
    cfg = get_settings(project)
    package = data.get("package")
    key = _scope_key(project, package)
    exists = lambda n: Document.objects.filter(project=project, number_scope_key=key, document_number=n).exists()  # noqa: E731

    number = (data.pop("document_number", "") or "").strip()
    if number:
        if not (cfg["allow_manual_numbers"] or allow_manual):
            raise DomainError("Manual document numbers are disabled for this project.", details={"document_number": ["Leave empty to auto-number."]})
        if exists(number):
            raise conflict("A document with this number already exists.", "DUPLICATE_DOCUMENT_NUMBER", "document_number")
    else:
        rule = numbering.active_rule(project)
        if rule is None:
            raise DomainError("No active numbering rule; provide a document number or configure numbering.", code="NUMBERING_NOT_CONFIGURED", status_code=409)
        missing = numbering.missing_values(rule, data.get("discipline"), dtype, data.get("originator_company"))
        if missing:
            raise DomainError("These fields are needed to auto-number the document.", details={f: ["Required for auto-numbering."] for f in missing})
        values = numbering.token_values(project, data.get("discipline"), dtype, package, data.get("originator_company"))
        number = numbering.allocate(project, rule, values, exists)

    if data.get("document_weight") is None:
        data.pop("document_weight", None)
        if dtype is not None:
            data["document_weight"] = dtype.default_weight
    doc = Document(project=project, document_number=number, number_scope_key=key, created_by=actor, updated_by=actor,
                   **{k: v for k, v in data.items() if k in DOC_FIELDS and k != "document_number"})
    try:
        with transaction.atomic():
            doc.save()
    except IntegrityError:
        raise conflict("A document with this number already exists.", "DUPLICATE_DOCUMENT_NUMBER", "document_number")

    rev = _create_revision_row(doc, actor, {"revision_code": revision_code}, initial=True, status=initial_status)
    audit.record(action="document.created", entity_type="document", entity_id=doc.id, actor=actor, project=project, request=request,
                 new={**audit.snapshot(doc, DOC_FIELDS), "initial_revision": rev.revision_code})
    publish("document.created", project=project, aggregate_type="document", aggregate_id=doc.id, actor=actor,
            payload={"document_number": doc.document_number})
    return doc


@transaction.atomic
def update_document(*, actor, document, data, request=None):
    data = dict(data)
    data.pop("document_number", None)
    if document.lifecycle_status in ("cancelled", "archived") and set(data) - {"lifecycle_status"}:
        raise conflict("A cancelled or archived document can only change its lifecycle status.", "DOCUMENT_NOT_EDITABLE")
    _validate_refs(document.project, data)
    old = audit.snapshot(document, DOC_FIELDS)
    for k, v in data.items():
        if k in DOC_FIELDS:
            setattr(document, k, v)
    if document.document_type is not None and ("document_type" in data or "metadata" in data):
        _check_required_metadata(document.document_type, document.metadata)
    if "package" in data:
        document.number_scope_key = _scope_key(document.project, data["package"]) if get_settings(document.project)["numbering_scope"] == "package" else ""
    document.updated_by = actor
    try:
        with transaction.atomic():
            document.save()
    except IntegrityError:
        raise conflict("Changing the package would duplicate an existing document number.", "DUPLICATE_DOCUMENT_NUMBER", "package")
    audit.record(action="document.updated", entity_type="document", entity_id=document.id, actor=actor, project=document.project,
                 old=old, new=audit.snapshot(document, DOC_FIELDS), request=request)
    return document


@transaction.atomic
def delete_document(*, actor, document, request=None):
    revs = DocumentRevision.objects.filter(document=document)
    if revs.filter(Q(submitted_at__isnull=False) | Q(closed_at__isnull=False)).exists() or \
            DocumentStatusHistory.objects.filter(document_revision__in=revs).count() > revs.count():
        raise conflict("This document has been issued; cancel it instead of deleting it.", "DOCUMENT_HAS_HISTORY")
    document.soft_delete()
    audit.record(action="document.deleted", entity_type="document", entity_id=document.id, actor=actor, project=document.project,
                 metadata={"soft_delete": True, "document_number": document.document_number}, request=request)


# ================================================================== revisions
def _record_status(revision, old, new, actor, reason=""):
    return DocumentStatusHistory.objects.create(document_revision=revision, old_status=old, new_status=new, changed_by=actor, reason=reason)


def _create_revision_row(document, actor, data, initial=False, status=None):
    project = document.project
    rules = get_settings(project)["revision_rules"]
    last = DocumentRevision.objects.filter(document=document).order_by("-revision_sequence").first()
    if last is not None and rules["require_previous_closed"] and not last.is_closed:
        raise conflict(f"Revision {last.revision_code} must be closed before a new revision can be created.", "REVISION_RESTRICTED")
    code = (data.get("revision_code") or "").strip() or revision_rules.next_code(rules, last.revision_code if last else None)
    status = status or _initial_status(project)
    try:
        with transaction.atomic():
            rev = DocumentRevision.objects.create(
                document=document, revision_code=code, revision_sequence=(last.revision_sequence + 1) if last else 1,
                revision_type=data.get("revision_type") or "internal", revision_date=data.get("revision_date") or timezone.localdate(),
                description=data.get("description", ""), change_summary=data.get("change_summary", ""),
                issue_status=status, created_by=actor)
    except IntegrityError:
        raise conflict(f"Revision {code} already exists for this document.", "DUPLICATE_REVISION", "revision_code")
    _record_status(rev, None, status, actor, "Revision created")
    document.current_revision, document.current_status = rev, status
    document.save(update_fields=["current_revision", "current_status", "updated_at"])
    return rev


@transaction.atomic
def create_revision(*, actor, document, data, request=None):
    if document.lifecycle_status != "active":
        raise conflict("Revisions can only be created for active documents.", "DOCUMENT_NOT_ACTIVE")
    rev = _create_revision_row(document, actor, data)
    audit.record(action="document.revision.created", entity_type="document_revision", entity_id=rev.id, actor=actor,
                 project=document.project, request=request,
                 new={"document": document.document_number, "revision_code": rev.revision_code, "revision_sequence": rev.revision_sequence})
    return rev


def _open_revision(rev):
    if rev.is_closed:
        raise conflict(f"Revision {rev.revision_code} is closed and cannot be modified.", "REVISION_CLOSED")


@transaction.atomic
def update_revision(*, actor, revision, data, request=None):
    _open_revision(revision)
    old = audit.snapshot(revision, ["revision_type", "revision_date", "description", "change_summary"])
    for k in ("revision_type", "revision_date", "description", "change_summary"):
        if k in data:
            setattr(revision, k, data[k])
    revision.save()
    audit.record(action="document.revision.updated", entity_type="document_revision", entity_id=revision.id, actor=actor,
                 project=revision.document.project, old=old,
                 new=audit.snapshot(revision, ["revision_type", "revision_date", "description", "change_summary"]), request=request)
    return revision


@transaction.atomic
def submit_revision(*, actor, revision, request=None):
    _open_revision(revision)
    project = revision.document.project
    if revision.submitted_at:
        raise conflict("Revision has already been submitted.", "REVISION_ALREADY_SUBMITTED")
    if get_settings(project)["require_attachment_on_submit"] and not Attachment.objects.filter(document_revision=revision).exists():
        raise DomainError("Attach at least one file before submitting.", code="ATTACHMENT_REQUIRED", status_code=409)
    revision.submitted_at = timezone.now()
    revision.save(update_fields=["submitted_at"])
    audit.record(action="document.revision.submitted", entity_type="document_revision", entity_id=revision.id, actor=actor,
                 project=project, new={"revision_code": revision.revision_code}, request=request)
    _revision_event("document.revision.submitted", revision, actor)
    # Phase 4: an active auto-start workflow for this document type starts in the same transaction (tasks visible immediately).
    from apps.workflow.services import start_if_configured  # lazy: workflow depends on engineering
    start_if_configured(actor=actor, project=project, entity_type="document_revision", entity=revision,
                        document_type_id=revision.document.document_type_id, request=request)
    return revision


def _revision_event(name, revision, actor, **extra):
    d = revision.document
    publish(name, project=d.project, aggregate_type="document_revision", aggregate_id=revision.id, actor=actor,
            payload={"document_id": str(d.id), "document_number": d.document_number, "revision_code": revision.revision_code,
                     "entity": f"{d.document_number} Rev {revision.revision_code}", **extra})


@transaction.atomic
def close_revision(*, actor, revision, request=None):
    _open_revision(revision)
    from apps.workflow.services import cancel_running_for  # lazy
    cancel_running_for("document_revision", revision.id, actor, "Revision closed")
    revision.closed_at = timezone.now()
    revision.save(update_fields=["closed_at"])
    audit.record(action="document.revision.closed", entity_type="document_revision", entity_id=revision.id, actor=actor,
                 project=revision.document.project, new={"revision_code": revision.revision_code}, request=request)
    return revision


@transaction.atomic
def change_status(*, actor, revision, new_status, reason="", request=None):
    _open_revision(revision)
    from apps.workflow.settings_store import get_settings as workflow_settings  # lazy
    if new_status.requires_workflow and workflow_settings(revision.document.project)["block_manual_workflow_status"]:
        raise conflict(f"Status {new_status.code} can only be set by a workflow result.", "WORKFLOW_REQUIRED")
    document = revision.document
    if new_status.project_id != document.project_id or not new_status.is_active:
        raise DomainError("Invalid status.", details={"status": ["Status is inactive or belongs to another project."]})
    current = revision.issue_status
    if current is not None:
        if current.id == new_status.id:
            raise DomainError("Revision already has this status.", details={"status": ["Revision already has this status."]})
        if current.is_terminal:
            raise conflict(f"Status {current.code} is terminal and cannot be changed.", "INVALID_TRANSITION")
        if not current.allowed_next.filter(pk=new_status.pk).exists():
            raise conflict(f"Transition {current.code} -> {new_status.code} is not allowed.", "INVALID_TRANSITION")
    _record_status(revision, current, new_status, actor, reason)
    revision.issue_status = new_status
    revision.save(update_fields=["issue_status"])
    if document.current_revision_id == revision.id:
        document.current_status = new_status
        document.save(update_fields=["current_status", "updated_at"])
    audit.record(action="document.status.changed", entity_type="document_revision", entity_id=revision.id, actor=actor,
                 project=document.project, old={"status": current.code if current else None}, new={"status": new_status.code},
                 metadata={"reason": reason, "document": document.document_number}, request=request)
    _revision_event("document.status.changed", revision, actor, old=current.code if current else None, new=new_status.code)
    return revision


def apply_workflow_result(*, revision, outcome, status_code, actor, reason):
    """Called by the workflow engine when a review finishes: stores the result and, if the workflow maps the result to a status,
    sets it. The configured mapping is authoritative, so the manual transition graph is not applied; terminal statuses stay final."""
    revision.review_result = outcome or ""
    fields = ["review_result"]
    if status_code and not revision.is_closed:
        status = DocumentStatus.objects.filter(project=revision.document.project, code=status_code, is_active=True).first()
        current = revision.issue_status
        if status is not None and (current is None or (current.id != status.id and not current.is_terminal)):
            _record_status(revision, current, status, actor, reason)
            revision.issue_status = status
            revision.review_status = status
            fields += ["issue_status", "review_status"]
            d = revision.document
            if d.current_revision_id == revision.id:
                d.current_status = status
                d.save(update_fields=["current_status", "updated_at"])
            audit.record(action="document.status.changed", entity_type="document_revision", entity_id=revision.id, actor=actor,
                         project=d.project, old={"status": current.code if current else None}, new={"status": status.code},
                         metadata={"reason": reason, "document": d.document_number, "by_workflow": True})
    revision.save(update_fields=fields)
    _revision_event("document.revision.reviewed", revision, actor, result=outcome or "", status=revision.issue_status.code if revision.issue_status else None)


# ================================================================== attachments
@transaction.atomic
def add_attachment(*, actor, revision, upload, description="", is_primary=False, request=None):
    _open_revision(revision)
    document = revision.document
    project = document.project
    name, ext = storage.validate_upload(upload, get_settings(project)["attachments"], document.document_type.allowed_file_types)
    storage.scan(upload)
    digest = storage.checksum(upload)
    key = storage.save(project.id, upload)
    try:
        if is_primary:
            Attachment.objects.filter(document_revision=revision, is_primary=True).update(is_primary=False)
        att = Attachment.objects.create(
            project=project, document_revision=revision, entity_type="document_revision", entity_id=revision.id,
            original_filename=name, stored_filename=key.rsplit("/", 1)[-1], storage_key=key, mime_type=storage.guess_mime(name),
            file_size=upload.size, checksum=digest, uploaded_by=actor, description=description, is_primary=is_primary)
        audit.record(action="attachment.uploaded", entity_type="attachment", entity_id=att.id, actor=actor, project=project, request=request,
                     new={"filename": name, "size": upload.size, "sha256": digest, "revision": revision.revision_code, "document": document.document_number})
    except Exception:
        storage.delete_quietly(key)  # no orphan file if the DB write fails
        raise
    return att


@transaction.atomic
def delete_attachment(*, actor, attachment, request=None):
    revision = attachment.document_revision
    if revision is not None:
        _open_revision(revision)
    attachment.soft_delete()  # file stays in storage until a retention policy is defined (see TODO)
    audit.record(action="attachment.deleted", entity_type="attachment", entity_id=attachment.id, actor=actor, project=attachment.project,
                 metadata={"soft_delete": True, "filename": attachment.original_filename}, request=request)


# ================================================================== configuration
CONFIG_ENTITY = {Discipline: "discipline", DocumentType: "document_type", ProjectPackage: "package", DocumentStatus: "document_status",
                 NumberingRule: "numbering_rule"}


def _cfg_snapshot(obj):
    fields = [f.name for f in obj._meta.concrete_fields if f.name not in ("id", "project", "created_at", "updated_at")]
    snap = audit.snapshot(obj, fields)
    if isinstance(obj, DocumentStatus) and obj.pk:
        snap["allowed_next"] = sorted(obj.allowed_next.values_list("code", flat=True))
    return snap


def _check_status_links(project, linked):
    for s in linked:
        if s.project_id != project.id:
            raise DomainError("Invalid status transition target.", details={"allowed_next": ["Status belongs to another project."]})


def _validate_numbering(data, instance=None):
    pattern = data.get("pattern", instance.pattern if instance else "")
    scope = data.get("sequence_scope", instance.sequence_scope if instance else [])
    padding = data.get("sequence_padding", instance.sequence_padding if instance else 4)
    numbering.validate_rule(pattern, scope, padding)
    if data.get("entity_type", instance.entity_type if instance else "document") == "transmittal":
        from apps.transmittals.defaults import NUMBERING_TOKENS
        bad = sorted((set(numbering.TOKEN_RE.findall(pattern)) | set(scope)) - NUMBERING_TOKENS)
        if bad:
            raise DomainError("These tokens cannot be used for transmittal numbers.", details={"pattern": [f"Not allowed for transmittals: {bad}"]})


@transaction.atomic
def config_create(*, actor, project, model, data, request=None):
    data = dict(data)
    linked = data.pop("allowed_next", None)
    if model is NumberingRule:
        _validate_numbering(data)
    if model is DocumentType and data.get("discipline") is not None and data["discipline"].project_id != project.id:
        raise DomainError("Invalid discipline.", details={"discipline": ["Discipline belongs to another project."]})
    obj = model(project=project, **data)
    try:
        with transaction.atomic():
            obj.save()
    except IntegrityError:
        raise conflict("An item with this code already exists in the project.", "CONFLICT", "code")
    if linked is not None:
        _check_status_links(project, linked)
        obj.allowed_next.set(linked)
    if model is NumberingRule and obj.is_active:
        NumberingRule.objects.filter(project=project, entity_type=obj.entity_type, is_active=True).exclude(pk=obj.pk).update(is_active=False)
    audit.record(action=f"{CONFIG_ENTITY[model]}.created", entity_type=CONFIG_ENTITY[model], entity_id=obj.id, actor=actor,
                 project=project, new=_cfg_snapshot(obj), request=request)
    return obj


@transaction.atomic
def config_update(*, actor, obj, data, request=None):
    model, project = type(obj), obj.project
    data = dict(data)
    linked = data.pop("allowed_next", None)
    data.pop("code", None) if model is not NumberingRule else None  # codes are identifiers referenced by imports/numbering
    if model is NumberingRule:
        _validate_numbering(data, obj)
    old = _cfg_snapshot(obj)
    for k, v in data.items():
        setattr(obj, k, v)
    obj.save()
    if linked is not None:
        _check_status_links(project, linked)
        obj.allowed_next.set(linked)
    if model is NumberingRule and obj.is_active:
        NumberingRule.objects.filter(project=project, entity_type=obj.entity_type, is_active=True).exclude(pk=obj.pk).update(is_active=False)
    audit.record(action=f"{CONFIG_ENTITY[model]}.updated", entity_type=CONFIG_ENTITY[model], entity_id=obj.id, actor=actor,
                 project=project, old=old, new=_cfg_snapshot(obj), request=request)
    return obj


@transaction.atomic
def update_engineering_settings(*, actor, project, patch, request=None):
    validate_patch(patch)
    old = get_settings(project)
    project.settings = {**(project.settings or {}), "engineering": merged_for_storage(project, patch)}
    project.save(update_fields=["settings", "updated_at"])
    audit.record(action="engineering.settings.updated", entity_type="project", entity_id=project.id, actor=actor, project=project,
                 old=old, new=get_settings(project), request=request)
    return get_settings(project)


@transaction.atomic
def seed_project_defaults(project, actor=None):
    """Idempotent: creates the standard disciplines, document types, statuses (+ transitions) and numbering rule."""
    made = {"disciplines": 0, "document_types": 0, "statuses": 0, "numbering_rules": 0}
    disc = {}
    for i, (code, name) in enumerate(defaults.DISCIPLINES):
        obj, created = Discipline.objects.get_or_create(project=project, code=code, defaults={"name": name, "sort_order": i})
        disc[code], made["disciplines"] = obj, made["disciplines"] + int(created)
    for code, name, dcode in defaults.DOCUMENT_TYPES:
        _, created = DocumentType.objects.get_or_create(project=project, code=code, defaults={"name": name, "discipline": disc.get(dcode)})
        made["document_types"] += int(created)
    st = {}
    for i, (code, name, cat, terminal, color, progress) in enumerate(defaults.STATUSES):
        obj, created = DocumentStatus.objects.get_or_create(project=project, code=code, defaults={
            "name": name, "category": cat, "is_terminal": terminal, "color": color, "progress_contribution": progress, "sort_order": i})
        st[code], made["statuses"] = obj, made["statuses"] + int(created)
        if created:
            pass
    for code, nxt in defaults.TRANSITIONS.items():
        if st[code].allowed_next.count() == 0 and made["statuses"]:
            st[code].allowed_next.set([st[c] for c in nxt])
    if not NumberingRule.objects.filter(project=project, entity_type="document").exists():
        NumberingRule.objects.create(project=project, entity_type="document", **defaults.NUMBERING)
        made["numbering_rules"] = 1
    from apps.transmittals.services import seed_transmittal_defaults  # lazy: transmittals depend on engineering
    made.update({f"transmittal_{k}": v for k, v in seed_transmittal_defaults(project).items()})
    from apps.workflow.services import seed_workflow_templates  # lazy
    made.update(seed_workflow_templates(project, actor))
    if actor is not None or any(made.values()):
        audit.record(action="engineering.defaults.seeded", entity_type="project", entity_id=project.id, actor=actor, project=project, metadata=made)
    return made
