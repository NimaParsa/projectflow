from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.core.models import SoftDeleteModel, TimeStampedModel, UUIDModel


class ProjectScoped(models.Model):
    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="+")

    class Meta:
        abstract = True


# ------------------------------------------------------------------ configuration (all per project, none hard-coded)
class Discipline(UUIDModel, TimeStampedModel, ProjectScoped):
    code = models.CharField(max_length=16)
    name = models.CharField(max_length=128)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "code"]
        constraints = [models.UniqueConstraint(fields=["project", "code"], name="uniq_discipline_code")]

    def __str__(self):
        return self.code


class ProjectPackage(UUIDModel, TimeStampedModel, ProjectScoped):
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["project", "code"], name="uniq_package_code")]

    def __str__(self):
        return self.code


class DocumentType(UUIDModel, TimeStampedModel, ProjectScoped):
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=128)
    discipline = models.ForeignKey(Discipline, null=True, blank=True, on_delete=models.PROTECT, related_name="document_types")
    default_weight = models.DecimalField(max_digits=10, decimal_places=4, default=Decimal("1"), validators=[MinValueValidator(0)])
    planned_duration_days = models.PositiveIntegerField(null=True, blank=True)
    required_metadata = models.JSONField(default=list, blank=True)    # list of metadata keys required on documents of this type
    allowed_file_types = models.JSONField(default=list, blank=True)   # list of extensions; empty = project default
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["project", "code"], name="uniq_doctype_code")]

    def __str__(self):
        return self.code


class StatusCategory(models.TextChoices):
    DRAFT = "draft", "Draft"
    SUBMITTED = "submitted", "Submitted"
    UNDER_REVIEW = "under_review", "Under Review"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    RELEASED = "released", "Released"
    CLOSED = "closed", "Closed"


class DocumentStatus(UUIDModel, TimeStampedModel, ProjectScoped):
    code = models.CharField(max_length=16)
    name = models.CharField(max_length=128)
    description = models.CharField(max_length=255, blank=True)
    color = models.CharField(max_length=16, default="#8c8c8c")
    category = models.CharField(max_length=16, choices=StatusCategory.choices, default=StatusCategory.DRAFT)
    is_terminal = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    progress_contribution = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0"),
                                                validators=[MinValueValidator(0), MaxValueValidator(100)])
    requires_workflow = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)
    allowed_next = models.ManyToManyField("self", symmetrical=False, blank=True, related_name="allowed_from")

    class Meta:
        ordering = ["sort_order", "code"]
        verbose_name_plural = "document statuses"
        constraints = [models.UniqueConstraint(fields=["project", "code"], name="uniq_status_code")]

    def __str__(self):
        return self.code


class NumberingRule(UUIDModel, TimeStampedModel, ProjectScoped):
    entity_type = models.CharField(max_length=32, default="document")
    pattern = models.CharField(max_length=255)
    sequence_scope = models.JSONField(default=list, blank=True)  # tokens that partition the counter, e.g. ["DISCIPLINE","DOCUMENT_TYPE"]
    sequence_padding = models.PositiveSmallIntegerField(default=4)
    reset_rule = models.CharField(max_length=16, choices=[("never", "Never"), ("yearly", "Yearly")], default="never")
    is_active = models.BooleanField(default=True)


class NumberingSequence(UUIDModel, ProjectScoped):
    entity_type = models.CharField(max_length=32)
    scope_key = models.CharField(max_length=255)
    value = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "entity_type", "scope_key"], name="uniq_numbering_sequence")]


# ------------------------------------------------------------------ documents
class Priority(models.TextChoices):
    LOW = "low", "Low"
    NORMAL = "normal", "Normal"
    HIGH = "high", "High"
    CRITICAL = "critical", "Critical"


class Lifecycle(models.TextChoices):
    ACTIVE = "active", "Active"
    ON_HOLD = "on_hold", "On Hold"
    CANCELLED = "cancelled", "Cancelled"
    ARCHIVED = "archived", "Archived"


