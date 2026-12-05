from django.contrib.auth import get_user_model
from django.db.models import Q
from rest_framework import mixins, status, viewsets
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from apps.core.exceptions import DomainError

from . import policy, services
from .models import Permission, Project, ProjectCompany, ProjectMembership, Role
from .serializers import (CompanySerializer, MembershipReadSerializer, MembershipUpdateSerializer, MembershipWriteSerializer,
                          PermissionSerializer, ProjectCompanySerializer, ProjectSerializer, RoleSerializer,
                          UserAdminSerializer, UserBriefSerializer)

User = get_user_model()


class CompanyViewSet(viewsets.ModelViewSet):
    serializer_class = CompanySerializer
    http_method_names = ["get", "post", "patch", "head", "options"]  # no delete: deactivate with is_active=false
    search_fields = ["name", "company_code", "legal_name"]
    filterset_fields = ["company_type", "is_active"]
    ordering_fields = ["name", "company_code"]

    def get_queryset(self):
        return policy.visible_companies(self.request.user)

    def perform_create(self, serializer):
        if not policy.has_any_permission(self.request.user, "project.manage"):
            raise PermissionDenied()
        serializer.instance = services.create_company(actor=self.request.user, data=serializer.validated_data, request=self.request)

    def perform_update(self, serializer):
        if not policy.can_manage_company(self.request.user, serializer.instance):
            raise PermissionDenied()
        serializer.instance = services.update_company(actor=self.request.user, company=serializer.instance,
                                                      data=serializer.validated_data, request=self.request)


class ProjectViewSet(viewsets.ModelViewSet):
    serializer_class = ProjectSerializer
    search_fields = ["project_code", "name"]
    filterset_fields = ["status"]
    ordering_fields = ["project_code", "name", "start_date"]

    def get_queryset(self):
        return Project.objects.for_user(self.request.user).select_related("client_company")

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["permission_map"] = policy.permission_map(self.request.user)
        return ctx

    def perform_create(self, serializer):
        user = self.request.user
        if not user.is_superuser:
            raise PermissionDenied()  # project creation is a system-administrator action (see DECISIONS.md)
        data = dict(serializer.validated_data)
        admin_user = data.pop("initial_admin_user", None)
        admin_company = data.pop("initial_admin_company", None)
        serializer.instance = services.create_project(actor=user, data=data, initial_admin_user=admin_user,
                                                      initial_admin_company=admin_company, request=self.request)

    def perform_update(self, serializer):
        project = serializer.instance
        if not policy.has_permission(self.request.user, project.id, "project.manage"):
            raise PermissionDenied()
        data = {k: v for k, v in serializer.validated_data.items() if not k.startswith("initial_admin")}
        serializer.instance = services.update_project(actor=self.request.user, project=project, data=data, request=self.request)

    def perform_destroy(self, instance):
        if not policy.has_permission(self.request.user, instance.id, "project.manage"):
            raise PermissionDenied()
        services.delete_project(actor=self.request.user, project=instance, request=self.request)


class ProjectNestedMixin:
    """Resolves the parent project through the user's accessible projects: unknown AND inaccessible ids both give 404."""

    def get_project(self):
        if not hasattr(self, "_project"):
            project = Project.objects.for_user(self.request.user).filter(pk=self.kwargs["project_id"]).first()
            if project is None:
                raise NotFound()
            self._project = project
        return self._project

    def require(self, code):
        if not policy.has_permission(self.request.user, self.get_project().id, code):
            raise PermissionDenied()


