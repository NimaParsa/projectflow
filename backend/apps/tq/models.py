"""Technical Query management (Blueprint section 13): register, submit, assign, answer, clarify, close and reopen technical queries.
Construction management is out of scope; only TQs are covered."""
from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel, UUIDModel


class TQStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SUBMITTED = "submitted", "Submitted"
    ASSIGNED = "assigned", "Assigned"
    UNDER_REVIEW = "under_review", "Under review"
    ANSWERED = "answered", "Answered"
    CLARIFICATION = "clarification_required", "Clarification required"
    CLOSED = "closed", "Closed"
    CANCELLED = "cancelled", "Cancelled"


OPEN_STATUSES = (TQStatus.SUBMITTED, TQStatus.ASSIGNED, TQStatus.UNDER_REVIEW, TQStatus.CLARIFICATION)


class TQPriority(models.TextChoices):
    LOW = "low", "Low"
    NORMAL = "normal", "Normal"
    HIGH = "high", "High"
    CRITICAL = "critical", "Critical"


class TechnicalQuery(UUIDModel, TimeStampedModel):
    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="+")
    tq_number = models.CharField(max_length=64)
    subject = models.CharField(max_length=500)
    description = models.TextField()
    proposed_solution = models.TextField(blank=True)
    discipline = models.ForeignKey("engineering.Discipline", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    package = models.ForeignKey("engineering.ProjectPackage", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    purchase_package = models.ForeignKey("procurement.PurchasePackage", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    raised_by_company = models.ForeignKey("organizations.Company", on_delete=models.PROTECT, related_name="+")
    assigned_to_company = models.ForeignKey("organizations.Company", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    assigned_to_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    priority = models.CharField(max_length=16, choices=TQPriority.choices, default=TQPriority.NORMAL)
    status = models.CharField(max_length=24, choices=TQStatus.choices, default=TQStatus.DRAFT)
    cost_impact = models.BooleanField(default=False)
    schedule_impact = models.BooleanField(default=False)
    raised_date = models.DateField(default=timezone.localdate)
    submitted_at = models.DateTimeField(null=True, blank=True)
    response_due_date = models.DateField(null=True, blank=True)
    answered_date = models.DateField(null=True, blank=True)
    closed_date = models.DateField(null=True, blank=True)
    review_result = models.CharField(max_length=32, blank=True)          # result of the optional TQ approval workflow
    related_documents = models.ManyToManyField("engineering.Document", blank=True, related_name="technical_queries")
    overdue_notified_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["project", "tq_number"], name="uniq_tq_number")]
        indexes = [models.Index(fields=["project", "status"]), models.Index(fields=["project", "response_due_date"]),
                   models.Index(fields=["project", "discipline"])]

    def __str__(self):
        return self.tq_number

    @property
    def is_overdue(self):
        return bool(self.response_due_date and self.status in OPEN_STATUSES and self.response_due_date < timezone.localdate())


class ResponseKind(models.TextChoices):
    RESPONSE = "response", "Response"
    CLARIFICATION_REQUEST = "clarification_request", "Clarification request"
    NOTE = "note", "Note"


class TQResponse(UUIDModel):
    """Append-only history of answers, clarification requests and notes. The official answer is the last row with is_official=True."""
    technical_query = models.ForeignKey(TechnicalQuery, on_delete=models.CASCADE, related_name="responses")
    response_number = models.PositiveIntegerField()
    kind = models.CharField(max_length=24, choices=ResponseKind.choices, default=ResponseKind.RESPONSE)
    response_text = models.TextField()
    responded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    responded_by_company = models.ForeignKey("organizations.Company", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    response_date = models.DateTimeField(default=timezone.now)
    is_official = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["response_number"]
        constraints = [models.UniqueConstraint(fields=["technical_query", "response_number"], name="uniq_tq_response_number")]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("TQ responses are append-only.")
        super().save(*args, **kwargs)
