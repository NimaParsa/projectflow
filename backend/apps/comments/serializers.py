from django.db.models import Count, Q
from rest_framework import serializers

from apps.engineering.models import Discipline, DocumentRevision
from apps.organizations.models import Company
from apps.transmittals.models import Transmittal

from .models import OUTSTANDING, Comment, CommentEvent, CommentSheet


def _user(u):
    return None if u is None else {"id": str(u.id), "username": u.username, "name": u.get_full_name() or u.username}


class CommentSerializer(serializers.ModelSerializer):
    responded_by = serializers.SerializerMethodField()
    resolved_by = serializers.SerializerMethodField()
    created_by = serializers.SerializerMethodField()
    discipline_code = serializers.SerializerMethodField()
    carried_from_label = serializers.SerializerMethodField()
    sheet_number = serializers.SerializerMethodField()
    document = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = ["id", "sheet", "sheet_number", "document", "comment_number", "comment_text", "comment_type", "discipline", "discipline_code",
                  "page_number", "drawing_reference", "priority", "response_text", "responded_by", "responded_at", "resolution_status",
                  "resolved_by", "resolved_at", "carried_from", "carried_from_label", "created_by", "created_at", "updated_at"]

    def get_responded_by(self, o): return _user(o.responded_by)
    def get_resolved_by(self, o): return _user(o.resolved_by)
    def get_created_by(self, o): return _user(o.created_by)
    def get_discipline_code(self, o): return o.discipline.code if o.discipline else None
    def get_sheet_number(self, o): return o.sheet.sheet_number

    def get_carried_from_label(self, o):
        return f"{o.carried_from.sheet.sheet_number} #{o.carried_from.comment_number}" if o.carried_from_id else None

    def get_document(self, o):
        rev = o.sheet.document_revision
        return {"id": str(rev.document_id), "document_number": rev.document.document_number, "revision_id": str(rev.id), "revision_code": rev.revision_code}


class CommentWriteSerializer(serializers.Serializer):
    comment_text = serializers.CharField()
    comment_type = serializers.ChoiceField(choices=["technical", "general", "editorial", "safety", "design", "other"], required=False)
    discipline = serializers.PrimaryKeyRelatedField(queryset=Discipline.objects.all(), required=False, allow_null=True)
    page_number = serializers.CharField(max_length=32, required=False, allow_blank=True)
    drawing_reference = serializers.CharField(max_length=128, required=False, allow_blank=True)
    priority = serializers.ChoiceField(choices=["low", "medium", "high", "critical"], required=False)


class TextSerializer(serializers.Serializer):
    text = serializers.CharField(required=False, allow_blank=True, default="")


class EventSerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()

    class Meta:
        model = CommentEvent
        fields = ["id", "action", "old_status", "new_status", "text", "actor", "at"]

    def get_actor(self, o): return _user(o.actor)


class SheetSerializer(serializers.ModelSerializer):
    sheet_number = serializers.CharField(read_only=True)
    document = serializers.SerializerMethodField()
    reviewer_company = serializers.SerializerMethodField()
    transmittal = serializers.SerializerMethodField()
    created_by = serializers.SerializerMethodField()
    counts = serializers.SerializerMethodField()

    class Meta:
        model = CommentSheet
        fields = ["id", "sheet_number", "document", "reviewer_company", "transmittal", "review_round", "status", "received_at", "due_date",
                  "closed_at", "remarks", "created_by", "created_at", "counts"]

    def get_document(self, o):
        rev = o.document_revision
        return {"id": str(rev.document_id), "document_number": rev.document.document_number, "title": rev.document.title,
                "revision_id": str(rev.id), "revision_code": rev.revision_code}

    def get_reviewer_company(self, o):
        c = o.reviewer_company
        return {"id": str(c.id), "company_code": c.company_code, "name": c.name}

    def get_transmittal(self, o):
        return None if o.transmittal is None else {"id": str(o.transmittal.id), "number": str(o.transmittal)}

    def get_created_by(self, o): return _user(o.created_by)

    def get_counts(self, o):
        if hasattr(o, "n_total"):
            return {"total": o.n_total, "outstanding": o.n_outstanding}
        agg = o.comments.aggregate(total=Count("id"), outstanding=Count("id", filter=Q(resolution_status__in=OUTSTANDING)))
        return {"total": agg["total"], "outstanding": agg["outstanding"]}


class SheetDetailSerializer(SheetSerializer):
    comments = serializers.SerializerMethodField()

    class Meta(SheetSerializer.Meta):
        fields = SheetSerializer.Meta.fields + ["comments"]

    def get_comments(self, o):
        qs = o.comments.select_related("discipline", "responded_by", "resolved_by", "created_by", "carried_from__sheet__document_revision__document",
                                       "carried_from__sheet__reviewer_company", "sheet__document_revision__document", "sheet__reviewer_company")
        return CommentSerializer(qs, many=True).data


class SheetCreateSerializer(serializers.Serializer):
    document_revision = serializers.PrimaryKeyRelatedField(queryset=DocumentRevision.objects.select_related("document"))
    reviewer_company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all())
    transmittal = serializers.PrimaryKeyRelatedField(queryset=Transmittal.objects.all(), required=False, allow_null=True)
    due_date = serializers.DateField(required=False, allow_null=True)
    remarks = serializers.CharField(required=False, allow_blank=True, default="")


class SheetUpdateSerializer(serializers.Serializer):
    due_date = serializers.DateField(required=False, allow_null=True)
    remarks = serializers.CharField(required=False, allow_blank=True)


class CarrySerializer(serializers.Serializer):
    target_revision = serializers.PrimaryKeyRelatedField(queryset=DocumentRevision.objects.all())
