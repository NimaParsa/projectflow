from rest_framework import serializers

from apps.engineering.models import Discipline, DocumentRevision, DocumentType, ProjectPackage
from apps.engineering.serializers import CODE_RE
from apps.organizations.models import Company
from apps.accounts.models import User

from .models import BrandingAsset, DistributionRule, Transmittal, TransmittalCopy, TransmittalItem, TransmittalPurpose


def _company(c):
    return None if c is None else {"id": str(c.id), "company_code": c.company_code, "name": c.name}


def _user(u):
    return None if u is None else {"id": str(u.id), "username": u.username, "name": u.get_full_name() or u.username}


class PurposeSerializer(serializers.ModelSerializer):
    class Meta:
        model = TransmittalPurpose
        fields = ["id", "code", "name", "issue_description", "is_active", "sort_order"]
        read_only_fields = ["id"]
        extra_kwargs = {"code": {"validators": []}}

    def validate_code(self, value):
        value = value.strip()
        if not CODE_RE.match(value):
            raise serializers.ValidationError("Use letters, digits, dot, dash or underscore (max 32).")
        return value


class TransmittalListSerializer(serializers.ModelSerializer):
    sender_company = serializers.SerializerMethodField()
    recipient_company = serializers.SerializerMethodField()
    sender_user = serializers.SerializerMethodField()
    recipient_user = serializers.SerializerMethodField()
    received_by = serializers.SerializerMethodField()
    purpose = serializers.SerializerMethodField()
    discipline = serializers.SerializerMethodField()
    item_count = serializers.IntegerField(read_only=True, default=0)
    display_number = serializers.SerializerMethodField()

    class Meta:
        model = Transmittal
        fields = ["id", "transmittal_number", "display_number", "transmittal_type", "status", "sender_company", "recipient_company", "sender_user",
                  "recipient_user", "attention", "discipline", "purpose", "subject", "message", "issue_date", "response_due_date", "revision_code",
                  "revision_issue", "sent_at", "received_at", "received_by", "receipt_note", "closed_at", "cancelled_at", "cancel_reason",
                  "item_count", "created_at", "updated_at"]

    def get_sender_company(self, o): return _company(o.sender_company)
    def get_recipient_company(self, o): return _company(o.recipient_company)
    def get_sender_user(self, o): return _user(o.sender_user)
    def get_recipient_user(self, o): return _user(o.recipient_user)
    def get_received_by(self, o): return _user(o.received_by)
    def get_purpose(self, o): return {"id": str(o.purpose.id), "code": o.purpose.code, "name": o.purpose.name}
    def get_discipline(self, o): return None if o.discipline is None else {"id": str(o.discipline.id), "code": o.discipline.code, "name": o.discipline.name}
    def get_display_number(self, o): return str(o)


class ItemSerializer(serializers.ModelSerializer):
    document = serializers.SerializerMethodField()
    revision = serializers.SerializerMethodField()

    class Meta:
        model = TransmittalItem
        fields = ["id", "sequence", "document", "revision", "item_note", "response_due_date", "response_code", "response_note", "responded_at", "snapshot"]

    def get_document(self, o):
        d = o.document_revision.document
        return {"id": str(d.id), "document_number": d.document_number, "title": d.title,
                "discipline": d.discipline.code if d.discipline else None, "document_type": d.document_type.code if d.document_type else None}

    def get_revision(self, o):
        r = o.document_revision
        return {"id": str(r.id), "revision_code": r.revision_code, "status": r.issue_status.code if r.issue_status else None,
                "submitted_at": r.submitted_at, "closed_at": r.closed_at}


class CopySerializer(serializers.ModelSerializer):
    company = serializers.SerializerMethodField()
    user = serializers.SerializerMethodField()

    class Meta:
        model = TransmittalCopy
        fields = ["id", "company", "user", "method"]

    def get_company(self, o): return _company(o.company)
    def get_user(self, o): return _user(o.user)


