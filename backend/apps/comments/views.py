from django.db.models import Count, Q
from rest_framework import status as http, viewsets
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from apps.audit import service as audit
from apps.engineering.selectors import revisions_for
from apps.engineering.views import ActionPermissionMixin
from apps.projects import policy
from apps.transmittals.exchange import xlsx_response
from apps.transmittals.selectors import transmittals_for

from . import services
from .models import OUTSTANDING
from .selectors import comments_for, sheets_for
from .serializers import (CarrySerializer, CommentSerializer, CommentWriteSerializer, EventSerializer, SheetCreateSerializer, SheetDetailSerializer,
                          SheetSerializer, SheetUpdateSerializer, TextSerializer)

EXPORT_HEADERS = ["sheet", "document", "revision", "reviewer", "no", "type", "priority", "discipline", "page", "drawing_ref", "comment",
                  "response", "status", "responded_by", "responded_at", "resolved_at", "carried_from"]


def _export_rows(comments):
    dt = lambda v: v.strftime("%Y-%m-%d %H:%M") if v else ""  # noqa: E731
    for c in comments:
        rev = c.sheet.document_revision
        yield [c.sheet.sheet_number, rev.document.document_number, rev.revision_code, c.sheet.reviewer_company.company_code, c.comment_number,
               c.comment_type, c.priority, c.discipline.code if c.discipline else "", c.page_number, c.drawing_reference, c.comment_text,
               c.response_text, c.resolution_status, (c.responded_by.get_full_name() or c.responded_by.username) if c.responded_by else "",
               dt(c.responded_at), dt(c.resolved_at),
               f"{c.carried_from.sheet.sheet_number} #{c.carried_from.comment_number}" if c.carried_from_id else ""]


class _Restricted:
    def _reviewer_check(self, company_id):
        """Members of restricted companies (vendors...) can only write comments in the name of their own company."""
        visible = policy.visible_company_ids(self.request.user, self.get_project().id)
        if visible is not None and company_id not in visible:
            raise PermissionDenied()


