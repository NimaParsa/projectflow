"""Procurement (Blueprint section 14): materials, MTO, material requisitions, purchase packages, purchase orders, vendor document
list (VDRL) and expediting. Information management only; this is not an ERP / financial procurement system."""
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel, UUIDModel


class Scoped(models.Model):
    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="+")

    class Meta:
        abstract = True


QTY = dict(max_digits=18, decimal_places=4, validators=[MinValueValidator(Decimal("0"))])


class PackageStatus(models.TextChoices):
    PLANNING = "planning", "Planning"
    RFQ = "rfq", "RFQ / Inquiry"
    BID_EVALUATION = "bid_evaluation", "Bid evaluation"
    AWARDED = "awarded", "Awarded"
    CLOSED = "closed", "Closed"
    CANCELLED = "cancelled", "Cancelled"


class PurchasePackage(UUIDModel, TimeStampedModel, Scoped):
    package_number = models.CharField(max_length=64)
    title = models.CharField(max_length=255)
    package_type = models.CharField(max_length=32, default="equipment")   # equipment | bulk | service | other (free, configurable)
    discipline = models.ForeignKey("engineering.Discipline", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=16, choices=PackageStatus.choices, default=PackageStatus.PLANNING)
    responsible_company = models.ForeignKey("organizations.Company", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    responsible_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    planned_award_date = models.DateField(null=True, blank=True)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["package_number"]
        constraints = [models.UniqueConstraint(fields=["project", "package_number"], name="uniq_purchase_package_number")]

    def __str__(self):
        return self.package_number


class MaterialStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    ON_HOLD = "on_hold", "On hold"
    OBSOLETE = "obsolete", "Obsolete"


class Material(UUIDModel, TimeStampedModel, Scoped):
    material_code = models.CharField(max_length=64)
    description = models.TextField()
    material_type = models.CharField(max_length=64, blank=True)     # e.g. pipe, valve, cable, equipment
    tag_number = models.CharField(max_length=64, blank=True)
    discipline = models.ForeignKey("engineering.Discipline", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    unit = models.CharField(max_length=16, default="EA")
    quantity = models.DecimalField(default=Decimal("0"), **QTY)      # design quantity (MTO lines add up separately)
    package = models.ForeignKey(PurchasePackage, null=True, blank=True, on_delete=models.SET_NULL, related_name="materials")
    status = models.CharField(max_length=16, choices=MaterialStatus.choices, default=MaterialStatus.ACTIVE)
    metadata = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["material_code"]
        constraints = [models.UniqueConstraint(fields=["project", "material_code"], name="uniq_material_code")]
        indexes = [models.Index(fields=["project", "discipline"]), models.Index(fields=["project", "package"])]

    def __str__(self):
        return self.material_code


class MTOItem(UUIDModel, Scoped):
    """A material take-off line: quantity of a material taken from a source document revision (or another reference)."""
    material = models.ForeignKey(Material, on_delete=models.PROTECT, related_name="mto_items")
    document_revision = models.ForeignKey("engineering.DocumentRevision", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(**QTY)
    unit = models.CharField(max_length=16)
    source_reference = models.CharField(max_length=255, blank=True)
    remarks = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at"]


class MRStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    UNDER_REVIEW = "under_review", "Under review"
    APPROVED = "approved", "Approved"
    RETURNED = "returned", "Returned for revision"
    ISSUED = "issued", "Issued for purchase"
    CANCELLED = "cancelled", "Cancelled"


class MaterialRequisition(UUIDModel, TimeStampedModel, Scoped):
    mr_number = models.CharField(max_length=64)
    revision_code = models.CharField(max_length=8, default="0")
    title = models.CharField(max_length=255)
    discipline = models.ForeignKey("engineering.Discipline", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    package = models.ForeignKey(PurchasePackage, null=True, blank=True, on_delete=models.PROTECT, related_name="requisitions")
    status = models.CharField(max_length=16, choices=MRStatus.choices, default=MRStatus.DRAFT)
    requested_date = models.DateField(default=timezone.localdate)
    required_date = models.DateField(null=True, blank=True)
    remarks = models.TextField(blank=True)
    review_result = models.CharField(max_length=32, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["project", "mr_number", "revision_code"], name="uniq_mr_number_rev")]

    def __str__(self):
        return f"{self.mr_number} Rev {self.revision_code}"


class MRItem(UUIDModel):
    requisition = models.ForeignKey(MaterialRequisition, on_delete=models.CASCADE, related_name="items")
    line_no = models.PositiveIntegerField()
    material = models.ForeignKey(Material, null=True, blank=True, on_delete=models.PROTECT, related_name="mr_items")
    description = models.TextField()
    quantity = models.DecimalField(**QTY)
    unit = models.CharField(max_length=16)
    specification = models.TextField(blank=True)
    required_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["line_no"]
        constraints = [models.UniqueConstraint(fields=["requisition", "line_no"], name="uniq_mr_line")]


class POStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    ISSUED = "issued", "Issued"
    IN_PROGRESS = "in_progress", "In progress (manufacturing)"
    SHIPPED = "shipped", "Shipped"
    DELIVERED = "delivered", "Delivered"
    CLOSED = "closed", "Closed"
    CANCELLED = "cancelled", "Cancelled"


class PurchaseOrder(UUIDModel, TimeStampedModel, Scoped):
    po_number = models.CharField(max_length=64)
    title = models.CharField(max_length=255, blank=True)
    vendor = models.ForeignKey("organizations.Company", on_delete=models.PROTECT, related_name="+")
    purchase_package = models.ForeignKey(PurchasePackage, null=True, blank=True, on_delete=models.PROTECT, related_name="purchase_orders")
    requisition = models.ForeignKey(MaterialRequisition, null=True, blank=True, on_delete=models.SET_NULL, related_name="purchase_orders")
    issue_date = models.DateField(null=True, blank=True)
    delivery_date = models.DateField(null=True, blank=True)            # contractual
    forecast_delivery_date = models.DateField(null=True, blank=True)
    actual_delivery_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=POStatus.choices, default=POStatus.DRAFT)
    currency = models.CharField(max_length=8, blank=True)
    responsible_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    metadata = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["po_number"]
        constraints = [models.UniqueConstraint(fields=["project", "po_number"], name="uniq_po_number")]

    def __str__(self):
        return self.po_number


class POMilestone(UUIDModel):
    """Expediting milestone (e.g. kick-off meeting, drawings approved, FAT, ready for shipment, delivered)."""
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="milestones")
    name = models.CharField(max_length=255)
    sort_order = models.PositiveIntegerField(default=0)
    planned_date = models.DateField(null=True, blank=True)
    forecast_date = models.DateField(null=True, blank=True)
    actual_date = models.DateField(null=True, blank=True)
    responsible_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    notes = models.TextField(blank=True)
    delay_notified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["sort_order", "planned_date"]


class ExpeditingNote(UUIDModel):
    """Vendor follow-up note (append-only)."""
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="notes")
    text = models.TextField()
    follow_up_date = models.DateField(null=True, blank=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]


