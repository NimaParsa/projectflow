from django.db.models import Count, Q
from django.http import FileResponse
from django.utils import timezone
from rest_framework import status as http, viewsets
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.core.exceptions import DomainError
from apps.engineering import storage
from apps.engineering.models import Attachment
from apps.projects.views import ProjectNestedMixin
from apps.transmittals.exchange import xlsx_response

from . import services, settings_store
from .models import OPEN_STATUSES
from .selectors import can_view_tqs, tqs_for
from .serializers import ActionSerializer, TQDetailSerializer, TQSerializer

D = lambda v: v.isoformat() if v else ""  # noqa: E731
ACTIONS = ("submit", "assign", "start_review", "respond", "request_clarification", "add_note", "close", "reopen", "cancel")
EXPORT_HEADERS = ["tq_number", "subject", "discipline", "package", "priority", "status", "raised_by", "assigned_to_company", "assigned_to_user",
                  "raised_date", "response_due_date", "answered_date", "closed_date", "overdue", "days_open", "cost_impact", "schedule_impact",
                  "related_documents", "official_answer"]


def export_rows(qs):
    today = timezone.localdate()
    for t in qs.prefetch_related("related_documents", "responses"):
        official = [r for r in t.responses.all() if r.is_official]
        days = ((t.answered_date or t.closed_date or today) - t.submitted_at.date()).days if t.submitted_at else ""
        yield [t.tq_number, t.subject, t.discipline.code if t.discipline else "", t.package.code if t.package else "", t.priority, t.status,
               t.raised_by_company.company_code, t.assigned_to_company.company_code if t.assigned_to_company else "",
               t.assigned_to_user.get_full_name() or t.assigned_to_user.username if t.assigned_to_user else "", D(t.raised_date),
               D(t.response_due_date), D(t.answered_date), D(t.closed_date), "yes" if t.is_overdue else "", days,
               "yes" if t.cost_impact else "", "yes" if t.schedule_impact else "",
               ", ".join(d.document_number for d in t.related_documents.all()), official[-1].response_text[:2000] if official else ""]


