from django.db.models import Q
from django.utils import timezone
from rest_framework import status as http, viewsets
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import DomainError
from apps.engineering.views import ActionPermissionMixin
from apps.projects import policy
from apps.projects.models import Project
from apps.projects.views import ProjectNestedMixin

from . import services
from .adapters import get_adapter
from .models import WorkflowDefinition, WorkflowInstance, WorkflowTask
from .serializers import (CompleteSerializer, DefinitionSerializer, DefinitionWriteSerializer, InstanceDetailSerializer, InstanceSerializer,
                          ReasonSerializer, ReassignSerializer, StartSerializer, TaskSerializer, ValidateSerializer)
from .settings_store import get_settings, validate_patch


class DefinitionViewSet(ActionPermissionMixin, viewsets.GenericViewSet):
    serializer_class = DefinitionSerializer
    pagination_class = None
    default_permission = "project.view"
    action_permissions = {a: "workflow.configure" for a in ("create", "partial_update", "validate", "activate", "deactivate", "new_version", "seed")}
    filterset_fields = ["entity_type", "status", "key"]

    def get_queryset(self):
        return WorkflowDefinition.objects.filter(project=self.get_project()).prefetch_related("document_types")

    def list(self, request, *a, **kw):
        return Response(DefinitionSerializer(self.filter_queryset(self.get_queryset()), many=True).data)

    def retrieve(self, request, *a, **kw):
        return Response(DefinitionSerializer(self.get_object()).data)

    def create(self, request, *a, **kw):
        ser = DefinitionWriteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = services.create_definition(actor=request.user, project=self.get_project(), data=dict(ser.validated_data), request=request)
        return Response(DefinitionSerializer(d).data, status=http.HTTP_201_CREATED)

    def partial_update(self, request, *a, **kw):
        ser = DefinitionWriteSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        d = services.update_definition(actor=request.user, definition=self.get_object(), data=dict(ser.validated_data), request=request)
        return Response(DefinitionSerializer(d).data)

    def validate(self, request, *a, **kw):
        """Validate a definition body without saving (strict: roles/users/companies/statuses must exist)."""
        ser = ValidateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        errs = services.validate_definition(self.get_project(), ser.validated_data["definition"], strict=True)
        return Response({"valid": not errs, "errors": errs})

    def activate(self, request, *a, **kw):
        return Response(DefinitionSerializer(services.activate(actor=request.user, definition=self.get_object(), request=request)).data)

    def deactivate(self, request, *a, **kw):
        return Response(DefinitionSerializer(services.deactivate(actor=request.user, definition=self.get_object(), request=request)).data)

    def new_version(self, request, *a, **kw):
        d = services.new_version(actor=request.user, definition=self.get_object(), request=request)
        return Response(DefinitionSerializer(d).data, status=http.HTTP_201_CREATED)

    def seed(self, request, *a, **kw):
        return Response(services.seed_workflow_templates(self.get_project(), request.user))


class WorkflowSettingsView(ProjectNestedMixin, APIView):
    def get(self, request, project_id):
        self.require("project.view")
        return Response(get_settings(self.get_project()))

    def patch(self, request, project_id):
        self.require("workflow.configure")
        from apps.audit import service as audit
        project = self.get_project()
        patch = validate_patch(request.data)
        old = get_settings(project)
        project.settings = {**(project.settings or {}), "workflow": {**(project.settings or {}).get("workflow", {}), **patch}}
        project.save(update_fields=["settings", "updated_at"])
        audit.record(action="workflow.settings.updated", entity_type="project", entity_id=project.id, actor=request.user, project=project,
                     old=old, new=get_settings(project), request=request)
        return Response(get_settings(project))


def _acting_ids(user, tasks):
    """Ids of the given open tasks the user may complete (one query)."""
    ids = [t.id for t in tasks if t.status == "open"]
    if not ids:
        return set()
    if user.is_superuser:
        return set(ids)
    return set(WorkflowTask.objects.filter(id__in=ids).filter(services.eligible_q(user)).values_list("id", flat=True))


def _task_qs():
    return WorkflowTask.objects.select_related("assigned_user", "assigned_role", "assigned_company", "completed_by", "instance__definition", "project")