class VendorDocumentStatus(models.TextChoices):
    PLANNED = "planned", "Planned"
    SUBMITTED = "submitted", "Submitted"
    UNDER_REVIEW = "under_review", "Under review"
    REVIEWED = "reviewed", "Reviewed"           # final result is in review_result
    VOID = "void", "Void"


class VendorDocument(UUIDModel, TimeStampedModel, Scoped):
    """One row of the Vendor Document Requirement List. Submissions, revisions, review workflow, comments and transmittals reuse the
    engineering document linked in `document` (created from the row with one action)."""
    purchase_order = models.ForeignKey(PurchaseOrder, null=True, blank=True, on_delete=models.PROTECT, related_name="vendor_documents")
    purchase_package = models.ForeignKey(PurchasePackage, null=True, blank=True, on_delete=models.PROTECT, related_name="vendor_documents")
    vendor = models.ForeignKey("organizations.Company", on_delete=models.PROTECT, related_name="+")
    document_type = models.ForeignKey("engineering.DocumentType", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    discipline = models.ForeignKey("engineering.Discipline", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    vendor_document_number = models.CharField(max_length=128, blank=True)
    document_title = models.CharField(max_length=500)
    document = models.ForeignKey("engineering.Document", null=True, blank=True, on_delete=models.SET_NULL, related_name="vendor_entries")
    planned_submission_date = models.DateField(null=True, blank=True)
    actual_submission_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=VendorDocumentStatus.choices, default=VendorDocumentStatus.PLANNED)
    review_result = models.CharField(max_length=32, blank=True)
    responsible_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    remarks = models.TextField(blank=True)
    overdue_notified_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["planned_submission_date", "document_title"]
        indexes = [models.Index(fields=["project", "vendor"]), models.Index(fields=["project", "status"])]
