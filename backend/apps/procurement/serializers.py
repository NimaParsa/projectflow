from django.utils import timezone
from rest_framework import serializers

from apps.accounts.models import User
from apps.engineering.models import Discipline, DocumentRevision, DocumentType, Document
from apps.organizations.models import Company

from .models import (ExpeditingNote, Material, MaterialRequisition, MRItem, MTOItem, POMilestone, PurchaseOrder, PurchasePackage,
                     VendorDocument)


def _u(u):
    return {"id": str(u.id), "username": u.username, "full_name": u.get_full_name()} if u else None


def _c(c):
    return {"id": str(c.id), "company_code": c.company_code, "name": c.name} if c else None


class NullToBlank:
    """The UI sends null for an emptied optional field; text columns are NOT NULL, so null becomes ""."""

    def to_internal_value(self, data):
        if hasattr(data, "items"):
            data = {k: ("" if v is None and isinstance(self.fields.get(k), serializers.CharField) and not self.fields[k].allow_null else v)
                    for k, v in data.items()}
        return super().to_internal_value(data)


class Base(NullToBlank, serializers.ModelSerializer):
    """Read: nested labels. Write: ids (the service checks they belong to the project)."""


class PackageSerializer(Base):
    discipline_code = serializers.CharField(source="discipline.code", read_only=True, default=None)
    responsible_company_detail = serializers.SerializerMethodField()
    responsible_user_detail = serializers.SerializerMethodField()
    counts = serializers.SerializerMethodField()
    discipline = serializers.PrimaryKeyRelatedField(queryset=Discipline.objects.all(), required=False, allow_null=True)
    responsible_company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all(), required=False, allow_null=True)
    responsible_user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), required=False, allow_null=True)

    class Meta:
        model = PurchasePackage
        fields = ["id", "package_number", "title", "package_type", "discipline", "discipline_code", "status", "responsible_company",
                  "responsible_company_detail", "responsible_user", "responsible_user_detail", "planned_award_date", "description", "counts",
                  "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_responsible_company_detail(self, o):
        return _c(o.responsible_company)

    def get_responsible_user_detail(self, o):
        return _u(o.responsible_user)

    def get_counts(self, o):
        return {"materials": o.materials.count(), "requisitions": o.requisitions.count(), "purchase_orders": o.purchase_orders.count(),
                "vendor_documents": o.vendor_documents.count()}


class MaterialSerializer(Base):
    discipline = serializers.PrimaryKeyRelatedField(queryset=Discipline.objects.all(), required=False, allow_null=True)
    package = serializers.PrimaryKeyRelatedField(queryset=PurchasePackage.objects.all(), required=False, allow_null=True)
    discipline_code = serializers.CharField(source="discipline.code", read_only=True, default=None)
    package_number = serializers.CharField(source="package.package_number", read_only=True, default=None)
    mto_quantity = serializers.DecimalField(max_digits=20, decimal_places=4, read_only=True, default=None)
    requested_quantity = serializers.DecimalField(max_digits=20, decimal_places=4, read_only=True, default=None)

    class Meta:
        model = Material
        fields = ["id", "material_code", "description", "material_type", "tag_number", "discipline", "discipline_code", "unit", "quantity",
                  "package", "package_number", "status", "metadata", "mto_quantity", "requested_quantity", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class MTOSerializer(Base):
    material = serializers.PrimaryKeyRelatedField(queryset=Material.objects.all())
    document_revision = serializers.PrimaryKeyRelatedField(queryset=DocumentRevision.objects.all(), required=False, allow_null=True)
    material_code = serializers.CharField(source="material.material_code", read_only=True)
    material_description = serializers.CharField(source="material.description", read_only=True)
    document = serializers.SerializerMethodField()
    unit = serializers.CharField(max_length=16, required=False, allow_blank=True)
    created_by_detail = serializers.SerializerMethodField()

    class Meta:
        model = MTOItem
        fields = ["id", "material", "material_code", "material_description", "document_revision", "document", "quantity", "unit",
                  "source_reference", "remarks", "created_by_detail", "created_at"]
        read_only_fields = ["id", "created_at"]

    def get_document(self, o):
        r = o.document_revision
        return {"id": str(r.document_id), "document_number": r.document.document_number, "revision_code": r.revision_code} if r else None

    def get_created_by_detail(self, o):
        return _u(o.created_by)


class MRItemSerializer(NullToBlank, serializers.ModelSerializer):
    material = serializers.PrimaryKeyRelatedField(queryset=Material.objects.all(), required=False, allow_null=True)
    material_code = serializers.CharField(source="material.material_code", read_only=True, default=None)
    description = serializers.CharField(required=False, allow_blank=True)
    unit = serializers.CharField(max_length=16, required=False, allow_blank=True)

    class Meta:
        model = MRItem
        fields = ["id", "line_no", "material", "material_code", "description", "quantity", "unit", "specification", "required_date"]
        read_only_fields = ["id", "line_no"]


class MRSerializer(Base):
    discipline = serializers.PrimaryKeyRelatedField(queryset=Discipline.objects.all(), required=False, allow_null=True)
    package = serializers.PrimaryKeyRelatedField(queryset=PurchasePackage.objects.all(), required=False, allow_null=True)
    discipline_code = serializers.CharField(source="discipline.code", read_only=True, default=None)
    package_number = serializers.CharField(source="package.package_number", read_only=True, default=None)
    mr_number = serializers.CharField(max_length=64, required=False, allow_blank=True)
    items = MRItemSerializer(many=True, required=False)
    item_count = serializers.SerializerMethodField()
    created_by_detail = serializers.SerializerMethodField()
    workflow = serializers.SerializerMethodField()

    class Meta:
        model = MaterialRequisition
        fields = ["id", "mr_number", "revision_code", "title", "discipline", "discipline_code", "package", "package_number", "status",
                  "requested_date", "required_date", "remarks", "review_result", "items", "item_count", "created_by_detail", "workflow",
                  "created_at", "updated_at"]
        read_only_fields = ["id", "revision_code", "status", "review_result", "created_at", "updated_at"]

    def get_item_count(self, o):
        return o.items.count()

    def get_created_by_detail(self, o):
        return _u(o.created_by)

    def get_workflow(self, o):
        from apps.workflow.models import WorkflowInstance
        i = WorkflowInstance.objects.filter(entity_type="material_requisition", entity_id=o.id).order_by("-started_at").first()
        return {"id": str(i.id), "status": i.status, "current_state": i.current_state, "outcome": i.outcome} if i else None


class MilestoneSerializer(NullToBlank, serializers.ModelSerializer):
    responsible_user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), required=False, allow_null=True)
    responsible_user_detail = serializers.SerializerMethodField()
    delay_days = serializers.SerializerMethodField()

    class Meta:
        model = POMilestone
        fields = ["id", "name", "sort_order", "planned_date", "forecast_date", "actual_date", "responsible_user", "responsible_user_detail", "notes",
                  "delay_days"]
        read_only_fields = ["id"]

    def get_responsible_user_detail(self, o):
        return _u(o.responsible_user)

    def get_delay_days(self, o):
        """Positive = late: (actual or forecast or today-if-past-plan) minus planned."""
        if not o.planned_date:
            return None
        ref = o.actual_date or o.forecast_date or max(timezone.localdate(), o.planned_date)
        return (ref - o.planned_date).days


