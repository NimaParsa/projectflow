from rest_framework import serializers

from apps.accounts.models import User
from apps.engineering.models import Attachment, Discipline, Document, ProjectPackage
from apps.organizations.models import Company
from apps.procurement.models import PurchasePackage
from apps.procurement.serializers import NullToBlank, _c, _u

from .models import TechnicalQuery, TQResponse


class TQSerializer(NullToBlank, serializers.ModelSerializer):
    tq_number = serializers.CharField(max_length=64, required=False, allow_blank=True)
    discipline = serializers.PrimaryKeyRelatedField(queryset=Discipline.objects.all(), required=False, allow_null=True)
    package = serializers.PrimaryKeyRelatedField(queryset=ProjectPackage.objects.all(), required=False, allow_null=True)
    purchase_package = serializers.PrimaryKeyRelatedField(queryset=PurchasePackage.objects.all(), required=False, allow_null=True)
    raised_by_company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all(), required=False, allow_null=True)
    assigned_to_company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all(), required=False, allow_null=True)
    assigned_to_user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), required=False, allow_null=True)
    related_documents = serializers.PrimaryKeyRelatedField(queryset=Document.objects.all(), many=True, required=False)
    discipline_code = serializers.CharField(source="discipline.code", read_only=True, default=None)
    package_code = serializers.CharField(source="package.code", read_only=True, default=None)
    purchase_package_number = serializers.CharField(source="purchase_package.package_number", read_only=True, default=None)
    raised_by_company_detail = serializers.SerializerMethodField()
    assigned_to_company_detail = serializers.SerializerMethodField()
    assigned_to_user_detail = serializers.SerializerMethodField()
    created_by_detail = serializers.SerializerMethodField()
    is_overdue = serializers.BooleanField(read_only=True)
    days_open = serializers.SerializerMethodField()

    class Meta:
        model = TechnicalQuery
        fields = ["id", "tq_number", "subject", "description", "proposed_solution", "discipline", "discipline_code", "package", "package_code",
                  "purchase_package", "purchase_package_number", "raised_by_company", "raised_by_company_detail", "assigned_to_company",
                  "assigned_to_company_detail", "assigned_to_user", "assigned_to_user_detail", "priority", "status", "cost_impact",
                  "schedule_impact", "raised_date", "submitted_at", "response_due_date", "answered_date", "closed_date", "review_result",
                  "related_documents", "is_overdue", "days_open", "created_by_detail", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "submitted_at", "answered_date", "closed_date", "review_result", "created_at", "updated_at"]

    def get_raised_by_company_detail(self, o):
        return _c(o.raised_by_company)

    def get_assigned_to_company_detail(self, o):
        return _c(o.assigned_to_company)

    def get_assigned_to_user_detail(self, o):
        return _u(o.assigned_to_user)

    def get_created_by_detail(self, o):
        return _u(o.created_by)

    def get_days_open(self, o):
        from django.utils import timezone
        if o.submitted_at is None:
            return None
        end = o.answered_date or o.closed_date or timezone.localdate()
        return (end - o.submitted_at.date()).days


class ResponseSerializer(serializers.ModelSerializer):
    responded_by_detail = serializers.SerializerMethodField()
    responded_by_company_detail = serializers.SerializerMethodField()

    class Meta:
        model = TQResponse
        fields = ["id", "response_number", "kind", "response_text", "responded_by_detail", "responded_by_company_detail", "response_date", "is_official"]

    def get_responded_by_detail(self, o):
        return _u(o.responded_by)

    def get_responded_by_company_detail(self, o):
        return _c(o.responded_by_company)


class TQDetailSerializer(TQSerializer):
    responses = ResponseSerializer(many=True, read_only=True)
    related_documents_detail = serializers.SerializerMethodField()
    attachments = serializers.SerializerMethodField()
    workflow = serializers.SerializerMethodField()

    class Meta(TQSerializer.Meta):
        fields = TQSerializer.Meta.fields + ["responses", "related_documents_detail", "attachments", "workflow"]

    def get_related_documents_detail(self, o):
        out = []
        for d in o.related_documents.filter(deleted_at__isnull=True).select_related("current_revision", "current_status"):
            out.append({"id": str(d.id), "document_number": d.document_number, "title": d.title,
                        "revision_code": d.current_revision.revision_code if d.current_revision else None,
                        "status": d.current_status.code if d.current_status else None})
        return out

    def get_attachments(self, o):
        return [{"id": str(a.id), "original_filename": a.original_filename, "file_size": a.file_size, "mime_type": a.mime_type,
                 "uploaded_by": _u(a.uploaded_by), "uploaded_at": a.uploaded_at, "description": a.description}
                for a in Attachment.objects.filter(entity_type="technical_query", entity_id=o.id).select_related("uploaded_by")]

    def get_workflow(self, o):
        from apps.workflow.models import WorkflowInstance
        i = WorkflowInstance.objects.filter(entity_type="technical_query", entity_id=o.id).order_by("-started_at").first()
        return {"id": str(i.id), "status": i.status, "current_state": i.current_state, "outcome": i.outcome} if i else None


class ActionSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")
    text = serializers.CharField(required=False, allow_blank=True, default="")
    assigned_to_company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all(), required=False, allow_null=True)
    assigned_to_user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), required=False, allow_null=True)
    response_due_date = serializers.DateField(required=False, allow_null=True)


class SettingsSerializer(serializers.Serializer):
    response_days = serializers.DictField(child=serializers.IntegerField(min_value=0, max_value=365), required=False)
