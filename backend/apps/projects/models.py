from django.conf import settings
from django.db import models
from django.db.models import Exists, OuterRef
from django.utils import timezone

from apps.core.models import SoftDeleteManager, SoftDeleteModel, SoftDeleteQuerySet, TimeStampedModel, UUIDModel


class ProjectStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    ON_HOLD = "on_hold", "On Hold"
    COMPLETED = "completed", "Completed"
    ARCHIVED = "archived", "Archived"


class ProjectRole(models.TextChoices):
    OWNER = "owner", "Owner"
    PMC = "pmc", "PMC"
    CONSULTANT = "consultant", "Consultant"
    EPC_CONTRACTOR = "epc_contractor", "EPC Contractor"
    SUBCONTRACTOR = "subcontractor", "Subcontractor"
    SUPPLIER = "supplier", "Supplier"
    VENDOR = "vendor", "Vendor"
    OTHER = "other", "Other"


class ProjectQuerySet(SoftDeleteQuerySet):
    def for_user(self, user, permission=None):
        """Projects the user may access (optionally: where they hold `permission`). Superusers see all."""
        if user is None or not user.is_authenticated:
            return self.none()
        if user.is_superuser:
            return self
        memberships = ProjectMembership.objects.effective().filter(user=user)
        if permission:
            memberships = memberships.filter(role__role_permissions__permission__code=permission)
        return self.filter(id__in=memberships.values("project_id"))


class ProjectManager(SoftDeleteManager.from_queryset(ProjectQuerySet)):
    pass


class Project(UUIDModel, TimeStampedModel, SoftDeleteModel):
    project_code = models.CharField(max_length=32)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    client_company = models.ForeignKey("organizations.Company", null=True, blank=True, on_delete=models.PROTECT, related_name="client_projects")
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=ProjectStatus.choices, default=ProjectStatus.ACTIVE)
    settings = models.JSONField(default=dict, blank=True)
    timezone = models.CharField(max_length=64, default="UTC")

    objects = ProjectManager()
    all_objects = models.Manager.from_queryset(ProjectQuerySet)()

    class Meta:
        ordering = ["project_code"]
        constraints = [
            models.UniqueConstraint(fields=["project_code", "live_marker"], name="uniq_project_code_alive"),
        ]

    def __str__(self):
        return f"{self.project_code} - {self.name}"


class ProjectCompany(UUIDModel, TimeStampedModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="company_links")
    company = models.ForeignKey("organizations.Company", on_delete=models.PROTECT, related_name="project_links")
    project_role = models.CharField(max_length=32, choices=ProjectRole.choices, default=ProjectRole.OTHER)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "company"], name="uniq_project_company")]


class Permission(UUIDModel):
    code = models.CharField(max_length=64, unique=True)
    description = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.code


class Role(UUIDModel, TimeStampedModel):
    """project IS NULL -> global system role (template usable in any project, immutable); otherwise project-specific."""

    project = models.ForeignKey(Project, null=True, blank=True, on_delete=models.CASCADE, related_name="roles")
    code = models.CharField(max_length=64)
    name = models.CharField(max_length=128)
    description = models.CharField(max_length=255, blank=True)
    is_system = models.BooleanField(default=False)
    # "global" or the project id: makes (scope, code) unique for both global and project roles
    # (a nullable project column cannot be used in a unique index on MariaDB).
    scope = models.CharField(max_length=36, editable=False, default="global")

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["scope", "code"], name="uniq_role_scope_code")]

    def save(self, *args, **kwargs):
        self.scope = str(self.project_id) if self.project_id else "global"
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {"scope"}
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class RolePermission(UUIDModel):
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="role_permissions")
    permission = models.ForeignKey(Permission, on_delete=models.CASCADE, related_name="role_permissions")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["role", "permission"], name="uniq_role_permission")]


class MembershipQuerySet(models.QuerySet):
    def effective(self):
        """Memberships that currently grant access: active membership, live project, active company, active project-company link."""
        link = ProjectCompany.objects.filter(project=OuterRef("project"), company=OuterRef("company"), is_active=True)
        return (
            self.filter(is_active=True, project__deleted_at__isnull=True, company__is_active=True, company__deleted_at__isnull=True)
            .filter(Exists(link))
        )


class ProjectMembership(UUIDModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="project_memberships")
    company = models.ForeignKey("organizations.Company", on_delete=models.PROTECT, related_name="memberships")
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="memberships")
    is_active = models.BooleanField(default=True)
    joined_at = models.DateTimeField(default=timezone.now)

    objects = MembershipQuerySet.as_manager()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "user", "company"], name="uniq_project_user_company")]
