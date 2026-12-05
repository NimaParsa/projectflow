import re

from django.utils import timezone
from rest_framework import serializers

from apps.organizations.models import Company

from .models import (Attachment, Discipline, Document, DocumentRevision, DocumentStatus, DocumentStatusHistory, DocumentType,
                     ImportJob, NumberingRule, ProjectPackage)

CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,31}$")


def brief(obj, *fields):
    return None if obj is None else {"id": str(obj.id), **{f: getattr(obj, f) for f in fields}}


class _CodeMixin:
    def validate_code(self, value):
        value = value.strip()
        if not CODE_RE.match(value):
            raise serializers.ValidationError("Use letters, digits, dot, dash or underscore (max 32).")
        return value


class DisciplineSerializer(_CodeMixin, serializers.ModelSerializer):
    class Meta:
        model = Discipline
        fields = ["id", "code", "name", "is_active", "sort_order"]
        read_only_fields = ["id"]
        extra_kwargs = {"code": {"validators": []}}


class PackageSerializer(_CodeMixin, serializers.ModelSerializer):
    class Meta:
        model = ProjectPackage
        fields = ["id", "code", "name", "description", "is_active"]
        read_only_fields = ["id"]
        extra_kwargs = {"code": {"validators": []}}


class DocumentTypeSerializer(_CodeMixin, serializers.ModelSerializer):
    discipline = serializers.PrimaryKeyRelatedField(queryset=Discipline.objects.all(), allow_null=True, required=False)

    class Meta:
        model = DocumentType
        fields = ["id", "code", "name", "discipline", "default_weight", "planned_duration_days", "required_metadata",
                  "allowed_file_types", "is_active"]
        read_only_fields = ["id"]
        extra_kwargs = {"code": {"validators": []}}

    def validate_required_metadata(self, v):
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise serializers.ValidationError("Must be a list of metadata keys.")
        return v

    def validate_allowed_file_types(self, v):
        if not isinstance(v, list) or not all(isinstance(x, str) and x.isalnum() for x in v):
            raise serializers.ValidationError("Must be a list of extensions without dots.")
        return [x.lower() for x in v]


class StatusSerializer(_CodeMixin, serializers.ModelSerializer):
    allowed_next = serializers.PrimaryKeyRelatedField(queryset=DocumentStatus.objects.all(), many=True, required=False)

    class Meta:
        model = DocumentStatus
        fields = ["id", "code", "name", "description", "color", "category", "is_terminal", "is_active", "progress_contribution",
                  "requires_workflow", "sort_order", "allowed_next"]
        read_only_fields = ["id"]
        extra_kwargs = {"code": {"validators": []}}

    def validate_color(self, v):
        if not re.match(r"^#[0-9A-Fa-f]{6}$", v):
            raise serializers.ValidationError("Use a #RRGGBB color.")
        return v


class NumberingRuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = NumberingRule
        fields = ["id", "entity_type", "pattern", "sequence_scope", "sequence_padding", "reset_rule", "is_active"]
        read_only_fields = ["id"]

    def validate_entity_type(self, v):
        if v not in ("document", "transmittal"):
            raise serializers.ValidationError("Must be 'document' or 'transmittal'.")
        if self.instance is not None and v != self.instance.entity_type:
            raise serializers.ValidationError("The entity type of a rule cannot be changed.")
        return v


class DocumentSerializer(serializers.ModelSerializer):
    discipline = serializers.SerializerMethodField()
    document_type = serializers.SerializerMethodField()
    package = serializers.SerializerMethodField()
    originator_company = serializers.SerializerMethodField()
    responsible_company = serializers.SerializerMethodField()
    current_revision = serializers.SerializerMethodField()
    current_status = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField()
    is_incomplete = serializers.SerializerMethodField()

    class Meta:
        model = Document
        fields = ["id", "document_number", "title", "package", "discipline", "document_type", "originator_company", "responsible_company",
                  "planned_date", "forecast_date", "actual_date", "document_priority", "document_weight", "current_revision",
                  "current_status", "lifecycle_status", "is_overdue", "is_incomplete", "metadata", "created_at", "updated_at"]

    def get_discipline(self, o): return brief(o.discipline, "code", "name")
    def get_document_type(self, o): return brief(o.document_type, "code", "name")
    def get_package(self, o): return brief(o.package, "code", "name")
    def get_originator_company(self, o): return brief(o.originator_company, "company_code", "name")
    def get_responsible_company(self, o): return brief(o.responsible_company, "company_code", "name")

    def get_current_revision(self, o):
        r = o.current_revision
        return None if r is None else {"id": str(r.id), "revision_code": r.revision_code, "revision_sequence": r.revision_sequence,
                                       "submitted_at": r.submitted_at, "closed_at": r.closed_at}

    def get_current_status(self, o):
        s = o.current_status
        return None if s is None else {"id": str(s.id), "code": s.code, "name": s.name, "color": s.color, "category": s.category,
                                       "progress_contribution": f"{s.progress_contribution:.2f}", "is_terminal": s.is_terminal}

    def get_is_incomplete(self, o):
        return None in (o.discipline_id, o.document_type_id, o.originator_company_id, o.responsible_company_id)

    def get_is_overdue(self, o):
        due = o.forecast_date or o.planned_date
        return bool(due and o.actual_date is None and o.lifecycle_status == "active" and due < timezone.localdate()
                    and not (o.current_status and o.current_status.is_terminal))


