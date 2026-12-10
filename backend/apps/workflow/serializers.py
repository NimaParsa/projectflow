from rest_framework import serializers

from apps.engineering.models import DocumentType
from apps.organizations.models import Company
from apps.projects.models import Role
from apps.accounts.models import User

from .models import WorkflowActionLog, WorkflowDefinition, WorkflowInstance, WorkflowTask


def _user(u):
    return {"id": str(u.id), "username": u.username, "full_name": u.get_full_name()} if u else None


class DefinitionSerializer(serializers.ModelSerializer):
    document_type_codes = serializers.SerializerMethodField()
    running_instances = serializers.SerializerMethodField()

    class Meta:
        model = WorkflowDefinition
        fields = ["id", "key", "name", "description", "entity_type", "document_types", "document_type_codes", "auto_start", "version", "definition",
                  "status", "created_at", "updated_at", "activated_at", "running_instances"]
        read_only_fields = ["id", "version", "status", "created_at", "updated_at", "activated_at"]

    def get_document_type_codes(self, d):
        return [t.code for t in d.document_types.all()]

    def get_running_instances(self, d):
        return d.instances.filter(status="running").count()


class DefinitionWriteSerializer(serializers.Serializer):
    key = serializers.SlugField(max_length=64)
    name = serializers.CharField(max_length=255)
    description = serializers.CharField(required=False, allow_blank=True)
    entity_type = serializers.ChoiceField(choices=["document_revision", "material_requisition", "technical_query"], default="document_revision")
    document_types = serializers.PrimaryKeyRelatedField(queryset=DocumentType.objects.all(), many=True, required=False)
    auto_start = serializers.BooleanField(default=True)
    definition = serializers.JSONField()


class ValidateSerializer(serializers.Serializer):
    definition = serializers.JSONField()


class TaskSerializer(serializers.ModelSerializer):
    assigned_user = serializers.SerializerMethodField()
    assigned_role = serializers.SerializerMethodField()
    assigned_company = serializers.SerializerMethodField()
    completed_by = serializers.SerializerMethodField()
    instance = serializers.SerializerMethodField()
    project = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField()
    can_act = serializers.SerializerMethodField()
    allowed_decisions = serializers.SerializerMethodField()

    class Meta:
        model = WorkflowTask
        fields = ["id", "project", "instance", "step_id", "step_name", "task_type", "visit", "assigned_user", "assigned_role", "assigned_company",
                  "status", "due_date", "created_at", "completed_at", "completed_by", "decision", "comments", "is_overdue", "escalated_at",
                  "can_act", "allowed_decisions"]

    def get_assigned_user(self, t):
        return _user(t.assigned_user)

    def get_assigned_role(self, t):
        return {"id": str(t.assigned_role_id), "code": t.assigned_role.code, "name": t.assigned_role.name} if t.assigned_role_id else None

    def get_assigned_company(self, t):
        return {"id": str(t.assigned_company_id), "company_code": t.assigned_company.company_code, "name": t.assigned_company.name} if t.assigned_company_id else None

    def get_completed_by(self, t):
        return _user(t.completed_by)

    def get_instance(self, t):
        i = t.instance
        return {"id": str(i.id), "entity_type": i.entity_type, "entity_id": str(i.entity_id), "entity": i.entity_label, "workflow": i.definition.name,
                "status": i.status, "link": self.context.get("links", {}).get(i.id, "")}

    def get_project(self, t):
        return {"id": str(t.project_id), "project_code": t.project.project_code}

    def get_is_overdue(self, t):
        from .services import is_overdue
        return is_overdue(t)

    def get_can_act(self, t):
        acting = self.context.get("acting")
        return acting is not None and t.id in acting

    def get_allowed_decisions(self, t):
        if t.status != "open":
            return []
        from .settings_store import results
        step = next((s for s in t.instance.definition.definition.get("steps", []) if s.get("id") == t.step_id), {})
        if step.get("type") == "action":
            return ["done"]
        return step.get("results") or list(results(t.project))


class LogSerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()

    class Meta:
        model = WorkflowActionLog
        fields = ["id", "action", "actor", "old_state", "new_state", "timestamp", "metadata", "task"]

    def get_actor(self, x):
        return _user(x.actor)


class InstanceSerializer(serializers.ModelSerializer):
    workflow = serializers.SerializerMethodField()
    started_by = serializers.SerializerMethodField()
    steps = serializers.SerializerMethodField()

    class Meta:
        model = WorkflowInstance
        fields = ["id", "workflow", "entity_type", "entity_id", "entity_label", "current_state", "status", "outcome", "started_by", "started_at",
                  "completed_at", "steps"]

    def get_workflow(self, i):
        return {"id": str(i.definition_id), "key": i.definition.key, "name": i.definition.name, "version": i.definition.version}

    def get_started_by(self, i):
        return _user(i.started_by)

    def get_steps(self, i):
        """For the diagram: the definition's steps with a state (done / current / pending)."""
        visited = set(i.tasks.values_list("step_id", flat=True)) | set(i.log.filter(action__in=["step_skipped", "condition"]).values_list("new_state", flat=True))
        out = []
        for s in i.definition.definition.get("steps", []):
            state = "current" if (s["id"] == i.current_state and i.status == "running") else ("done" if s["id"] in visited else "pending")
            out.append({"id": s["id"], "name": s.get("name", s["id"]), "type": s.get("type", "review"), "mode": s.get("mode", "any"), "state": state})
        return out


class InstanceDetailSerializer(InstanceSerializer):
    tasks = serializers.SerializerMethodField()
    history = serializers.SerializerMethodField()

    class Meta(InstanceSerializer.Meta):
        fields = InstanceSerializer.Meta.fields + ["tasks", "history"]

    def get_tasks(self, i):
        qs = i.tasks.select_related("assigned_user", "assigned_role", "assigned_company", "completed_by", "instance__definition", "project")
        return TaskSerializer(qs, many=True, context=self.context).data

    def get_history(self, i):
        return LogSerializer(i.log.select_related("actor"), many=True).data


class StartSerializer(serializers.Serializer):
    entity_type = serializers.ChoiceField(choices=["document_revision", "material_requisition", "technical_query"])
    entity_id = serializers.UUIDField()
    definition = serializers.UUIDField(required=False)


class CompleteSerializer(serializers.Serializer):
    decision = serializers.CharField(max_length=32)
    comments = serializers.CharField(required=False, allow_blank=True, default="")


class ReassignSerializer(serializers.Serializer):
    user = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True), required=False, allow_null=True)
    role = serializers.PrimaryKeyRelatedField(queryset=Role.objects.all(), required=False, allow_null=True)
    company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all(), required=False, allow_null=True)
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField()
