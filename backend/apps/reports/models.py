from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import UUIDModel


class FinalBookStatus(models.TextChoices):
    QUEUED = "queued", "Queued"
    RUNNING = "running", "Running"
    READY = "ready", "Ready"
    FAILED = "failed", "Failed"


class FinalBook(UUIDModel):
    """A handover package ("Final Book"): selected revisions' files with their real names in a folder tree, an MDR index and a
    SHA-256 manifest, zipped and kept in the attachments storage."""
    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=255)
    options = models.JSONField(default=dict, blank=True)        # revision mode + filters
    status = models.CharField(max_length=16, choices=FinalBookStatus.choices, default=FinalBookStatus.QUEUED)
    storage_key = models.CharField(max_length=255, blank=True)
    file_size = models.BigIntegerField(null=True, blank=True)
    checksum = models.CharField(max_length=64, blank=True)
    document_count = models.PositiveIntegerField(default=0)
    file_count = models.PositiveIntegerField(default=0)
    missing_files = models.JSONField(default=list, blank=True)
    error = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