class DocumentWriteSerializer(serializers.Serializer):
    document_number = serializers.CharField(max_length=128, required=False, allow_blank=True)
    title = serializers.CharField(max_length=500)
    package = serializers.PrimaryKeyRelatedField(queryset=ProjectPackage.objects.all(), allow_null=True, required=False)
    discipline = serializers.PrimaryKeyRelatedField(queryset=Discipline.objects.all())
    document_type = serializers.PrimaryKeyRelatedField(queryset=DocumentType.objects.all())
    originator_company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all())
    responsible_company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all())
    planned_date = serializers.DateField(allow_null=True, required=False)
    forecast_date = serializers.DateField(allow_null=True, required=False)
    actual_date = serializers.DateField(allow_null=True, required=False)
    document_priority = serializers.ChoiceField(choices=["low", "normal", "high", "critical"], required=False)
    document_weight = serializers.DecimalField(max_digits=10, decimal_places=4, min_value=0, required=False, allow_null=True)
    lifecycle_status = serializers.ChoiceField(choices=["active", "on_hold", "cancelled", "archived"], required=False)
    metadata = serializers.DictField(required=False)
    revision_code = serializers.CharField(max_length=16, required=False, allow_blank=True, write_only=True)


class RevisionSerializer(serializers.ModelSerializer):
    issue_status = serializers.SerializerMethodField()
    review_status = serializers.SerializerMethodField()
    created_by = serializers.CharField(source="created_by.username", read_only=True, default=None)
    is_closed = serializers.BooleanField(read_only=True)
    document_number = serializers.CharField(source="document.document_number", read_only=True)

    class Meta:
        model = DocumentRevision
        fields = ["id", "document", "document_number", "revision_code", "revision_sequence", "revision_type", "revision_date",
                  "issue_status", "review_status", "submitted_at", "closed_at", "is_closed", "description", "change_summary",
                  "created_by", "created_at"]

    def get_issue_status(self, o): return None if o.issue_status is None else {"id": str(o.issue_status_id), "code": o.issue_status.code, "name": o.issue_status.name, "color": o.issue_status.color}
    def get_review_status(self, o): return None if o.review_status is None else {"id": str(o.review_status_id), "code": o.review_status.code}


class RevisionWriteSerializer(serializers.Serializer):
    revision_code = serializers.CharField(max_length=16, required=False, allow_blank=True)
    revision_type = serializers.ChoiceField(choices=["preliminary", "internal", "official", "as_built"], required=False)
    revision_date = serializers.DateField(required=False, allow_null=True)
    description = serializers.CharField(required=False, allow_blank=True)
    change_summary = serializers.CharField(required=False, allow_blank=True)


class ChangeStatusSerializer(serializers.Serializer):
    status = serializers.PrimaryKeyRelatedField(queryset=DocumentStatus.objects.all())
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class AttachmentSerializer(serializers.ModelSerializer):
    uploaded_by = serializers.CharField(source="uploaded_by.username", read_only=True, default=None)

    class Meta:
        model = Attachment
        fields = ["id", "document_revision", "original_filename", "mime_type", "file_size", "checksum", "uploaded_by", "uploaded_at",
                  "description", "is_primary"]


class HistorySerializer(serializers.ModelSerializer):
    old_status = serializers.CharField(source="old_status.code", read_only=True, default=None)
    new_status = serializers.CharField(source="new_status.code", read_only=True)
    changed_by = serializers.CharField(source="changed_by.username", read_only=True, default=None)

    class Meta:
        model = DocumentStatusHistory
        fields = ["id", "old_status", "new_status", "changed_by", "changed_at", "reason"]


class ImportJobSerializer(serializers.ModelSerializer):
    created_by = serializers.CharField(source="created_by.username", read_only=True, default=None)

    class Meta:
        model = ImportJob
        fields = ["id", "entity", "original_filename", "status", "sheet", "mode", "mapping", "summary", "errors", "created_by", "created_at", "updated_at"]