class InstanceViewSet(ActionPermissionMixin, viewsets.GenericViewSet):
    serializer_class = InstanceSerializer
    default_permission = "project.view"
    action_permissions = {"start": "workflow.assign", "cancel": "workflow.assign"}
    filterset_fields = ["entity_type", "entity_id", "status", "definition"]

    def _sees_all(self):
        u, pid = self.request.user, self.get_project().id
        return policy.has_permission(u, pid, "workflow.assign") or policy.has_permission(u, pid, "workflow.configure")

    def get_queryset(self):
        return WorkflowInstance.objects.filter(project=self.get_project()).select_related("definition", "started_by")

    def _check_view(self, entity_type, entity_id):
        if not self._sees_all() and not get_adapter(entity_type).can_view(self.request.user, self.get_project(), entity_id):
            raise NotFound()

    def list(self, request, *a, **kw):
        qs = self.filter_queryset(self.get_queryset())
        if not self._sees_all():
            et, eid = request.query_params.get("entity_type"), request.query_params.get("entity_id")
            if not (et and eid):
                raise PermissionDenied()
            self._check_view(et, eid)
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(InstanceSerializer(page, many=True).data)

    def retrieve(self, request, *a, **kw):
        inst = self.get_object()
        self._check_view(inst.entity_type, inst.entity_id)
        tasks = list(inst.tasks.all())
        return Response(InstanceDetailSerializer(inst, context={"acting": _acting_ids(request.user, tasks)}).data)

    def start(self, request, *a, **kw):
        ser = StartSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        project = self.get_project()
        self._check_view(v["entity_type"], v["entity_id"])
        definition = None
        if v.get("definition"):
            definition = WorkflowDefinition.objects.filter(project=project, pk=v["definition"]).first()
            if definition is None:
                raise DomainError("Invalid workflow.", details={"definition": ["Not found."]})
        inst = services.start(actor=request.user, project=project, entity_type=v["entity_type"], entity_id=v["entity_id"], definition=definition,
                              request=request)
        return Response(InstanceDetailSerializer(inst, context={"acting": _acting_ids(request.user, inst.tasks.all())}).data, status=http.HTTP_201_CREATED)

    def cancel(self, request, *a, **kw):
        ser = ReasonSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        inst = services.cancel(actor=request.user, instance=self.get_object(), reason=ser.validated_data["reason"], request=request)
        return Response(InstanceDetailSerializer(inst, context={"acting": set()}).data)


class TaskViewSet(ActionPermissionMixin, viewsets.GenericViewSet):
    serializer_class = TaskSerializer
    default_permission = "project.view"
    action_permissions = {"complete": "workflow.execute", "reassign": "workflow.assign"}
    filterset_fields = {"status": ["exact"], "step_id": ["exact"], "instance": ["exact"], "due_date": ["lte", "gte"]}
    ordering_fields = ["due_date", "created_at"]
    ordering = ["due_date", "created_at"]

    def get_queryset(self):
        project = self.get_project()
        qs = _task_qs().filter(project=project)
        u = self.request.user
        mine = self.request.query_params.get("mine") in ("1", "true")
        sees_all = policy.has_permission(u, project.id, "workflow.assign") or policy.has_permission(u, project.id, "workflow.configure")
        if mine or not sees_all:
            qs = qs.filter(services.eligible_q(u, [project.id]) | Q(completed_by=u))
        if self.request.query_params.get("overdue") in ("1", "true"):
            qs = qs.filter(status="open", due_date__lt=timezone.now())
        return qs

    def list(self, request, *a, **kw):
        qs = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(TaskSerializer(page, many=True, context={"acting": _acting_ids(request.user, page)}).data)

    def retrieve(self, request, *a, **kw):
        t = self.get_object()
        return Response(TaskSerializer(t, context={"acting": _acting_ids(request.user, [t])}).data)

    def complete(self, request, *a, **kw):
        ser = CompleteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        task = _task_qs().filter(project=self.get_project(), pk=kw["pk"]).first()
        if task is None:
            raise NotFound()
        services.complete_task(actor=request.user, task=task, decision=ser.validated_data["decision"],
                               comments=ser.validated_data["comments"], request=request)
        task.refresh_from_db()
        return Response(TaskSerializer(task, context={"acting": set()}).data)

    def reassign(self, request, *a, **kw):
        ser = ReassignSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        task = services.reassign(actor=request.user, task=self.get_object(), user=v.get("user"), role=v.get("role"), company=v.get("company"),
                                 reason=v["reason"], request=request)
        return Response(TaskSerializer(task, context={"acting": _acting_ids(request.user, [task])}).data)


class MyTasksView(APIView):
    """GET /api/v1/tasks/my/  - open tasks the user can act on, across all projects (or ?status=completed: tasks they completed)."""

    def get(self, request):
        projects = Project.objects.for_user(request.user).values("id")
        qs = _task_qs().filter(project_id__in=projects, instance__status="running")
        if request.query_params.get("status") == "completed":
            qs = _task_qs().filter(project_id__in=projects, completed_by=request.user).order_by("-completed_at")[:200]
        else:
            qs = qs.filter(status="open").filter(services.eligible_q(request.user)).order_by("due_date", "created_at")[:500]
        tasks = list(qs)
        links = {}
        for t in tasks:
            if t.instance_id not in links:
                try:
                    adapter = get_adapter(t.instance.entity_type)
                    e = adapter.get(t.project, t.instance.entity_id)
                    links[t.instance_id] = adapter.link(e) if e else ""
                except DomainError:
                    links[t.instance_id] = ""
        return Response(TaskSerializer(tasks, many=True, context={"acting": _acting_ids(request.user, tasks), "links": links}).data)


class MyTaskCountView(APIView):
    def get(self, request):
        projects = Project.objects.for_user(request.user).values("id")
        qs = WorkflowTask.objects.filter(project_id__in=projects, status="open", instance__status="running").filter(services.eligible_q(request.user))
        return Response({"open": qs.count(), "overdue": qs.filter(due_date__lt=timezone.now()).count()})
