"""Procurement application services. Every write: one transaction, an audit record and (where useful) an outbox event."""
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from apps.audit import service as audit
from apps.core.exceptions import DomainError
from apps.engineering import numbering
from apps.engineering.models import NumberingRule
from apps.engineering.services import conflict, create_document, retry_deadlocks
from apps.projects.models import ProjectCompany, ProjectMembership
from apps.smartcore.events import publish

from .models import (ExpeditingNote, Material, MaterialRequisition, MRItem, MRStatus, MTOItem, POMilestone, PurchaseOrder, PurchasePackage,
                     VendorDocument, VendorDocumentStatus)

ENTITY = {PurchasePackage: "purchase_package", Material: "material", MaterialRequisition: "material_requisition", PurchaseOrder: "purchase_order",
          VendorDocument: "vendor_document", MTOItem: "mto_item", POMilestone: "po_milestone"}


def _fields(obj):
    return [f.name for f in obj._meta.concrete_fields if f.name not in ("id", "project", "created_at", "updated_at", "created_by")]


def _audit(action, obj, actor, project, request=None, old=None):
    audit.record(action=action, entity_type=ENTITY.get(type(obj), type(obj).__name__.lower()), entity_id=obj.id, actor=actor, project=project,
                 request=request, old=old, new=audit.snapshot(obj, _fields(obj)))


def _check_refs(project, data):
    """Every referenced object must belong to the project; companies must be active participants; users must be members."""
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
        elif name == "documentrevision":
            if value.document.project_id != project.id:
                raise DomainError("Invalid reference.", details={key: ["Belongs to another project."]})
        elif hasattr(value, "project_id") and value.project_id != project.id:
            raise DomainError("Invalid reference.", details={key: ["Belongs to another project."]})


def _save(obj, unique_msg, field):
    try:
        with transaction.atomic():
            obj.save()
    except IntegrityError:
        raise conflict(unique_msg, "DUPLICATE", field)
    return obj


@transaction.atomic
def save_simple(*, actor, project, model, data, obj=None, request=None, unique_field=None):
    """Create or update a package / material / PO / VDRL row."""
    data = dict(data)
    _check_refs(project, data)
    if obj is None:
        obj = model(project=project, created_by=actor, **data)
        action = "created"
        old = None
    else:
        old = audit.snapshot(obj, _fields(obj))
        for k, v in data.items():
            setattr(obj, k, v)
        action = "updated"
    _save(obj, f"This {unique_field or 'number'} is already used in this project.", unique_field or "number")
    _audit(f"{ENTITY[model]}.{action}", obj, actor, project, request, old)
    return obj


# ================================================================== MTO
@transaction.atomic
def add_mto(*, actor, project, data, request=None):
    data = dict(data)
    _check_refs(project, data)
    m = data["material"]
    if m.status == "obsolete":
        raise conflict("The material is obsolete.", "MATERIAL_OBSOLETE")
    data.setdefault("unit", m.unit)
    if not data.get("unit"):
        data["unit"] = m.unit
    item = MTOItem.objects.create(project=project, created_by=actor, **data)
    _audit("mto_item.created", item, actor, project, request)
    publish("material.updated", project=project, aggregate_type="material", aggregate_id=m.id, actor=actor, payload={"material_code": m.material_code})
    return item


@transaction.atomic
def delete_mto(*, actor, item, request=None):
    audit.record(action="mto_item.deleted", entity_type="mto_item", entity_id=item.id, actor=actor, project=item.project, request=request,
                 old=audit.snapshot(item, _fields(item)))
    item.delete()