class Document(UUIDModel, TimeStampedModel, SoftDeleteModel, ProjectScoped):
    """An MDR item (not a file)."""

    package = models.ForeignKey(ProjectPackage, null=True, blank=True, on_delete=models.PROTECT, related_name="documents")
    document_number = models.CharField(max_length=128)
    # "" when numbers are unique per project, the package id when unique per package (project setting numbering_scope).
    number_scope_key = models.CharField(max_length=36, blank=True, default="", editable=False)
    title = models.CharField(max_length=500)
    discipline = models.ForeignKey(Discipline, null=True, blank=True, on_delete=models.PROTECT, related_name="documents")
    document_type = models.ForeignKey(DocumentType, null=True, blank=True, on_delete=models.PROTECT, related_name="documents")
    originator_company = models.ForeignKey("organizations.Company", null=True, blank=True, on_delete=models.PROTECT, related_name="originated_documents")
    responsible_company = models.ForeignKey("organizations.Company", null=True, blank=True, on_delete=models.PROTECT, related_name="responsible_documents")
    planned_date = models.DateField(null=True, blank=True)
    forecast_date = models.DateField(null=True, blank=True)
    actual_date = models.DateField(null=True, blank=True)
    document_priority = models.CharField(max_length=16, choices=Priority.choices, default=Priority.NORMAL)
    document_weight = models.DecimalField(max_digits=10, decimal_places=4, default=Decimal("1"), validators=[MinValueValidator(0)])
    current_revision = models.ForeignKey("DocumentRevision", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    current_status = models.ForeignKey(DocumentStatus, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    lifecycle_status = models.CharField(max_length=16, choices=Lifecycle.choices, default=Lifecycle.ACTIVE)
    metadata = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["document_number"]
        constraints = [
            models.UniqueConstraint(fields=["project", "number_scope_key", "document_number", "live_marker"], name="uniq_document_number"),
        ]
        indexes = [
            models.Index(fields=["project", "discipline", "current_status"]),
            models.Index(fields=["project", "planned_date"]),
            models.Index(fields=["project", "document_type"]),
            models.Index(fields=["project", "package"]),
            models.Index(fields=["project", "document_number"]),
            models.Index(fields=["project", "lifecycle_status"]),
        ]

    def __str__(self):
        return self.document_number


class RevisionType(models.TextChoices):
    PRELIMINARY = "preliminary", "Preliminary"
    INTERNAL = "internal", "Internal"
    OFFICIAL = "official", "Official"
    AS_BUILT = "as_built", "As-Built"


class DocumentRevision(UUIDModel):
    document = models.ForeignKey(Document, on_delete=models.PROTECT, related_name="revisions")
    revision_code = models.CharField(max_length=16)
    revision_sequence = models.PositiveIntegerField()
    revision_type = models.CharField(max_length=16, choices=RevisionType.choices, default=RevisionType.INTERNAL)
    review_status = models.ForeignKey(DocumentStatus, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    review_result = models.CharField(max_length=32, blank=True)   # last workflow result (Phase 4), e.g. approved_with_comments
    issue_status = models.ForeignKey(DocumentStatus, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    revision_date = models.DateField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    description = models.TextField(blank=True)
    change_summary = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["document", "revision_sequence"]
        constraints = [
            models.UniqueConstraint(fields=["document", "revision_code"], name="uniq_revision_code"),
            models.UniqueConstraint(fields=["document", "revision_sequence"], name="uniq_revision_sequence"),
        ]

    @property
    def is_closed(self):
        return self.closed_at is not None


class DocumentStatusHistory(UUIDModel):
    document_revision = models.ForeignKey(DocumentRevision, on_delete=models.PROTECT, related_name="status_history")
    old_status = models.ForeignKey(DocumentStatus, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    new_status = models.ForeignKey(DocumentStatus, on_delete=models.PROTECT, related_name="+")
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    changed_at = models.DateTimeField(default=timezone.now)
    reason = models.TextField(blank=True)

    class Meta:
        ordering = ["changed_at"]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("Status history is append-only.")
        super().save(*args, **kwargs)


# ------------------------------------------------------------------ attachments & imports
class Attachment(UUIDModel, SoftDeleteModel, ProjectScoped):
    document_revision = models.ForeignKey(DocumentRevision, null=True, blank=True, on_delete=models.PROTECT, related_name="attachments")
    entity_type = models.CharField(max_length=64)
    entity_id = models.UUIDField()
    original_filename = models.CharField(max_length=255)
    stored_filename = models.CharField(max_length=64)          # random, never derived from user input
    storage_key = models.CharField(max_length=255)             # relative key inside the storage (location-independent)
    mime_type = models.CharField(max_length=128)
    file_size = models.BigIntegerField()
    checksum = models.CharField(max_length=64)                 # sha256 hex
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    uploaded_at = models.DateTimeField(default=timezone.now)
    description = models.TextField(blank=True)
    is_primary = models.BooleanField(default=False)

    class Meta:
        ordering = ["-uploaded_at"]
        indexes = [models.Index(fields=["entity_type", "entity_id"]), models.Index(fields=["project", "document_revision"])]


class ImportJob(UUIDModel, TimeStampedModel, ProjectScoped):
    STATUSES = [("uploaded", "Uploaded"), ("validated", "Validated"), ("completed", "Completed"), ("failed", "Failed")]
    entity = models.CharField(max_length=32, default="mdr")
    original_filename = models.CharField(max_length=255)
    storage_key = models.CharField(max_length=255)
    status = models.CharField(max_length=16, choices=STATUSES, default="uploaded")
    sheet = models.CharField(max_length=255, blank=True)
    mode = models.CharField(max_length=16, default="create")
    mapping = models.JSONField(default=dict, blank=True)
    summary = models.JSONField(default=dict, blank=True)
    errors = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at"]
