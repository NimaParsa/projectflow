"""Lets the workflow engine run on material requisitions."""
from apps.workflow.adapters import BaseAdapter, register


@register("material_requisition")
class MRAdapter(BaseAdapter):
    entity_type = "material_requisition"

    def get(self, project, entity_id, lock=False):
        from .models import MaterialRequisition
        qs = MaterialRequisition.objects.select_related("discipline", "package")
        if lock:
            qs = qs.select_for_update()
        return qs.filter(pk=entity_id, project=project).first()

    def label(self, mr):
        return f"{mr.mr_number} Rev {mr.revision_code} - {mr.title}"[:255]

    def link(self, mr):
        return f"/procurement/mr/{mr.id}"

    def context(self, mr):
        return {"discipline": mr.discipline.code if mr.discipline else None, "package": mr.package.package_number if mr.package else None,
                "package_type": mr.package.package_type if mr.package else None, "revision_code": mr.revision_code, "status": mr.status,
                "items": mr.items.count()}

    def company(self, mr, which):
        return mr.package.responsible_company if mr.package else None

    def can_view(self, user, project, entity_id):
        from apps.projects.policy import has_permission
        return has_permission(user, project.id, "material.view")

    def can_start(self, mr):
        from apps.core.exceptions import DomainError
        if mr.status != "under_review":
            raise DomainError("Submit the requisition first.", code="INVALID_TRANSITION", status_code=409)

    def on_complete(self, instance, mr, outcome, actor):
        from apps.workflow.settings_store import results

        from .services import apply_mr_workflow_result
        res = results(instance.project).get(outcome, {})
        apply_mr_workflow_result(mr, outcome, res.get("positive", outcome == "done"))