def _dec(v):
    try:
        d = Decimal(str(v).strip().replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
    return d if d >= 0 else None


MTO_COLUMNS = ["material_code", "description", "unit", "quantity", "material_type", "tag_number", "discipline", "package", "document_number",
               "source_reference", "remarks"]


def import_mto(*, actor, project, rows, dry_run=True, request=None):
    """Bulk MTO import (all-or-nothing). Each row adds an MTO line; unknown material codes are created from the row's description/unit.
    rows: list of dicts keyed by MTO_COLUMNS. Returns {"rows", "new_materials", "errors": [{row, field, message}]}."""
    from apps.engineering.models import Discipline, Document
    disc = {d.code.lower(): d for d in Discipline.objects.filter(project=project)}
    pkgs = {p.package_number.lower(): p for p in PurchasePackage.objects.filter(project=project)}
    mats = {m.material_code.lower(): m for m in Material.objects.filter(project=project)}
    errors, plan, new_codes = [], [], {}
    for i, r in enumerate(rows, start=2):
        g = lambda k: str(r.get(k) or "").strip()  # noqa: E731
        code, qty = g("material_code"), _dec(r.get("quantity"))
        if not code:
            errors.append({"row": i, "field": "material_code", "message": "Required."})
            continue
        if qty is None:
            errors.append({"row": i, "field": "quantity", "message": "Must be a number >= 0."})
        d = disc.get(g("discipline").lower()) if g("discipline") else None
        if g("discipline") and d is None:
            errors.append({"row": i, "field": "discipline", "message": f"Unknown discipline {g('discipline')}."})
        p = pkgs.get(g("package").lower()) if g("package") else None
        if g("package") and p is None:
            errors.append({"row": i, "field": "package", "message": f"Unknown purchase package {g('package')}."})
        rev = None
        if g("document_number"):
            doc = Document.objects.filter(project=project, document_number=g("document_number")).select_related("current_revision").first()
            if doc is None:
                errors.append({"row": i, "field": "document_number", "message": f"Unknown document {g('document_number')}."})
            else:
                rev = doc.current_revision
        m = mats.get(code.lower())
        if m is None and code.lower() not in new_codes:
            if not g("description"):
                errors.append({"row": i, "field": "description", "message": "Required for a new material code."})
            new_codes[code.lower()] = dict(material_code=code, description=g("description"), unit=g("unit") or "EA", material_type=g("material_type"),
                                           tag_number=g("tag_number"), discipline=d, package=p)
        plan.append(dict(code=code.lower(), quantity=qty, unit=g("unit"), document_revision=rev, source_reference=g("source_reference"), remarks=g("remarks")))
    result = {"rows": len(rows), "new_materials": len(new_codes), "errors": errors}
    if errors or dry_run:
        return result
    with transaction.atomic():
        for key, vals in new_codes.items():
            mats[key] = Material.objects.create(project=project, created_by=actor, **vals)
        for line in plan:
            m = mats[line.pop("code")]
            MTOItem.objects.create(project=project, material=m, created_by=actor, unit=line.pop("unit") or m.unit, **line)
        audit.record(action="mto.imported", entity_type="project", entity_id=project.id, actor=actor, project=project, request=request,
                     metadata={"rows": len(rows), "new_materials": len(new_codes)})
    result["imported"] = True
    return result


# ================================================================== material requisitions
MR_RULE = {"pattern": "MR-{SEQUENCE}", "sequence_scope": [], "sequence_padding": 4}


def mr_rule(project):
    rule = numbering.active_rule(project, "material_requisition")
    if rule is None and not NumberingRule.objects.filter(project=project, entity_type="material_requisition").exists():
        rule = NumberingRule.objects.create(project=project, entity_type="material_requisition", **MR_RULE)
    return rule


def _editable(mr):
    if mr.status not in (MRStatus.DRAFT, MRStatus.RETURNED):
        raise conflict(f"A requisition that is {mr.status} cannot be edited.", "MR_NOT_EDITABLE")


def _set_items(mr, items):
    MRItem.objects.filter(requisition=mr).delete()
    for n, it in enumerate(items, start=1):
        it = dict(it)
        _check_refs(mr.project, it)
        mat = it.get("material")
        if not (it.get("description") or "").strip():
            if mat is None:
                raise DomainError("Each line needs a description or a material.", details={"items": [f"Line {n}: description required."]})
            it["description"] = mat.description
        it["unit"] = it.get("unit") or (mat.unit if mat else "EA")
        MRItem.objects.create(requisition=mr, line_no=n, **it)


@retry_deadlocks
@transaction.atomic
def create_mr(*, actor, project, data, items=(), request=None):
    data = dict(data)
    _check_refs(project, data)
    number = (data.pop("mr_number", "") or "").strip()
    if not number:
        rule = mr_rule(project)
        if rule is None:
            raise DomainError("No active MR numbering rule; enter the number.", details={"mr_number": ["Required."]})
        values = numbering.token_values(project, data.get("discipline"), None, None, None)
        number = numbering.allocate(project, rule, values, lambda n: MaterialRequisition.objects.filter(project=project, mr_number=n).exists())
    mr = _save(MaterialRequisition(project=project, mr_number=number, created_by=actor, **data), "This MR number is already used.", "mr_number")
    _set_items(mr, items)
    _audit("material_requisition.created", mr, actor, project, request)
    publish("mr.created", project=project, aggregate_type="material_requisition", aggregate_id=mr.id, actor=actor,
            payload={"number": mr.mr_number, "title": mr.title[:200]})
    return mr


@transaction.atomic
def update_mr(*, actor, mr, data, items=None, request=None):
    mr = MaterialRequisition.objects.select_for_update().get(pk=mr.pk)
    _editable(mr)
    data = dict(data)
    data.pop("mr_number", None)
    _check_refs(mr.project, data)
    old = audit.snapshot(mr, _fields(mr))
    for k, v in data.items():
        setattr(mr, k, v)
    mr.save()
    if items is not None:
        _set_items(mr, items)
    _audit("material_requisition.updated", mr, actor, mr.project, request, old)
    return mr


def _mr_status(mr, new, actor, request, action, **meta):
    old = mr.status
    mr.status = new
    mr.save(update_fields=["status", "review_result", "revision_code", "updated_at"])
    audit.record(action=f"material_requisition.{action}", entity_type="material_requisition", entity_id=mr.id, actor=actor, project=mr.project,
                 request=request, old={"status": old}, new={"status": new, "revision": mr.revision_code}, metadata=meta)
    publish("mr.status.changed", project=mr.project, aggregate_type="material_requisition", aggregate_id=mr.id, actor=actor,
            payload={"number": mr.mr_number, "old": old, "new": new})
    return mr


@transaction.atomic
def mr_action(*, actor, mr, action, reason="", request=None):
    from apps.workflow.services import cancel_running_for, running_instance, start_if_configured
    mr = MaterialRequisition.objects.select_for_update().get(pk=mr.pk)
    S = MRStatus
    if action == "submit":
        if mr.status not in (S.DRAFT, S.RETURNED):
            raise conflict("Only draft or returned requisitions can be submitted.", "INVALID_TRANSITION")
        if not mr.items.exists():
            raise conflict("Add at least one line before submitting.", "MR_EMPTY")
        mr.review_result = ""
        _mr_status(mr, S.UNDER_REVIEW, actor, request, "submitted")
        start_if_configured(actor=actor, project=mr.project, entity_type="material_requisition", entity=mr, request=request)
        return mr
    if action in ("approve", "return"):
        if mr.status != S.UNDER_REVIEW:
            raise conflict("Only requisitions under review can be approved or returned.", "INVALID_TRANSITION")
        if running_instance("material_requisition", mr.id):
            raise conflict("A workflow is running for this requisition; complete its tasks instead.", "WORKFLOW_RUNNING")
        if action == "return" and not reason.strip():
            raise DomainError("A reason is required.", details={"reason": ["This field is required."]})
        mr.review_result = "approved" if action == "approve" else "revise_resubmit"
        return _mr_status(mr, S.APPROVED if action == "approve" else S.RETURNED, actor, request, action, reason=reason)
    if action == "issue":
        if mr.status != S.APPROVED:
            raise conflict("Only approved requisitions can be issued for purchase.", "INVALID_TRANSITION")
        return _mr_status(mr, S.ISSUED, actor, request, "issued")
    if action == "revise":
        if mr.status not in (S.RETURNED, S.APPROVED, S.ISSUED):
            raise conflict("Only returned, approved or issued requisitions can be revised.", "INVALID_TRANSITION")
        mr.revision_code = str(int(mr.revision_code) + 1) if mr.revision_code.isdigit() else mr.revision_code + "1"
        mr.review_result = ""
        return _mr_status(mr, S.DRAFT, actor, request, "revised", reason=reason)
    if action == "cancel":
        if mr.status == S.CANCELLED:
            raise conflict("Already cancelled.", "INVALID_TRANSITION")
        if not reason.strip():
            raise DomainError("A reason is required.", details={"reason": ["This field is required."]})
        cancel_running_for("material_requisition", mr.id, actor, "Requisition cancelled")
        return _mr_status(mr, S.CANCELLED, actor, request, "cancelled", reason=reason)
    raise DomainError("Unknown action.")


def apply_mr_workflow_result(mr, outcome, positive):
    mr.review_result = outcome or ""
    new = MRStatus.APPROVED if positive else MRStatus.RETURNED
    _mr_status(mr, new, None, None, "reviewed", result=outcome)


# ================================================================== purchase orders & expediting
@transaction.atomic
def save_milestone(*, actor, po, data, milestone=None, request=None):
    data = dict(data)
    _check_refs(po.project, data)
    if milestone is None:
        milestone = POMilestone(purchase_order=po)
        if "sort_order" not in data:
            data["sort_order"] = (po.milestones.aggregate(m=Max("sort_order"))["m"] or 0) + 1
    old = audit.snapshot(milestone, ["name", "planned_date", "forecast_date", "actual_date", "notes"]) if milestone.pk else None
    for k, v in data.items():
        setattr(milestone, k, v)
    if {"planned_date", "forecast_date"} & set(data):
        milestone.delay_notified_at = None
    milestone.save()
    audit.record(action="po_milestone.saved", entity_type="purchase_order", entity_id=po.id, actor=actor, project=po.project, request=request, old=old,
                 new=audit.snapshot(milestone, ["name", "planned_date", "forecast_date", "actual_date", "notes"]))
    return milestone


@transaction.atomic
def delete_milestone(*, actor, milestone, request=None):
    po = milestone.purchase_order
    audit.record(action="po_milestone.deleted", entity_type="purchase_order", entity_id=po.id, actor=actor, project=po.project, request=request,
                 old={"name": milestone.name})
    milestone.delete()


@transaction.atomic
def add_note(*, actor, po, text, follow_up_date=None, request=None):
    if not (text or "").strip():
        raise DomainError("Text is required.", details={"text": ["This field is required."]})
    n = ExpeditingNote.objects.create(purchase_order=po, text=text.strip(), follow_up_date=follow_up_date, author=actor)
    audit.record(action="po.note.added", entity_type="purchase_order", entity_id=po.id, actor=actor, project=po.project, request=request,
                 new={"text": n.text[:500], "follow_up_date": follow_up_date})
    return n


DEFAULT_MILESTONES = ["Kick-off meeting", "Vendor drawings approved", "Manufacturing start", "Inspection / FAT", "Ready for shipment", "Delivered to site"]


@transaction.atomic
def add_default_milestones(*, actor, po, request=None):
    if po.milestones.exists():
        raise conflict("This order already has milestones.", "MILESTONES_EXIST")
    for i, name in enumerate(DEFAULT_MILESTONES, start=1):
        POMilestone.objects.create(purchase_order=po, name=name, sort_order=i)
    audit.record(action="po_milestone.defaults_added", entity_type="purchase_order", entity_id=po.id, actor=actor, project=po.project, request=request)
    return list(po.milestones.all())


# ================================================================== VDRL
@transaction.atomic
def create_vdrl_document(*, actor, vdoc, request=None):
    """Creates the engineering (MDR) document for a VDRL row: originator = responsible company = vendor. From then on the vendor's
    revisions, files, workflow review, comment sheets and transmittals all live on that document."""
    vdoc = VendorDocument.objects.select_for_update().get(pk=vdoc.pk)
    if vdoc.document_id:
        raise conflict("This vendor document is already linked to an MDR document.", "ALREADY_LINKED")
    data = {"title": vdoc.document_title, "discipline": vdoc.discipline, "document_type": vdoc.document_type,
            "originator_company": vdoc.vendor, "responsible_company": vdoc.vendor, "planned_date": vdoc.planned_submission_date}
    if vdoc.vendor_document_number:
        data["document_number"] = vdoc.vendor_document_number
    doc = create_document(actor=actor, project=vdoc.project, data=data, request=request, allow_manual=True, enforce_metadata=False)
    vdoc.document = doc
    if not vdoc.vendor_document_number:
        vdoc.vendor_document_number = doc.document_number
    vdoc.save(update_fields=["document", "vendor_document_number", "updated_at"])
    _audit("vendor_document.linked", vdoc, actor, vdoc.project, request)
    return vdoc


@transaction.atomic
def link_vdrl_document(*, actor, vdoc, document, request=None):
    if document.project_id != vdoc.project_id:
        raise DomainError("Invalid document.", details={"document": ["Belongs to another project."]})
    vdoc.document = document
    vdoc.save(update_fields=["document", "updated_at"])
    _audit("vendor_document.linked", vdoc, actor, vdoc.project, request)
    return vdoc


def sync_vdrl_submitted(revision):
    today = timezone.localdate()
    for v in VendorDocument.objects.select_for_update().filter(document_id=revision.document_id).exclude(status=VendorDocumentStatus.VOID):
        v.actual_submission_date = v.actual_submission_date or (revision.submitted_at.date() if revision.submitted_at else today)
        v.status, v.review_result = VendorDocumentStatus.SUBMITTED, ""
        v.save(update_fields=["actual_submission_date", "status", "review_result", "updated_at"])


def sync_vdrl_status(document_id, status, result=None):
    qs = VendorDocument.objects.filter(document_id=document_id).exclude(status=VendorDocumentStatus.VOID)
    upd = {"status": status, "updated_at": timezone.now()}
    if result is not None:
        upd["review_result"] = result
    qs.update(**upd)
