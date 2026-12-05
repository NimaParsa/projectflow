from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import UUIDModel


class EmailStatus(models.TextChoices):
    NONE = "none", "Not e-mailed"
    PENDING = "pending", "Pending"
    SENT = "sent", "Sent"
    FAILED = "failed", "Failed"


class Notification(UUIDModel):
    project = models.ForeignKey("projects.Project", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    notification_type = models.CharField(max_length=64)
    title = models.CharField(max_length=255)
    message = models.TextField(blank=True)
    entity_type = models.CharField(max_length=64, blank=True)
    entity_id = models.UUIDField(null=True, blank=True)
    link = models.CharField(max_length=255, blank=True)        # in-app route, e.g. /mdr/<id>
    event_id = models.UUIDField(null=True, blank=True)          # source outbox event (dedup)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True, blank=True)
    email_status = models.CharField(max_length=8, choices=EmailStatus.choices, default=EmailStatus.NONE)
    email_attempts = models.PositiveSmallIntegerField(default=0)
    email_error = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["recipient", "is_read", "created_at"]), models.Index(fields=["email_status"])]
        constraints = [models.UniqueConstraint(fields=["event_id", "recipient", "notification_type"], name="uniq_notification_per_event")]


class NotificationPreference(UUIDModel):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_preference")
    email_enabled = models.BooleanField(default=True)
    muted_types = models.JSONField(default=list, blank=True)   # notification types the user does not want at all
