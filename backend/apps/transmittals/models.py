"""Transmittals (formal issue/receipt of document revisions), distribution matrix and transmittal branding assets."""
from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import SoftDeleteModel, TimeStampedModel, UUIDModel


class TransmittalPurpose(UUIDModel, TimeStampedModel):
    """Configurable per project (For Review, For Approval, ...)."""

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=16)
    name = models.CharField(max_length=128)
    # Text printed in the revision block of the PDF, e.g. "Issued for review".
    issue_description = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "code"]
        constraints = [models.UniqueConstraint(fields=["project", "code"], name="uniq_transmittal_purpose_code")]

    def __str__(self):
        return self.code


class TransmittalType(models.TextChoices):
    OUTGOING = "outgoing", "Outgoing"
    INCOMING = "incoming", "Incoming"
    INTERNAL = "internal", "Internal"


class TransmittalStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    READY = "ready", "Ready"
    SENT = "sent", "Sent"
    RECEIVED = "received", "Received"
    CLOSED = "closed", "Closed"
    CANCELLED = "cancelled", "Cancelled"


EDITABLE_STATUSES = (TransmittalStatus.DRAFT, TransmittalStatus.READY)


class Transmittal(UUIDModel, TimeStampedModel, SoftDeleteModel):
    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="+")
    # Empty until the transmittal is sent (outgoing/internal: allocated by the numbering rule) or registered (incoming: the sender's number).
    transmittal_number = models.CharField(max_length=128, blank=True, default="")
    # "" for our own numbers; "in:<sender company id>" for incoming numbers, which belong to the sender's numbering system.
    number_scope_key = models.CharField(max_length=48, blank=True, default="", editable=False)
    transmittal_type = models.CharField(max_length=16, choices=TransmittalType.choices, default=TransmittalType.OUTGOING)
    status = models.CharField(max_length=16, choices=TransmittalStatus.choices, default=TransmittalStatus.DRAFT)
    sender_company = models.ForeignKey("organizations.Company", on_delete=models.PROTECT, related_name="+")
    recipient_company = models.ForeignKey("organizations.Company", on_delete=models.PROTECT, related_name="+")
    sender_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    recipient_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    attention = models.CharField(max_length=255, blank=True)
    discipline = models.ForeignKey("engineering.Discipline", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    purpose = models.ForeignKey(TransmittalPurpose, on_delete=models.PROTECT, related_name="+")
    subject = models.CharField(max_length=500)
    message = models.TextField(blank=True)  # printed as "Remarks"
    issue_date = models.DateField(null=True, blank=True)
    response_due_date = models.DateField(null=True, blank=True)
    # Revision block of the printed form (revision of the transmittal itself; meaning to be confirmed by the user).
    revision_code = models.CharField(max_length=16, default="0")
    revision_issue = models.CharField(max_length=128, default="First issue")
    sent_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    receipt_note = models.TextField(blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.TextField(blank=True)
    # Frozen copy of the header and items at the moment of sending/registering; the PDF of an issued transmittal is built from it.
    snapshot = models.JSONField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # Drafts have an empty number; live_marker stays NULL for them (see save) so they never collide.
            models.UniqueConstraint(fields=["project", "number_scope_key", "transmittal_number", "live_marker"], name="uniq_transmittal_number"),
        ]
        indexes = [models.Index(fields=["project", "status"]), models.Index(fields=["project", "transmittal_type"]),
                   models.Index(fields=["project", "transmittal_number"])]

    def save(self, *args, **kwargs):
        # The uniqueness constraint must ignore unnumbered drafts: NULLs are distinct in MariaDB unique indexes.
        if self.deleted_at is None:
            self.live_marker = True if self.transmittal_number else None
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {"live_marker"}
        super().save(*args, **kwargs)

    @property
    def is_editable(self):
        return self.status in EDITABLE_STATUSES

    def __str__(self):
        return self.transmittal_number or f"DRAFT-{str(self.id)[:8]}"


class TransmittalItem(UUIDModel):
    transmittal = models.ForeignKey(Transmittal, on_delete=models.CASCADE, related_name="items")
    document_revision = models.ForeignKey("engineering.DocumentRevision", on_delete=models.PROTECT, related_name="transmittal_items")
    sequence = models.PositiveIntegerField(default=0)
    item_note = models.TextField(blank=True)
    response_due_date = models.DateField(null=True, blank=True)
    # Reply of the recipient for this item (review code such as "A", "B", "Approved"...); free text until Phase 4 review results.
    response_code = models.CharField(max_length=64, blank=True)
    response_note = models.TextField(blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    snapshot = models.JSONField(null=True, blank=True)

    class Meta:
        ordering = ["transmittal", "sequence"]
        constraints = [models.UniqueConstraint(fields=["transmittal", "document_revision"], name="uniq_transmittal_item")]


class DistributionMethod(models.TextChoices):
    OFFICIAL = "official", "Official"
    COPY = "copy", "Copy"
    INFORMATION = "information", "Information Only"


class TransmittalCopy(UUIDModel):
    """Additional recipients (copies) of a transmittal, usually suggested by the distribution matrix."""

    transmittal = models.ForeignKey(Transmittal, on_delete=models.CASCADE, related_name="copies")
    company = models.ForeignKey("organizations.Company", on_delete=models.PROTECT, related_name="+")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    method = models.CharField(max_length=16, choices=DistributionMethod.choices, default=DistributionMethod.COPY)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["transmittal", "company"], name="uniq_transmittal_copy_company")]


class DistributionRule(UUIDModel, TimeStampedModel):
    """Who receives which documents. Empty discipline/type/package = any. The matrix suggests recipients; it never grants access."""

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="+")
    company = models.ForeignKey("organizations.Company", on_delete=models.PROTECT, related_name="+")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    discipline = models.ForeignKey("engineering.Discipline", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    document_type = models.ForeignKey("engineering.DocumentType", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    package = models.ForeignKey("engineering.ProjectPackage", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    distribution_method = models.CharField(max_length=16, choices=DistributionMethod.choices, default=DistributionMethod.OFFICIAL)
    priority = models.IntegerField(default=0)  # higher wins when several rules match the same company
    is_active = models.BooleanField(default=True)
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-priority", "company__name"]
        indexes = [models.Index(fields=["project", "is_active"])]


class BrandingKind(models.TextChoices):
    LOGO_LEFT = "logo_left", "Left logo"
    LOGO_RIGHT = "logo_right", "Right logo"
    SIGNATURE = "signature", "Signature"


class BrandingAsset(UUIDModel):
    """Images printed on transmittal PDFs: project logos, and each user's signature (per project)."""

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=16, choices=BrandingKind.choices)
    # signature: owner of the signature; logos: "" scope
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    scope = models.CharField(max_length=36, editable=False, default="")
    storage_key = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=64)
    original_filename = models.CharField(max_length=255)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    uploaded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "kind", "scope"], name="uniq_branding_asset")]

    def save(self, *args, **kwargs):
        self.scope = str(self.user_id) if self.user_id else ""
        super().save(*args, **kwargs)