class NoteSerializer(NullToBlank, serializers.ModelSerializer):
    author = serializers.SerializerMethodField()

    class Meta:
        model = ExpeditingNote
        fields = ["id", "text", "follow_up_date", "author", "created_at"]
        read_only_fields = ["id", "author", "created_at"]

    def get_author(self, o):
        return _u(o.author)


class POSerializer(Base):
    vendor = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all())
    purchase_package = serializers.PrimaryKeyRelatedField(queryset=PurchasePackage.objects.all(), required=False, allow_null=True)
    requisition = serializers.PrimaryKeyRelatedField(queryset=MaterialRequisition.objects.all(), required=False, allow_null=True)
    responsible_user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), required=False, allow_null=True)
    vendor_detail = serializers.SerializerMethodField()
    package_number = serializers.CharField(source="purchase_package.package_number", read_only=True, default=None)
    requisition_number = serializers.CharField(source="requisition.mr_number", read_only=True, default=None)
    responsible_user_detail = serializers.SerializerMethodField()
    delivery_delay_days = serializers.SerializerMethodField()
    milestone_summary = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseOrder
        fields = ["id", "po_number", "title", "vendor", "vendor_detail", "purchase_package", "package_number", "requisition", "requisition_number",
                  "issue_date", "delivery_date", "forecast_delivery_date", "actual_delivery_date", "status", "currency", "responsible_user",
                  "responsible_user_detail", "metadata", "delivery_delay_days", "milestone_summary", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_vendor_detail(self, o):
        return _c(o.vendor)

    def get_responsible_user_detail(self, o):
        return _u(o.responsible_user)

    def get_delivery_delay_days(self, o):
        if not o.delivery_date:
            return None
        ref = o.actual_delivery_date or o.forecast_delivery_date or max(timezone.localdate(), o.delivery_date)
        return (ref - o.delivery_date).days

    def get_milestone_summary(self, o):
        from .consumers import delayed_milestone_q
        ms = o.milestones.all()
        return {"total": ms.count(), "done": ms.filter(actual_date__isnull=False).count(), "delayed": ms.filter(delayed_milestone_q(timezone.localdate())).count()}


class PODetailSerializer(POSerializer):
    milestones = MilestoneSerializer(many=True, read_only=True)
    notes = NoteSerializer(many=True, read_only=True)

    class Meta(POSerializer.Meta):
        fields = POSerializer.Meta.fields + ["milestones", "notes"]


class VendorDocumentSerializer(Base):
    vendor = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all())
    purchase_order = serializers.PrimaryKeyRelatedField(queryset=PurchaseOrder.objects.all(), required=False, allow_null=True)
    purchase_package = serializers.PrimaryKeyRelatedField(queryset=PurchasePackage.objects.all(), required=False, allow_null=True)
    document_type = serializers.PrimaryKeyRelatedField(queryset=DocumentType.objects.all(), required=False, allow_null=True)
    discipline = serializers.PrimaryKeyRelatedField(queryset=Discipline.objects.all(), required=False, allow_null=True)
    responsible_user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), required=False, allow_null=True)
    vendor_detail = serializers.SerializerMethodField()
    po_number = serializers.CharField(source="purchase_order.po_number", read_only=True, default=None)
    package_number = serializers.CharField(source="purchase_package.package_number", read_only=True, default=None)
    document_type_code = serializers.CharField(source="document_type.code", read_only=True, default=None)
    discipline_code = serializers.CharField(source="discipline.code", read_only=True, default=None)
    document_detail = serializers.SerializerMethodField()
    responsible_user_detail = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField()

    class Meta:
        model = VendorDocument
        fields = ["id", "vendor", "vendor_detail", "purchase_order", "po_number", "purchase_package", "package_number", "document_type",
                  "document_type_code", "discipline", "discipline_code", "vendor_document_number", "document_title", "document", "document_detail",
                  "planned_submission_date", "actual_submission_date", "status", "review_result", "responsible_user", "responsible_user_detail",
                  "remarks", "is_overdue", "created_at", "updated_at"]
        read_only_fields = ["id", "document", "actual_submission_date", "review_result", "created_at", "updated_at"]

    def get_vendor_detail(self, o):
        return _c(o.vendor)

    def get_responsible_user_detail(self, o):
        return _u(o.responsible_user)

    def get_document_detail(self, o):
        d = o.document
        if d is None:
            return None
        r = d.current_revision
        return {"id": str(d.id), "document_number": d.document_number, "revision_code": r.revision_code if r else None,
                "status": d.current_status.code if d.current_status else None}

    def get_is_overdue(self, o):
        return bool(o.planned_submission_date and not o.actual_submission_date and o.status != "void" and o.planned_submission_date < timezone.localdate())


class ActionSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class LinkDocumentSerializer(serializers.Serializer):
    document = serializers.PrimaryKeyRelatedField(queryset=Document.objects.all())
