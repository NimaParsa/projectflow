from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import UUIDModel


class EntityType(models.TextChoices):
    DOCUMENT_REVISION = "document_revision", "Document revision"
    MATERIAL_REQUISITION = "material_requisition", "Material requisition"
    TECHNICAL_QUERY = "technical_query", "Technical query"


class DefinitionStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    ACTIVE = "active", "Active"
    RETIRED = "retired", "Retired"


class WorkflowDefinition(UUIDModel):
    """Versioned JSON definition. Only drafts can be edited; activating version N retires the previous active version of the same
    key. Running instances keep the version they started with."""
    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="+")
    key = models.SlugField(max_length=64)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    entity_type = models.CharField(max_length=32, choices=EntityType.choices, default=EntityType.DOCUMENT_REVISION)
    document_types = models.ManyToManyField("engineering.DocumentType", blank=True, related_name="+")  # empty = all types
    auto_start = models.BooleanField(default=True)   # start automatically (revision submitted / MR submitted)
    version = models.PositiveIntegerField(default=1)
    definition = models.JSONField(default=dict)
    status = models.CharField(max_length=16, choices=DefinitionStatus.choices, default=DefinitionStatus.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    activated_at = models.DateTimeField(null=True, blank=True)
    activated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["key", "-version"]
        constraints = [models.UniqueConstraint(fields=["project", "key", "version"], name="uniq_workflow_version")]

    def __str__(self):
        return f"{self.key} v{self.version}"


class InstanceStatus(models.TextChoices):
    RUNNING = "running", "Running"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"


class WorkflowInstance(UUIDModel):
    definition = models.ForeignKey(WorkflowDefinition, on_delete=models.PROTECT, related_name="instances")
    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="+")
    entity_type = models.CharField(max_length=32)
    entity_id = models.UUIDField()
    entity_label = models.CharField(max_length=255, blank=True)
    current_state = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=16, choices=InstanceStatus.choices, default=InstanceStatus.RUNNING)
    outcome = models.CharField(max_length=32, blank=True)
    # True while running, NULL afterwards: at most one running instance per entity (MariaDB has no partial unique index).
    running_marker = models.BooleanField(null=True, default=True, editable=False)
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    started_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["entity_type", "entity_id"]), models.Index(fields=["project", "status"])]
        constraints = [models.UniqueConstraint(fields=["entity_type", "entity_id", "running_marker"], name="uniq_running_instance")]


class TaskStatus(models.TextChoices):
    OPEN = "open", "Open"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"


class WorkflowTask(UUIDModel):
    instance = models.ForeignKey(WorkflowInstance, on_delete=models.CASCADE, related_name="tasks")
    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="+")
    step_id = models.CharField(max_length=64)
    step_name = models.CharField(max_length=255, blank=True)
    task_type = models.CharField(max_length=16, default="review")   # review | approval | action
    visit = models.PositiveIntegerField(default=1)                   # nth time this step is entered (loops)
    assigned_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    assigned_role = models.ForeignKey("projects.Role", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    assigned_company = models.ForeignKey("organizations.Company", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=16, choices=TaskStatus.choices, default=TaskStatus.OPEN)
    due_date = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    decision = models.CharField(max_length=32, blank=True)
    comments = models.TextField(blank=True)
    reminded_at = models.DateTimeField(null=True, blank=True)
    overdue_notified_at = models.DateTimeField(null=True, blank=True)
    escalated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["project", "status", "due_date"]), models.Index(fields=["assigned_user", "status"])]


class WorkflowActionLog(UUIDModel):
    instance = models.ForeignKey(WorkflowInstance, on_delete=models.CASCADE, related_name="log")
    task = models.ForeignKey(WorkflowTask, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=64)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    old_state = models.CharField(max_length=64, blank=True)
    new_state = models.CharField(max_length=64, blank=True)
    timestamp = models.DateTimeField(default=timezone.now)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["timestamp"]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("Workflow history is append-only.")
        super().save(*args, **kwargs)
