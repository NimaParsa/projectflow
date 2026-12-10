"""Lets the workflow engine run on technical queries (optional internal approval before a TQ is sent out)."""
from apps.workflow.adapters import BaseAdapter, register


@register("technical_query")
class TQAdapter(BaseAdapter):
    entity_type = "technical_query"

    def get(self, project, entity_id, lock=False):
        from .models import TechnicalQuery
        qs = TechnicalQuery.objects.select_related("discipline", "package", "raised_by_company", "assigned_to_company")
        if lock:
            qs = qs.select_for_update()
        return qs.filter(pk=entity_id, project=project).first()

    def label(self, tq):
        return f"{tq.tq_number} - {tq.subject}"[:255]

    def link(self, tq):
        return f"/tq/{tq.id}"

    def context(self, tq):
        return {"discipline": tq.discipline.code if tq.discipline else None, "package": tq.package.code if tq.package else None,
                "priority": tq.priority, "status": tq.status, "cost_impact": tq.cost_impact, "schedule_impact": tq.schedule_impact,
                "raised_by_company": tq.raised_by_company.company_code if tq.raised_by_company else None,
                "assigned_to_company": tq.assigned_to_company.company_code if tq.assigned_to_company else None}

    def company(self, tq, which):
        return {"raised_by_company": tq.raised_by_company, "assigned_to_company": tq.assigned_to_company,
                "originator_company": tq.raised_by_company, "responsible_company": tq.assigned_to_company}.get(which)

    def can_view(self, user, project, entity_id):
        from .selectors import tqs_for
        return tqs_for(user, project).filter(pk=entity_id).exists()

    def can_start(self, tq):
        from apps.core.exceptions import DomainError
        if tq.status not in ("submitted", "assigned"):
            raise DomainError("Submit the TQ first.", code="INVALID_TRANSITION", status_code=409)

    def on_complete(self, instance, tq, outcome, actor):
        from apps.workflow.settings_store import results

        from .services import apply_tq_workflow_result
        res = results(instance.project).get(outcome, {})
        apply_tq_workflow_result(tq, outcome, res.get("positive", outcome == "done"))
