"""Procurement reactions to engineering/workflow events and periodic overdue checks."""
from django.db.models import Q
from django.utils import timezone

from apps.engineering.models import DocumentRevision
from apps.notifications.consumers import holders, users
from apps.notifications.services import notify
from apps.smartcore.dispatcher import consumer
from apps.smartcore.events import publish
from apps.smartcore.periodic import job

from . import services
from .models import POMilestone, VendorDocument, VendorDocumentStatus


@consumer("document.revision.submitted", name="procurement.vdrl_submitted")
def vdrl_submitted(ev):
    rev = DocumentRevision.objects.filter(pk=ev.aggregate_id).first()
    if rev is not None:
        services.sync_vdrl_submitted(rev)


@consumer("workflow.task.created", name="procurement.vdrl_under_review")
def vdrl_under_review(ev):
    if ev.payload.get("entity_type") != "document_revision":
        return
    rev = DocumentRevision.objects.filter(pk=ev.payload.get("entity_id")).first()
    if rev is not None:
        VendorDocument.objects.filter(document_id=rev.document_id, status=VendorDocumentStatus.SUBMITTED).update(
            status=VendorDocumentStatus.UNDER_REVIEW, updated_at=timezone.now())


@consumer("document.revision.reviewed", name="procurement.vdrl_reviewed")
def vdrl_reviewed(ev):
    if ev.payload.get("document_id"):
        services.sync_vdrl_status(ev.payload["document_id"], VendorDocumentStatus.REVIEWED, ev.payload.get("result") or "")


@consumer("mr.created", name="procurement.notify_mr")
def notify_mr(ev):
    rec = [u for u in holders(ev.project_id, "material.edit") if str(u.id) != str(ev.actor_id)]
    notify(rec, "mr.created", project=ev.project, event=ev, entity_type="material_requisition", entity_id=ev.aggregate_id,
           link=f"/procurement/mr/{ev.aggregate_id}", params=ev.payload)


@consumer("vendor_document.overdue", name="procurement.notify_vdrl_overdue")
def notify_vdrl_overdue(ev):
    p = ev.payload
    rec = users([p.get("responsible_user_id")]) or holders(ev.project_id, "material.edit")
    notify(rec, "vendor_document.overdue", project=ev.project, event=ev, entity_type="vendor_document", entity_id=ev.aggregate_id,
           link="/procurement/vdrl", params=p)


@consumer("po.milestone.delayed", name="procurement.notify_milestone")
def notify_milestone(ev):
    p = ev.payload
    rec = users([p.get("responsible_user_id"), p.get("po_responsible_user_id")]) or holders(ev.project_id, "material.edit")
    notify(rec, "po.milestone.delayed", project=ev.project, event=ev, entity_type="purchase_order", entity_id=ev.aggregate_id,
           link="/procurement/po", params=p)


def overdue_vdrl_q(today):
    return Q(planned_submission_date__lt=today, actual_submission_date__isnull=True) & ~Q(status=VendorDocumentStatus.VOID)


def delayed_milestone_q(today):
    return Q(actual_date__isnull=True) & (Q(forecast_date__lt=today) | Q(forecast_date__isnull=True, planned_date__lt=today))


@job
def procurement_overdue(now):
    today = timezone.localdate(now)
    n = 0
    for v in VendorDocument.objects.filter(overdue_vdrl_q(today), overdue_notified_at__isnull=True).select_related("vendor", "project"):
        publish("vendor_document.overdue", project=v.project, aggregate_type="vendor_document", aggregate_id=v.id, payload={
            "entity": v.vendor_document_number or v.document_title[:80], "vendor": v.vendor.name, "due": str(v.planned_submission_date),
            "responsible_user_id": str(v.responsible_user_id) if v.responsible_user_id else ""})
        VendorDocument.objects.filter(pk=v.pk).update(overdue_notified_at=now)
        n += 1
    for m in POMilestone.objects.filter(delayed_milestone_q(today), delay_notified_at__isnull=True).select_related("purchase_order__project"):
        po = m.purchase_order
        if po.status in ("cancelled", "closed"):
            continue
        publish("po.milestone.delayed", project=po.project, aggregate_type="purchase_order", aggregate_id=po.id, payload={
            "po": po.po_number, "milestone": m.name, "due": str(m.forecast_date or m.planned_date),
            "responsible_user_id": str(m.responsible_user_id) if m.responsible_user_id else "",
            "po_responsible_user_id": str(po.responsible_user_id) if po.responsible_user_id else ""})
        POMilestone.objects.filter(pk=m.pk).update(delay_notified_at=now)
        n += 1
    return n
