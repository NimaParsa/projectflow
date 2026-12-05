"""Comment sheets (one review round of one reviewer company on one document revision) and their comments."""
from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel, UUIDModel


class SheetStatus(models.TextChoices):
    OPEN = "open", "Open"
    CLOSED = "closed", "Closed"


class CommentSheet(UUIDModel, TimeStampedModel):
    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="+")
    document_revision = models.ForeignKey("engineering.DocumentRevision", on_delete=models.PROTECT, related_name="comment_sheets")
    transmittal = models.ForeignKey("transmittals.Transmittal", null=True, blank=True, on_delete=models.PROTECT, related_name="comment_sheets")
    reviewer_company = models.ForeignKey("organizations.Company", on_delete=models.PROTECT, related_name="+")
    review_round = models.PositiveIntegerField()
    status = models.CharField(max_length=16, choices=SheetStatus.choices, default=SheetStatus.OPEN)
    received_at = models.DateTimeField(default=timezone.now)
    due_date = models.DateField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    remarks = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["document_revision", "review_round", "created_at"]
        constraints = [models.UniqueConstraint(fields=["document_revision", "reviewer_company", "review_round"], name="uniq_comment_sheet_round")]
        indexes = [models.Index(fields=["project", "status"])]

    @property
    def sheet_number(self):
        rev = self.document_revision
        return f"{rev.document.document_number}-R{rev.revision_code}-CS{self.review_round:02d}-{self.reviewer_company.company_code}"


class CommentType(models.TextChoices):
    TECHNICAL = "technical", "Technical"
    GENERAL = "general", "General"
    EDITORIAL = "editorial", "Editorial"
    SAFETY = "safety", "Safety"
    DESIGN = "design", "Design"
    OTHER = "other", "Other"


class CommentPriority(models.TextChoices):
    LOW = "low", "Low"
    MEDIUM = "medium", "Medium"
    HIGH = "high", "High"
    CRITICAL = "critical", "Critical"


class Resolution(models.TextChoices):
    OPEN = "open", "Open"
    ANSWERED = "answered", "Answered"
    RESOLVED = "resolved", "Resolved"
    CLOSED = "closed", "Closed"
    REJECTED = "rejected", "Rejected"


OUTSTANDING = (Resolution.OPEN, Resolution.ANSWERED)


class Comment(UUIDModel, TimeStampedModel):
    sheet = models.ForeignKey(CommentSheet, on_delete=models.CASCADE, related_name="comments")
    comment_number = models.PositiveIntegerField()
    comment_text = models.TextField()
    comment_type = models.CharField(max_length=16, choices=CommentType.choices, default=CommentType.TECHNICAL)
    discipline = models.ForeignKey("engineering.Discipline", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    page_number = models.CharField(max_length=32, blank=True)
    drawing_reference = models.CharField(max_length=128, blank=True)
    priority = models.CharField(max_length=16, choices=CommentPriority.choices, default=CommentPriority.MEDIUM)
    response_text = models.TextField(blank=True)
    responded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    responded_at = models.DateTimeField(null=True, blank=True)
    resolution_status = models.CharField(max_length=16, choices=Resolution.choices, default=Resolution.OPEN)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    resolved_at = models.DateTimeField(null=True, blank=True)
    # Set on the copy when an outstanding comment is carried to the next revision (the original is kept unchanged).
    carried_from = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="carried_to")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["sheet", "comment_number"]
        constraints = [models.UniqueConstraint(fields=["sheet", "comment_number"], name="uniq_comment_number")]


class CommentEvent(UUIDModel):
    """Append-only history of a comment: text edits, responses and every resolution change."""

    comment = models.ForeignKey(Comment, on_delete=models.CASCADE, related_name="events")
    action = models.CharField(max_length=32)
    old_status = models.CharField(max_length=16, blank=True)
    new_status = models.CharField(max_length=16, blank=True)
    text = models.TextField(blank=True)  # response text, new comment text, or the reason given
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["at"]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("Comment history is append-only.")
        super().save(*args, **kwargs)