class ProjectCompanyViewSet(ProjectNestedMixin, mixins.ListModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    serializer_class = ProjectCompanySerializer
    http_method_names = ["get", "post", "patch", "head", "options"]
    filterset_fields = ["project_role", "is_active"]

    def get_queryset(self):
        project = self.get_project()
        qs = ProjectCompany.objects.filter(project=project).select_related("company").order_by("company__name")
        visible = policy.visible_company_ids(self.request.user, project.id)
        return qs if visible is None else qs.filter(company_id__in=visible)

    def list(self, request, *args, **kwargs):
        self.require("project.view")
        return super().list(request, *args, **kwargs)

    def create(self, request, *args, **kwargs):
        self.require("project.manage")
        ser = ProjectCompanySerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        company = ser.validated_data["company"]
        link = services.add_project_company(actor=request.user, project=self.get_project(), company=company,
                                            project_role=ser.validated_data.get("project_role", "other"), request=request)
        return Response(ProjectCompanySerializer(link).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        self.require("project.manage")
        link = self.get_object()
        ser = ProjectCompanySerializer(link, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        data = {k: v for k, v in ser.validated_data.items() if k in ("project_role", "is_active")}
        link = services.update_project_company(actor=request.user, link=link, data=data, request=request)
        return Response(ProjectCompanySerializer(link).data)


class MembershipViewSet(ProjectNestedMixin, mixins.ListModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = MembershipReadSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filterset_fields = ["is_active", "company", "role"]
    search_fields = ["user__username", "user__first_name", "user__last_name", "user__email"]

    def get_queryset(self):
        project = self.get_project()
        qs = ProjectMembership.objects.filter(project=project).select_related("user", "company", "role").order_by("user__username")
        visible = policy.visible_company_ids(self.request.user, project.id)
        return qs if visible is None else qs.filter(company_id__in=visible)

    def list(self, request, *args, **kwargs):
        self.require("project.view")
        return super().list(request, *args, **kwargs)

    def create(self, request, *args, **kwargs):
        self.require("project.manage")
        ser = MembershipWriteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        m = services.add_member(actor=request.user, project=self.get_project(), request=request, **ser.validated_data)
        return Response(MembershipReadSerializer(m).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        self.require("project.manage")
        m = self.get_object()
        ser = MembershipUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        m = services.update_member(actor=request.user, membership=m, request=request, **ser.validated_data)
        return Response(MembershipReadSerializer(m).data)

    def destroy(self, request, *args, **kwargs):
        self.require("project.manage")
        services.update_member(actor=request.user, membership=self.get_object(), is_active=False, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PermissionViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = PermissionSerializer
    queryset = Permission.objects.all()
    pagination_class = None


class RoleViewSet(viewsets.ModelViewSet):
    serializer_class = RoleSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    search_fields = ["name", "code"]
    pagination_class = None

    def _accessible_projects(self):
        return Project.objects.for_user(self.request.user)

    def get_queryset(self):
        qs = Role.objects.all()
        if self.action == "list":
            pid = self.request.query_params.get("project")
            if pid:
                project = self._accessible_projects().filter(pk=pid).first()
                if project is None:
                    raise NotFound()
                if not policy.has_permission(self.request.user, project.id, "project.view"):
                    raise PermissionDenied()
                return qs.filter(Q(project__isnull=True) | Q(project=project))
            return qs.filter(project__isnull=True)
        return qs.filter(Q(project__isnull=True) | Q(project__in=self._accessible_projects()))

    def perform_create(self, serializer):
        d = serializer.validated_data
        project = d.get("project")
        if project is None:
            raise DomainError("A project is required; global roles are system-managed.", details={"project": ["This field is required."]})
        accessible = self._accessible_projects().filter(pk=project.pk).first()
        if accessible is None:
            raise NotFound()
        if not policy.has_permission(self.request.user, accessible.id, "project.manage"):
            raise PermissionDenied()
        serializer.instance = services.create_role(
            actor=self.request.user, project=accessible, name=d["name"], code=d["code"], description=d.get("description", ""),
            permissions=d.get("permissions", []), copy_from=d.get("copy_from"), request=self.request)

    def _require_manage(self, role):
        if role.project_id is None:
            raise DomainError("System roles cannot be modified.", code="SYSTEM_ROLE_IMMUTABLE", status_code=403)
        if not policy.has_permission(self.request.user, role.project_id, "project.manage"):
            raise PermissionDenied()

    def perform_update(self, serializer):
        self._require_manage(serializer.instance)
        data = {k: v for k, v in serializer.validated_data.items() if k in ("name", "description", "permissions")}
        serializer.instance = services.update_role(actor=self.request.user, role=serializer.instance, data=data, request=self.request)

    def perform_destroy(self, instance):
        self._require_manage(instance)
        services.delete_role(actor=self.request.user, role=instance, request=self.request)

    def retrieve(self, request, *args, **kwargs):
        role = self.get_object()
        if role.project_id and not policy.has_permission(request.user, role.project_id, "project.view"):
            raise PermissionDenied()
        return Response(self.get_serializer(role).data)


class UserViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "patch", "head", "options"]
    search_fields = ["username", "first_name", "last_name", "email"]
    filterset_fields = ["is_active", "company"]

    def get_serializer_class(self):
        return UserAdminSerializer if self.request.user.is_superuser else UserBriefSerializer

    def get_queryset(self):
        user = self.request.user
        if user.is_superuser:
            return User.objects.select_related("company").order_by("username")
        if policy.has_any_permission(user, "project.manage"):
            return User.objects.filter(is_active=True).select_related("company").order_by("username")  # directory for adding members
        return User.objects.none()

    def perform_create(self, serializer):
        if not self.request.user.is_superuser:
            raise PermissionDenied()
        data = dict(serializer.validated_data)
        password = data.pop("password")
        serializer.instance = services.create_user(actor=self.request.user, data=data, password=password, request=self.request)

    def perform_update(self, serializer):
        if not self.request.user.is_superuser:
            raise PermissionDenied()
        data = dict(serializer.validated_data)
        password = data.pop("password", None)
        serializer.instance = services.update_user(actor=self.request.user, user=serializer.instance, data=data, password=password, request=self.request)