class CommentSheetViewSet(_Restricted, ActionPermissionMixin, viewsets.GenericViewSet):
    serializer_class = SheetSerializer
    action_permissions = {"create": "comment.create", "partial_update": "comment.create", "add_comment": "comment.create",
                          "close": "comment.resolve", "reopen": "comment.resolve", "carry_forward": "comment.create", "export": "report.export"}
    filterset_fields = {"status": ["exact"], "reviewer_company": ["exact"], "transmittal": ["exact"], "document_revision": ["exact"],
                        "document_revision__document": ["exact"]}
    ordering = ["-created_at"]

    def get_queryset(self):
        return sheets_for(self.request.user, self.get_project()).annotate(
            n_total=Count("comments", distinct=True), n_outstanding=Count("comments", filter=Q(comments__resolution_status__in=OUTSTANDING), distinct=True))

    def _detail(self, sheet, code=http.HTTP_200_OK):
        return Response(SheetDetailSerializer(self.get_queryset().get(pk=sheet.pk)).data, status=code)

    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(SheetSerializer(page, many=True).data)

    def retrieve(self, request, *args, **kwargs):
        return Response(SheetDetailSerializer(self.get_object()).data)

    def create(self, request, *args, **kwargs):
        project = self.get_project()
        ser = SheetCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        if not revisions_for(request.user, project).filter(pk=d["document_revision"].pk).exists():
            raise NotFound()
        if d.get("transmittal") is not None and not transmittals_for(request.user, project).filter(pk=d["transmittal"].pk).exists():
            raise NotFound()
        self._reviewer_check(d["reviewer_company"].id)
        sheet = services.create_sheet(actor=request.user, project=project, revision=d["document_revision"], reviewer_company=d["reviewer_company"],
                                      transmittal=d.get("transmittal"), due_date=d.get("due_date"), remarks=d["remarks"], request=request)
        return self._detail(sheet, http.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        sheet = self.get_object()
        self._reviewer_check(sheet.reviewer_company_id)
        ser = SheetUpdateSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        return self._detail(services.update_sheet(actor=request.user, sheet=sheet, data=ser.validated_data, request=request))

    def add_comment(self, request, *args, **kwargs):
        sheet = self.get_object()
        self._reviewer_check(sheet.reviewer_company_id)
        ser = CommentWriteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        c = services.add_comment(actor=request.user, sheet=sheet, data=ser.validated_data, request=request)
        return Response(CommentSerializer(comments_for(request.user, self.get_project()).get(pk=c.pk)).data, status=http.HTTP_201_CREATED)

    def close(self, request, *args, **kwargs):
        sheet = self.get_object()
        self._reviewer_check(sheet.reviewer_company_id)
        return self._detail(services.close_sheet(actor=request.user, sheet=sheet, request=request))

    def reopen(self, request, *args, **kwargs):
        sheet = self.get_object()
        self._reviewer_check(sheet.reviewer_company_id)
        ser = TextSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        return self._detail(services.reopen_sheet(actor=request.user, sheet=sheet, reason=ser.validated_data["text"], request=request))

    def carry_forward(self, request, *args, **kwargs):
        sheet = self.get_object()
        ser = CarrySerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        target = ser.validated_data["target_revision"]
        if not revisions_for(request.user, self.get_project()).filter(pk=target.pk).exists():
            raise NotFound()
        new = services.carry_forward(actor=request.user, sheet=sheet, target_revision=target, request=request)
        return self._detail(new, http.HTTP_201_CREATED)

    def export(self, request, *args, **kwargs):
        sheet = self.get_object()
        audit.record(action="comment_sheet.exported", entity_type="comment_sheet", entity_id=sheet.id, actor=request.user, project=sheet.project, request=request)
        rows = _export_rows(comments_for(request.user, self.get_project()).filter(sheet=sheet).order_by("comment_number"))
        return xlsx_response("Comments", EXPORT_HEADERS, rows, sheet.sheet_number.replace("/", "-"))


class CommentViewSet(_Restricted, ActionPermissionMixin, viewsets.GenericViewSet):
    """Project-wide comment register (outstanding comments) and per-comment actions."""
    serializer_class = CommentSerializer
    action_permissions = {"partial_update": "comment.create", "respond": "comment.reply", "resolve": "comment.resolve", "reject": "comment.resolve",
                          "close": "comment.resolve", "reopen": "comment.resolve", "export": "report.export"}
    filterset_fields = {"resolution_status": ["exact", "in"], "priority": ["exact"], "comment_type": ["exact"], "discipline": ["exact"],
                        "sheet__reviewer_company": ["exact"], "sheet__document_revision__document": ["exact"], "sheet": ["exact"]}
    ordering = ["sheet__document_revision__document__document_number", "sheet__review_round", "comment_number"]
    ordering_fields = ["created_at", "priority", "resolution_status", "comment_number"]

    def get_queryset(self):
        qs = comments_for(self.request.user, self.get_project())
        if self.request.query_params.get("outstanding") in ("1", "true"):
            qs = qs.filter(resolution_status__in=OUTSTANDING, carried_to__isnull=True)
        q = (self.request.query_params.get("search") or "").strip()
        if q:
            qs = qs.filter(Q(comment_text__icontains=q) | Q(sheet__document_revision__document__document_number__icontains=q))
        return qs

    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(CommentSerializer(page, many=True).data)

    def retrieve(self, request, *args, **kwargs):
        return Response(CommentSerializer(self.get_object()).data)

    def partial_update(self, request, *args, **kwargs):
        c = self.get_object()
        self._reviewer_check(c.sheet.reviewer_company_id)
        ser = CommentWriteSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        services.edit_comment(actor=request.user, comment=c, data=ser.validated_data, request=request)
        return Response(CommentSerializer(self.get_queryset().get(pk=c.pk)).data)

    def _transition(self, request, action):
        c = self.get_object()
        if action != "respond":
            self._reviewer_check(c.sheet.reviewer_company_id)  # the reviewer decides on resolution, the originator responds
        ser = TextSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        services.transition(actor=request.user, comment=c, action=action, text=ser.validated_data["text"], request=request)
        return Response(CommentSerializer(self.get_queryset().get(pk=c.pk)).data)

    def respond(self, request, *args, **kwargs): return self._transition(request, "respond")
    def resolve(self, request, *args, **kwargs): return self._transition(request, "resolve")
    def reject(self, request, *args, **kwargs): return self._transition(request, "reject")
    def close(self, request, *args, **kwargs): return self._transition(request, "close")
    def reopen(self, request, *args, **kwargs): return self._transition(request, "reopen")

    def history(self, request, *args, **kwargs):
        return Response(EventSerializer(self.get_object().events.select_related("actor"), many=True).data)

    def export(self, request, *args, **kwargs):
        project = self.get_project()
        qs = self.filter_queryset(self.get_queryset())
        audit.record(action="comment.exported", entity_type="project", entity_id=project.id, actor=request.user, project=project, request=request,
                     metadata={"rows": qs.count()})
        return xlsx_response("Comments", EXPORT_HEADERS, _export_rows(qs.iterator(chunk_size=2000)), f"Comments-{project.project_code}")
