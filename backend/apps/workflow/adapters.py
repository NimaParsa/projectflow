"""Entity adapters: what the engine needs to know about each kind of workflow subject. Other apps register their own adapter
(procurement registers material requisitions)."""
_REGISTRY = {}


def register(entity_type):
    def deco(cls):
        _REGISTRY[entity_type] = cls()
        return cls
    return deco


def get_adapter(entity_type):
    if entity_type not in _REGISTRY:
        # importing the procurement adapter registers it lazily (procurement depends on workflow, not the other way around)
        from importlib import import_module
        for mod in ("apps.procurement.workflow_adapter", "apps.tq.workflow_adapter"):
            try:
                import_module(mod)
            except ModuleNotFoundError:
                pass
    from apps.core.exceptions import DomainError
    try:
        return _REGISTRY[entity_type]
    except KeyError:
        raise DomainError(f"Unsupported workflow entity type '{entity_type}'.", details={"entity_type": ["Unsupported."]})


class BaseAdapter:
    entity_type = ""

    def get(self, project, entity_id, lock=False): ...
    def label(self, entity): return str(entity)
    def link(self, entity): return ""
    def document_type_id(self, entity): return None
    def context(self, entity): return {}
    def company(self, entity, which): return None
    def can_view(self, user, project, entity_id): return False
    def can_start(self, entity): return True
    def on_start(self, instance, entity, actor): pass
    def on_complete(self, instance, entity, outcome, actor): pass
    def on_cancel(self, instance, entity, actor): pass


@register("document_revision")
class RevisionAdapter(BaseAdapter):
    entity_type = "document_revision"

    def get(self, project, entity_id, lock=False):
        from apps.engineering.models import DocumentRevision
        qs = DocumentRevision.objects.select_related("document__discipline", "document__document_type", "document__package",
                                                     "document__originator_company", "document__responsible_company", "issue_status")
        if lock:
            qs = qs.select_for_update()
        return qs.filter(pk=entity_id, document__project=project, document__deleted_at__isnull=True).first()

    def label(self, rev):
        return f"{rev.document.document_number} Rev {rev.revision_code}"

    def link(self, rev):
        return f"/mdr/{rev.document_id}"

    def document_type_id(self, rev):
        return rev.document.document_type_id

    def context(self, rev):
        d = rev.document
        code = lambda o: o.code if o else None  # noqa: E731
        from .models import WorkflowInstance
        return {
            "document_type": code(d.document_type), "discipline": code(d.discipline), "package": code(d.package),
            "document_priority": d.document_priority, "revision_type": rev.revision_type, "revision_code": rev.revision_code,
            "revision_sequence": rev.revision_sequence, "status": code(rev.issue_status),
            "originator_company": d.originator_company.company_code if d.originator_company else None,
            "responsible_company": d.responsible_company.company_code if d.responsible_company else None,
            "metadata": d.metadata or {},
            "round": WorkflowInstance.objects.filter(entity_type="document_revision", entity_id__in=d.revisions.values("id")).count(),
        }

    def company(self, rev, which):
        d = rev.document
        if which == "vendor":
            from apps.procurement.models import VendorDocument
            vd = VendorDocument.objects.filter(document=d).select_related("vendor").first()
            return vd.vendor if vd else d.originator_company
        return getattr(d, which, None)

    def can_view(self, user, project, entity_id):
        from apps.engineering.selectors import revisions_for
        return revisions_for(user, project).filter(pk=entity_id).exists()

    def can_start(self, rev):
        from apps.core.exceptions import DomainError
        if rev.is_closed:
            raise DomainError("A closed revision cannot enter a workflow.", code="REVISION_CLOSED", status_code=409)

    def on_complete(self, instance, rev, outcome, actor):
        from apps.engineering.services import apply_workflow_result
        status_code = (instance.definition.definition.get("status_on_result") or {}).get(outcome)
        apply_workflow_result(revision=rev, outcome=outcome, status_code=status_code, actor=actor,
                              reason=f"Workflow {instance.definition.key} v{instance.definition.version}: {outcome}")