class TransmittalDetailSerializer(TransmittalListSerializer):
    items = serializers.SerializerMethodField()
    copies = serializers.SerializerMethodField()
    comment_sheets = serializers.SerializerMethodField()

    class Meta(TransmittalListSerializer.Meta):
        fields = TransmittalListSerializer.Meta.fields + ["items", "copies", "comment_sheets"]

    def get_items(self, o):
        qs = o.items.select_related("document_revision__document__discipline", "document_revision__document__document_type", "document_revision__issue_status")
        return ItemSerializer(qs, many=True).data

    def get_copies(self, o):
        return CopySerializer(o.copies.select_related("company", "user"), many=True).data

    def get_comment_sheets(self, o):
        return [{"id": str(s.id), "sheet_number": s.sheet_number, "status": s.status}
                for s in o.comment_sheets.select_related("document_revision__document", "reviewer_company")]


class TransmittalWriteSerializer(serializers.Serializer):
    transmittal_type = serializers.ChoiceField(choices=["outgoing", "incoming", "internal"], required=False)
    transmittal_number = serializers.CharField(max_length=128, required=False, allow_blank=True)
    sender_company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all())
    recipient_company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all())
    sender_user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), required=False, allow_null=True)
    recipient_user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), required=False, allow_null=True)
    attention = serializers.CharField(max_length=255, required=False, allow_blank=True)
    discipline = serializers.PrimaryKeyRelatedField(queryset=Discipline.objects.all(), required=False, allow_null=True)
    purpose = serializers.PrimaryKeyRelatedField(queryset=TransmittalPurpose.objects.all())
    subject = serializers.CharField(max_length=500)
    message = serializers.CharField(required=False, allow_blank=True)
    issue_date = serializers.DateField(required=False, allow_null=True)
    response_due_date = serializers.DateField(required=False, allow_null=True)
    revision_code = serializers.CharField(max_length=16, required=False)
    revision_issue = serializers.CharField(max_length=128, required=False)


class ItemInSerializer(serializers.Serializer):
    document_revision = serializers.PrimaryKeyRelatedField(queryset=DocumentRevision.objects.select_related("document"))
    item_note = serializers.CharField(required=False, allow_blank=True, default="")
    response_due_date = serializers.DateField(required=False, allow_null=True)


class ItemsInSerializer(serializers.Serializer):
    items = ItemInSerializer(many=True, allow_empty=False)


class ItemUpdateSerializer(serializers.Serializer):
    item_note = serializers.CharField(required=False, allow_blank=True)
    response_due_date = serializers.DateField(required=False, allow_null=True)


class ItemResponseSerializer(serializers.Serializer):
    response_code = serializers.CharField(max_length=64, allow_blank=True)
    response_note = serializers.CharField(required=False, allow_blank=True, default="")


class CopyInSerializer(serializers.Serializer):
    company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all())
    user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), required=False, allow_null=True)
    method = serializers.ChoiceField(choices=["official", "copy", "information"], required=False, default="copy")


class CopiesInSerializer(serializers.Serializer):
    copies = CopyInSerializer(many=True)


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")
    note = serializers.CharField(required=False, allow_blank=True, default="")


class SuggestSerializer(serializers.Serializer):
    revisions = serializers.ListField(child=serializers.UUIDField(), allow_empty=False, max_length=1000)
    exclude_companies = serializers.ListField(child=serializers.UUIDField(), required=False, default=list)


class DistributionRuleSerializer(serializers.ModelSerializer):
    company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all())
    user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), required=False, allow_null=True)
    discipline = serializers.PrimaryKeyRelatedField(queryset=Discipline.objects.all(), required=False, allow_null=True)
    document_type = serializers.PrimaryKeyRelatedField(queryset=DocumentType.objects.all(), required=False, allow_null=True)
    package = serializers.PrimaryKeyRelatedField(queryset=ProjectPackage.objects.all(), required=False, allow_null=True)
    company_detail = serializers.SerializerMethodField()
    user_detail = serializers.SerializerMethodField()

    class Meta:
        model = DistributionRule
        fields = ["id", "company", "company_detail", "user", "user_detail", "discipline", "document_type", "package", "distribution_method",
                  "priority", "is_active", "note"]
        read_only_fields = ["id"]

    def get_company_detail(self, o): return _company(o.company)
    def get_user_detail(self, o): return _user(o.user)


class BrandingSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()

    class Meta:
        model = BrandingAsset
        fields = ["id", "kind", "user", "original_filename", "mime_type", "uploaded_at"]

    def get_user(self, o): return _user(o.user)
