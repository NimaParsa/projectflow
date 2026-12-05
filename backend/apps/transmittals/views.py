from django.db.models import Q
from django.http import HttpResponse
from rest_framework import status as http, viewsets
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.core.exceptions import DomainError
from apps.engineering import numbering
from apps.engineering import storage
from apps.engineering.selectors import revisions_for
from apps.engineering.views import SAFE, ActionPermissionMixin
from apps.projects import policy

from . import pdf, services
from .models import BrandingAsset, DistributionRule, TransmittalItem, TransmittalPurpose
from .selectors import transmittals_for
from .serializers import (BrandingSerializer, CopiesInSerializer, DistributionRuleSerializer, ItemResponseSerializer, ItemsInSerializer,
                          ItemUpdateSerializer, PurposeSerializer, ReasonSerializer, SuggestSerializer, TransmittalDetailSerializer,
                          TransmittalListSerializer, TransmittalWriteSerializer)
from .settings_store import get_settings


class TransmittalViewSet(ActionPermissionMixin, viewsets.GenericViewSet):
    serializer_class = TransmittalListSerializer
    default_permission = "document.view"
    action_permissions = {
        "create": "transmittal.create", "partial_update": "transmittal.create", "destroy": "transmittal.create",
        "add_items": "transmittal.create", "update_item": "transmittal.create", "remove_item": "transmittal.create", "set_copies": "transmittal.create",
        "ready": "transmittal.create", "to_draft": "transmittal.create", "send": "transmittal.send", "register": "transmittal.receive",
        "acknowledge": "transmittal.receive", "respond_item": "transmittal.receive", "close": "transmittal.close", "cancel": "transmittal.create",
        "export": "report.export",
    }
    ordering = ["-created_at"]
    ordering_fields = ["transmittal_number", "issue_date", "created_at", "status", "sent_at", "received_at"]
    filterset_fields = {"status": ["exact", "in"], "transmittal_type": ["exact"], "sender_company": ["exact"], "recipient_company": ["exact"],
                        "purpose": ["exact"], "discipline": ["exact"], "issue_date": ["gte", "lte"]}

    def get_queryset(self):
        qs = transmittals_for(self.request.user, self.get_project())
        q = (self.request.query_params.get("search") or "").strip()
        if q:
            qs = qs.filter(Q(transmittal_number__icontains=q) | Q(subject__icontains=q) | Q(items__document_revision__document__document_number__icontains=q)).distinct()
        doc = self.request.query_params.get("document")
        if doc:
            qs = qs.filter(items__document_revision__document_id=doc).distinct()
        return qs

    def _detail(self, t, code=http.HTTP_200_OK):
        return Response(TransmittalDetailSerializer(self.get_queryset().get(pk=t.pk)).data, status=code)

    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(TransmittalListSerializer(page, many=True).data)

    def retrieve(self, request, *args, **kwargs):
        return Response(TransmittalDetailSerializer(self.get_object()).data)

    def create(self, request, *args, **kwargs):
        ser = TransmittalWriteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        t = services.create_transmittal(actor=request.user, project=self.get_project(), data=ser.validated_data, request=request)
        return self._detail(t, http.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        t = self.get_object()
        ser = TransmittalWriteSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        return self._detail(services.update_transmittal(actor=request.user, transmittal=t, data=ser.validated_data, request=request))

    def destroy(self, request, *args, **kwargs):
        services.delete_draft(actor=request.user, transmittal=self.get_object(), request=request)
        return Response(status=http.HTTP_204_NO_CONTENT)

    # ---------------------------------------------------------------- items & copies
    def _item(self, t):
        item = TransmittalItem.objects.filter(transmittal=t, pk=self.kwargs["item_id"]).select_related("document_revision__document").first()
        if item is None:
            raise NotFound()
        return item

    def add_items(self, request, *args, **kwargs):
        t = self.get_object()
        ser = ItemsInSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        services.add_items(actor=request.user, transmittal=t, items=ser.validated_data["items"], request=request)
        return self._detail(t, http.HTTP_201_CREATED)

    def update_item(self, request, *args, **kwargs):
        t = self.get_object()
        ser = ItemUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        services.update_item(actor=request.user, item=self._item(t), data=ser.validated_data, request=request)
        return self._detail(t)

    def remove_item(self, request, *args, **kwargs):
        t = self.get_object()
        services.remove_item(actor=request.user, item=self._item(t), request=request)
        return self._detail(t)

    def respond_item(self, request, *args, **kwargs):
        t = self.get_object()
        ser = ItemResponseSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        visible = policy.visible_company_ids(request.user, t.project_id)
        if visible is not None and t.recipient_company_id not in visible:
            raise PermissionDenied()
        services.respond_item(actor=request.user, item=self._item(t), response_code=ser.validated_data["response_code"],
                              note=ser.validated_data["response_note"], request=request)
        return self._detail(t)

    def set_copies(self, request, *args, **kwargs):
        t = self.get_object()
        ser = CopiesInSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        services.set_copies(actor=request.user, transmittal=t, copies=ser.validated_data["copies"], request=request)
        return self._detail(t)

    # ---------------------------------------------------------------- lifecycle
    def _sender_side(self, t):
        visible = policy.visible_company_ids(self.request.user, t.project_id)
        if visible is not None and t.sender_company_id not in visible and t.recipient_company_id not in visible:
            raise PermissionDenied()

    def ready(self, request, *args, **kwargs):
        t = self.get_object()
        self._sender_side(t)
        return self._detail(services.mark_ready(actor=request.user, transmittal=t, request=request))

    def to_draft(self, request, *args, **kwargs):
        t = self.get_object()
        self._sender_side(t)
        return self._detail(services.back_to_draft(actor=request.user, transmittal=t, request=request))

    def send(self, request, *args, **kwargs):
        return self._detail(services.send(actor=request.user, transmittal=self.get_object(), request=request))

    def register(self, request, *args, **kwargs):
        t = self.get_object()
        self._sender_side(t)
        return self._detail(services.register_incoming(actor=request.user, transmittal=t, request=request))

    def acknowledge(self, request, *args, **kwargs):
        ser = ReasonSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        return self._detail(services.acknowledge(actor=request.user, transmittal=self.get_object(), note=ser.validated_data["note"], request=request))

    def close(self, request, *args, **kwargs):
        t = self.get_object()
        self._sender_side(t)
        return self._detail(services.close(actor=request.user, transmittal=t, request=request))

    def cancel(self, request, *args, **kwargs):
        t = self.get_object()
        self._sender_side(t)
        ser = ReasonSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        return self._detail(services.cancel(actor=request.user, transmittal=t, reason=ser.validated_data["reason"], request=request))

    def files(self, request, *args, **kwargs):
        """Attachments of the transmitted revisions, per item. Recipients may download them (see attachments_for include_transmitted)."""
        from apps.engineering.selectors import attachments_for
        from apps.engineering.serializers import AttachmentSerializer

        t = self.get_object()
        rev_ids = list(t.items.values_list("document_revision_id", flat=True))
        atts = attachments_for(request.user, t.project, include_transmitted=True).filter(document_revision_id__in=rev_ids).order_by("-is_primary", "original_filename")
        by_rev = {}
        for a in atts:
            by_rev.setdefault(a.document_revision_id, []).append(AttachmentSerializer(a).data)
        return Response([{"item": str(i.id), "attachments": by_rev.get(i.document_revision_id, [])} for i in t.items.all()])

    # ---------------------------------------------------------------- outputs
    def pdf(self, request, *args, **kwargs):
        t = self.get_object()
        snap = t.snapshot or services.build_snapshot(t)
        content = pdf.render_pdf(t, snap)
        audit.record(action="transmittal.pdf.generated", entity_type="transmittal", entity_id=t.id, actor=request.user, project=t.project,
                     request=request, metadata={"number": t.transmittal_number, "draft": t.snapshot is None})
        resp = HttpResponse(content, content_type="application/pdf")
        name = (t.transmittal_number or f"DRAFT-{str(t.id)[:8]}").replace("/", "-").replace('"', "")
        resp["Content-Disposition"] = f'attachment; filename="{name}.pdf"'
        resp["Cache-Control"] = "private, no-store"
        return resp

    def export(self, request, *args, **kwargs):
        from .exchange import export_register
        qs = self.filter_queryset(self.get_queryset())
        project = self.get_project()
        audit.record(action="transmittal.exported", entity_type="project", entity_id=project.id, actor=request.user, project=project,
                     request=request, metadata={"rows": qs.count()})
        return export_register(qs, f"Transmittals-{project.project_code}")


class NextNumberView(ActionPermissionMixin, APIView):
    """Preview of the next outgoing transmittal number (does not consume the counter)."""

    def get(self, request, project_id):
        project = self.get_project()
        self.require("transmittal.create")
        rule = numbering.active_rule(project, "transmittal")
        if rule is None:
            return Response({"number": None})
        from apps.organizations.models import Company
        company = Company.objects.filter(pk=request.query_params.get("sender_company")).first() if request.query_params.get("sender_company") else None
        values = numbering.token_values(project, None, None, None, company)
        return Response({"number": numbering.preview(project, rule, values), "pattern": rule.pattern})


class SuggestRecipientsView(ActionPermissionMixin, APIView):
    def post(self, request, project_id):
        project = self.get_project()
        self.require("document.view")
        ser = SuggestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        revs = list(revisions_for(request.user, project).filter(pk__in=ser.validated_data["revisions"]).select_related("document"))
        return Response(services.suggest_recipients(project, revs, set(ser.validated_data["exclude_companies"])))


class TransmittalSettingsView(ActionPermissionMixin, APIView):
    def check_permissions(self, request):
        APIView.check_permissions(self, request)
        self.require("project.view" if request.method in SAFE else "project.manage")

    def get(self, request, project_id):
        return Response(get_settings(self.get_project()))

    def patch(self, request, project_id):
        return Response(services.update_settings(actor=request.user, project=self.get_project(), patch=request.data, request=request))


class PurposeViewSet(ActionPermissionMixin, viewsets.GenericViewSet):
    serializer_class = PurposeSerializer
    pagination_class = None

    def check_permissions(self, request):
        viewsets.GenericViewSet.check_permissions(self, request)
        self.require("project.view" if request.method in SAFE else "project.manage")

    def get_queryset(self):
        return TransmittalPurpose.objects.filter(project=self.get_project())

    def list(self, request, *args, **kwargs):
        return Response(PurposeSerializer(self.get_queryset(), many=True).data)

    def create(self, request, *args, **kwargs):
        ser = PurposeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        obj = services.save_purpose(actor=request.user, project=self.get_project(), data=ser.validated_data, request=request)
        return Response(PurposeSerializer(obj).data, status=http.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        obj = self.get_object()
        ser = PurposeSerializer(obj, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        return Response(PurposeSerializer(services.save_purpose(actor=request.user, project=obj.project, data=ser.validated_data, purpose=obj,
                                                                request=request)).data)


class DistributionRuleViewSet(ActionPermissionMixin, viewsets.GenericViewSet):
    serializer_class = DistributionRuleSerializer
    pagination_class = None

    def check_permissions(self, request):
        viewsets.GenericViewSet.check_permissions(self, request)
        self.require("project.view" if request.method in SAFE else "project.manage")

    def get_queryset(self):
        return DistributionRule.objects.filter(project=self.get_project()).select_related("company", "user")

    def list(self, request, *args, **kwargs):
        return Response(DistributionRuleSerializer(self.get_queryset(), many=True).data)

    def create(self, request, *args, **kwargs):
        ser = DistributionRuleSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        obj = services.save_rule(actor=request.user, project=self.get_project(), data=ser.validated_data, request=request)
        return Response(DistributionRuleSerializer(obj).data, status=http.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        obj = self.get_object()
        ser = DistributionRuleSerializer(obj, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        return Response(DistributionRuleSerializer(services.save_rule(actor=request.user, project=obj.project, data=ser.validated_data, rule=obj,
                                                                       request=request)).data)

    def destroy(self, request, *args, **kwargs):
        services.delete_rule(actor=request.user, rule=self.get_object(), request=request)
        return Response(status=http.HTTP_204_NO_CONTENT)


class BrandingViewSet(ActionPermissionMixin, viewsets.GenericViewSet):
    """Project logos (project.manage) and each user's own signature (transmittal.send)."""
    serializer_class = BrandingSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    pagination_class = None

    def check_permissions(self, request):
        viewsets.GenericViewSet.check_permissions(self, request)
        self.require("project.view")

    def get_queryset(self):
        return BrandingAsset.objects.filter(project=self.get_project()).select_related("user")

    def _may_change(self, kind, owner):
        project = self.get_project()
        if kind == "signature":
            if owner != self.request.user or not policy.has_permission(self.request.user, project.id, "transmittal.send"):
                raise PermissionDenied()
        elif not policy.has_permission(self.request.user, project.id, "project.manage"):
            raise PermissionDenied()

    def list(self, request, *args, **kwargs):
        return Response(BrandingSerializer(self.get_queryset(), many=True).data)

    def create(self, request, *args, **kwargs):
        kind = request.data.get("kind")
        if kind not in ("logo_left", "logo_right", "signature"):
            raise DomainError("kind must be logo_left, logo_right or signature.", details={"kind": ["Invalid kind."]})
        upload = request.FILES.get("file")
        if upload is None:
            raise DomainError("No file uploaded.", details={"file": ["This field is required."]})
        owner = request.user if kind == "signature" else None
        self._may_change(kind, owner)
        asset = services.upload_branding(actor=request.user, project=self.get_project(), kind=kind, upload=upload, user=owner, request=request)
        return Response(BrandingSerializer(asset).data, status=http.HTTP_201_CREATED)

    def image(self, request, *args, **kwargs):
        asset = self.get_object()
        try:
            with storage.storage().open(asset.storage_key, "rb") as fh:
                data = fh.read()
        except FileNotFoundError:
            raise NotFound()
        resp = HttpResponse(data, content_type=asset.mime_type)
        resp["Cache-Control"] = "private, no-store"
        resp["X-Content-Type-Options"] = "nosniff"
        return resp

    def destroy(self, request, *args, **kwargs):
        asset = self.get_object()
        self._may_change(asset.kind, asset.user)
        services.delete_branding(actor=request.user, asset=asset, request=request)
        return Response(status=http.HTTP_204_NO_CONTENT)