class TQViewSet(ProjectNestedMixin, viewsets.GenericViewSet):
    serializer_class = TQSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    filterset_fields = ["status", "priority", "discipline", "package", "raised_by_company", "assigned_to_company", "assigned_to_user"]
    ordering = ["-created_at"]

    def check_permissions(self, request):
        super().check_permissions(request)
        project = self.get_project()
        if self.action == "create" or self.action == "partial_update":
            self.require("tq.create")
        elif self.action == "export":
            self.require("report.export")
        if not can_view_tqs(request.user, project):
            raise PermissionDenied()

    def get_queryset(self):
        qs = tqs_for(self.request.user, self.get_project())
        p = self.request.query_params
        if p.get("overdue") in ("1", "true"):
            qs = qs.filter(services.overdue_q(timezone.localdate()))
        if p.get("open") in ("1", "true"):
            qs = qs.filter(status__in=list(OPEN_STATUSES))
        if p.get("document"):
            qs = qs.filter(related_documents__id=p["document"])
        q = (p.get("search") or "").strip()
        if q:
            qs = qs.filter(Q(tq_number__icontains=q) | Q(subject__icontains=q) | Q(description__icontains=q))
        return qs.distinct()

    def _detail(self, pk):
        return TQDetailSerializer(self.get_queryset().prefetch_related("responses__responded_by", "responses__responded_by_company").get(pk=pk)).data

    def list(self, request, *a, **kw):
        qs = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(TQSerializer(page, many=True).data)

    def retrieve(self, request, *a, **kw):
        return Response(self._detail(self.get_object().pk))

    def create(self, request, *a, **kw):
        ser = TQSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        docs = data.pop("related_documents", [])
        tq = services.create_tq(actor=request.user, project=self.get_project(), data=data, related_documents=docs, request=request)
        return Response(self._detail(tq.pk), status=http.HTTP_201_CREATED)

    def partial_update(self, request, *a, **kw):
        tq = self.get_object()
        ser = TQSerializer(tq, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        docs = data.pop("related_documents", None)
        services.update_tq(actor=request.user, tq=tq, data=data, related_documents=docs, request=request)
        return Response(self._detail(tq.pk))

    def action_(self, request, *a, **kw):
        name = kw["name"].replace("-", "_")
        if name not in ACTIONS:
            raise NotFound()
        ser = ActionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        tq = services.tq_action(actor=request.user, tq=self.get_object(), action=name, data=ser.validated_data, request=request)
        return Response(self._detail(tq.pk))

    def attachments(self, request, *a, **kw):
        tq = self.get_object()
        f = request.FILES.get("file")
        if f is None:
            raise DomainError("Upload a file.", details={"file": ["Required."]})
        services.add_attachment(actor=request.user, tq=tq, upload=f, description=request.data.get("description", ""), request=request)
        return Response(self._detail(tq.pk), status=http.HTTP_201_CREATED)

    def attachment(self, request, *a, **kw):
        tq = self.get_object()
        att = Attachment.objects.filter(entity_type="technical_query", entity_id=tq.id, pk=kw["aid"]).first()
        if att is None:
            raise NotFound()
        if request.method == "DELETE":
            services.delete_attachment(actor=request.user, tq=tq, attachment=att, request=request)
            return Response(self._detail(tq.pk))
        try:
            handle = storage.storage().open(att.storage_key, "rb")
        except FileNotFoundError:
            raise NotFound("The stored file is missing.")
        audit.record(action="attachment.downloaded", entity_type="attachment", entity_id=att.id, actor=request.user, project=att.project,
                     request=request, metadata={"tq": tq.tq_number, "filename": att.original_filename})
        resp = FileResponse(handle, as_attachment=True, filename=att.original_filename, content_type=att.mime_type)
        resp["X-Content-Type-Options"] = "nosniff"
        return resp

    def export(self, request, *a, **kw):
        qs = self.filter_queryset(self.get_queryset())
        audit.record(action="report.exported", entity_type="project", entity_id=self.get_project().id, actor=request.user,
                     project=self.get_project(), request=request, metadata={"report": "tq_register"})
        return xlsx_response("TQ register", EXPORT_HEADERS, export_rows(qs), "tq-register")


class TQDashboardView(ProjectNestedMixin, APIView):
    def get(self, request, project_id):
        project = self.get_project()
        if not can_view_tqs(request.user, project):
            raise PermissionDenied()
        return Response(tq_summary(tqs_for(request.user, project)))


def tq_summary(qs):
    today = timezone.localdate()
    by = lambda f: {r[f] or "": r["n"] for r in qs.values(f).annotate(n=Count("id"))}  # noqa: E731
    answered = list(qs.filter(submitted_at__isnull=False, answered_date__isnull=False).values_list("submitted_at", "answered_date"))
    times = [(a - s.date()).days for s, a in answered]
    overdue = qs.filter(services.overdue_q(today)).order_by("response_due_date")
    return {
        "total": qs.count(),
        "open": qs.filter(status__in=list(OPEN_STATUSES)).count(),
        "overdue": overdue.count(),
        "by_status": by("status"),
        "by_priority": by("priority"),
        "by_discipline": by("discipline__code"),
        "avg_response_days": round(sum(times) / len(times), 1) if times else None,
        "overdue_list": [{"id": str(t.id), "number": t.tq_number, "subject": t.subject[:120], "due": D(t.response_due_date),
                          "assigned_to": t.assigned_to_company.company_code if t.assigned_to_company else ""} for t in overdue[:20]],
    }


class TQSettingsView(ProjectNestedMixin, APIView):
    def get(self, request, project_id):
        self.require("project.view")
        return Response(settings_store.get_settings(self.get_project()))

    def patch(self, request, project_id):
        self.require("project.manage")
        project = self.get_project()
        patch = settings_store.validate_patch(request.data)
        old = settings_store.get_settings(project)
        s = dict(project.settings or {})
        stored = dict(s.get("tq", {}))
        if "response_days" in patch:
            stored["response_days"] = {**stored.get("response_days", {}), **patch["response_days"]}
        s["tq"] = stored
        project.settings = s
        project.save(update_fields=["settings", "updated_at"])
        audit.record(action="tq.settings.updated", entity_type="project", entity_id=project.id, actor=request.user, project=project,
                     request=request, old=old, new=settings_store.get_settings(project))
        return Response(settings_store.get_settings(project))
