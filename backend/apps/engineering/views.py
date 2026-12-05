import csv
import io

from django.http import FileResponse, HttpResponse
from rest_framework import mixins, serializers, status as http, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.core.exceptions import DomainError
from apps.organizations.models import Company
from apps.projects import policy
from apps.projects.views import ProjectNestedMixin

from . import exchange, import_runner, numbering, services, storage
from .filters import DocumentFilter
from .models import (Discipline, DocumentRevision, DocumentStatus, DocumentType, ImportJob, NumberingRule, ProjectPackage)
from .selectors import attachments_for, documents_for, revisions_for
from .serializers import (AttachmentSerializer, ChangeStatusSerializer, DisciplineSerializer, DocumentSerializer, DocumentTypeSerializer,
                          DocumentWriteSerializer, HistorySerializer, ImportJobSerializer, NumberingRuleSerializer, PackageSerializer,
                          RevisionSerializer, RevisionWriteSerializer, StatusSerializer)
from .settings_store import get_settings

SAFE = ("GET", "HEAD", "OPTIONS")


class ActionPermissionMixin(ProjectNestedMixin):
    """Every action declares the project permission it needs; the project itself is resolved through the user's accessible projects."""
    action_permissions = {}
    default_permission = "document.view"

    def check_permissions(self, request):
        super().check_permissions(request)
        # plain APIViews (history, settings...) have no `action`
        self.require(self.action_permissions.get(getattr(self, "action", None), self.default_permission))


# ================================================================== configuration
class ConfigViewSet(ActionPermissionMixin, mixins.ListModelMixin, mixins.CreateModelMixin, mixins.RetrieveModelMixin,
                    mixins.UpdateModelMixin, viewsets.GenericViewSet):
    model = None
    http_method_names = ["get", "post", "patch", "head", "options"]  # deactivate with is_active=false instead of deleting
    pagination_class = None
    filterset_fields = ["is_active"]

    def check_permissions(self, request):
        viewsets.GenericViewSet.check_permissions(self, request)
        self.require("project.view" if request.method in SAFE or self.action == "preview" else "project.manage")

    def get_queryset(self):
        return self.model.objects.filter(project=self.get_project())

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        obj = services.config_create(actor=request.user, project=self.get_project(), model=self.model, data=ser.validated_data, request=request)
        return Response(self.get_serializer(obj).data, status=http.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        obj = self.get_object()
        ser = self.get_serializer(obj, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        obj = services.config_update(actor=request.user, obj=obj, data=ser.validated_data, request=request)
        return Response(self.get_serializer(obj).data)


class DisciplineViewSet(ConfigViewSet):
    model, serializer_class = Discipline, DisciplineSerializer


class PackageViewSet(ConfigViewSet):
    model, serializer_class = ProjectPackage, PackageSerializer


class DocumentTypeViewSet(ConfigViewSet):
    model, serializer_class = DocumentType, DocumentTypeSerializer
    filterset_fields = ["is_active", "discipline"]


class StatusViewSet(ConfigViewSet):
    model, serializer_class = DocumentStatus, StatusSerializer

    def get_queryset(self):
        return super().get_queryset().prefetch_related("allowed_next")


class PreviewSerializer(serializers.Serializer):
    pattern = serializers.CharField(required=False)
    sequence_scope = serializers.ListField(child=serializers.CharField(), required=False)
    sequence_padding = serializers.IntegerField(required=False, min_value=1, max_value=10)
    discipline = serializers.PrimaryKeyRelatedField(queryset=Discipline.objects.all())
    document_type = serializers.PrimaryKeyRelatedField(queryset=DocumentType.objects.all())
    package = serializers.PrimaryKeyRelatedField(queryset=ProjectPackage.objects.all(), required=False, allow_null=True)
    company = serializers.PrimaryKeyRelatedField(queryset=Company.objects.all(), required=False, allow_null=True)


class NumberingRuleViewSet(ConfigViewSet):
    model, serializer_class = NumberingRule, NumberingRuleSerializer

    @action(detail=False, methods=["post"], url_path="preview")
    def preview(self, request, *args, **kwargs):
        project = self.get_project()
        ser = PreviewSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        for key in ("discipline", "document_type", "package"):
            if d.get(key) is not None and d[key].project_id != project.id:
                raise NotFound()
        if d.get("pattern"):
            numbering.validate_rule(d["pattern"], d.get("sequence_scope", []), d.get("sequence_padding", 4))
            rule = NumberingRule(project=project, entity_type="document", pattern=d["pattern"], sequence_scope=d.get("sequence_scope", []),
                                 sequence_padding=d.get("sequence_padding", 4), reset_rule="never")
        else:
            rule = numbering.active_rule(project)
            if rule is None:
                raise DomainError("No active numbering rule.", code="NUMBERING_NOT_CONFIGURED", status_code=409)
        values = numbering.token_values(project, d["discipline"], d["document_type"], d.get("package"), d.get("company"))
        return Response({"number": numbering.preview(project, rule, values)})


class EngineeringSettingsView(ActionPermissionMixin, APIView):
    def check_permissions(self, request):
        APIView.check_permissions(self, request)
        self.require("project.view" if request.method in SAFE else "project.manage")

    def get(self, request, project_id):
        return Response(get_settings(self.get_project()))

    def patch(self, request, project_id):
        return Response(services.update_engineering_settings(actor=request.user, project=self.get_project(), patch=request.data, request=request))


class SeedDefaultsView(ActionPermissionMixin, APIView):
    def check_permissions(self, request):
        APIView.check_permissions(self, request)
        self.require("project.manage")

    def post(self, request, project_id):
        return Response(services.seed_project_defaults(self.get_project(), actor=request.user))


# ================================================================== documents
class DocumentViewSet(ActionPermissionMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = DocumentSerializer
    filterset_class = DocumentFilter
    ordering = ["document_number", "id"]
    ordering_fields = ["document_number", "title", "planned_date", "forecast_date", "actual_date", "updated_at", "document_priority",
                       "document_weight", "discipline__code", "document_type__code", "package__code", "current_status__code",
                       "current_revision__revision_code", "originator_company__company_code", "responsible_company__company_code"]
    action_permissions = {"create": "document.create", "partial_update": "document.edit", "destroy": "document.delete",
                          "export": "report.export", "import_template": "document.import"}
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return documents_for(self.request.user, self.get_project())

    def _scope_check(self, data, instance=None):
        visible = policy.visible_company_ids(self.request.user, self.get_project().id)
        if visible is None:
            return
        orig = data.get("originator_company") or (instance.originator_company if instance else None)
        resp = data.get("responsible_company") or (instance.responsible_company if instance else None)
        if not ((orig and orig.id in visible) or (resp and resp.id in visible)):
            raise PermissionDenied()

    def create(self, request, *args, **kwargs):
        ser = DocumentWriteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        revision_code = data.pop("revision_code", None)
        self._scope_check(data)
        doc = services.create_document(actor=request.user, project=self.get_project(), data=data, revision_code=revision_code, request=request)
        return Response(DocumentSerializer(self.get_queryset().get(pk=doc.pk)).data, status=http.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        doc = self.get_object()
        ser = DocumentWriteSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        data = {k: v for k, v in ser.validated_data.items() if k != "revision_code"}
        self._scope_check(data, doc)
        services.update_document(actor=request.user, document=doc, data=data, request=request)
        return Response(DocumentSerializer(self.get_queryset().get(pk=doc.pk)).data)

    def destroy(self, request, *args, **kwargs):
        services.delete_document(actor=request.user, document=self.get_object(), request=request)
        return Response(status=http.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["get"], url_path="export")
    def export(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        fmt = request.query_params.get("file_format", "xlsx")
        if fmt not in ("xlsx", "csv"):
            raise DomainError("file_format must be xlsx or csv.", details={"file_format": ["Use xlsx or csv."]})
        project = self.get_project()
        name = f"MDR-{project.project_code}"
        audit.record(action="document.exported", entity_type="project", entity_id=project.id, actor=request.user, project=project, request=request,
                     metadata={"format": fmt, "rows": qs.count(), "filters": {k: v for k, v in request.query_params.items() if k != "file_format"}})
        return exchange.export_csv(qs, name) if fmt == "csv" else exchange.export_xlsx(qs, name)

    @action(detail=False, methods=["get"], url_path="import-template")
    def import_template(self, request, *args, **kwargs):
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(exchange.FIELDS)
        w.writerow(["", "Example title", "PR", "PID", "", "OWN", "EPC", "2026-03-21", "", "", "normal", "1", "", "", "active"][:len(exchange.FIELDS)])
        resp = HttpResponse("\ufeff" + buf.getvalue(), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="mdr-import-template.csv"'
        return resp


# ================================================================== revisions
class RevisionViewSet(ActionPermissionMixin, viewsets.GenericViewSet):
    serializer_class = RevisionSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    action_permissions = {"create": "document.revise", "partial_update": "document.edit", "submit": "document.submit", "close": "document.close",
                          "change_status": "document.edit", "attachments_upload": "document.edit"}

    def get_queryset(self):
        return revisions_for(self.request.user, self.get_project())

    def _document(self):
        doc = documents_for(self.request.user, self.get_project()).filter(pk=self.kwargs["doc_id"]).first()
        if doc is None:
            raise NotFound()
        return doc

    def list(self, request, *args, **kwargs):
        revs = self.get_queryset().filter(document=self._document()).order_by("-revision_sequence")
        return Response(RevisionSerializer(revs, many=True).data)

    def create(self, request, *args, **kwargs):
        ser = RevisionWriteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        rev = services.create_revision(actor=request.user, document=self._document(), data=ser.validated_data, request=request)
        return Response(RevisionSerializer(rev).data, status=http.HTTP_201_CREATED)

    def retrieve(self, request, *args, **kwargs):
        return Response(RevisionSerializer(self.get_object()).data)

    def partial_update(self, request, *args, **kwargs):
        rev = self.get_object()
        ser = RevisionWriteSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        return Response(RevisionSerializer(services.update_revision(actor=request.user, revision=rev, data=ser.validated_data, request=request)).data)

    def submit(self, request, *args, **kwargs):
        return Response(RevisionSerializer(services.submit_revision(actor=request.user, revision=self.get_object(), request=request)).data)

    def close(self, request, *args, **kwargs):
        return Response(RevisionSerializer(services.close_revision(actor=request.user, revision=self.get_object(), request=request)).data)

    def change_status(self, request, *args, **kwargs):
        rev = self.get_object()
        ser = ChangeStatusSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        rev = services.change_status(actor=request.user, revision=rev, new_status=ser.validated_data["status"],
                                     reason=ser.validated_data["reason"], request=request)
        return Response(RevisionSerializer(rev).data)

    def history(self, request, *args, **kwargs):
        rows = self.get_object().status_history.select_related("old_status", "new_status", "changed_by")
        return Response(HistorySerializer(rows, many=True).data)

    def attachments_list(self, request, *args, **kwargs):
        rev = self.get_object()
        return Response(AttachmentSerializer(rev.attachments.select_related("uploaded_by"), many=True).data)

    def attachments_upload(self, request, *args, **kwargs):
        rev = self.get_object()
        upload = request.FILES.get("file")
        if upload is None:
            raise DomainError("No file uploaded.", details={"file": ["This field is required."]})
        primary = str(request.data.get("is_primary", "")).lower() in ("1", "true", "yes", "on")
        att = services.add_attachment(actor=request.user, revision=rev, upload=upload, description=request.data.get("description", ""),
                                      is_primary=primary, request=request)
        return Response(AttachmentSerializer(att).data, status=http.HTTP_201_CREATED)


class DocumentHistoryView(ActionPermissionMixin, APIView):
    """Full revision/status timeline of one document."""

    def get(self, request, project_id, doc_id):
        doc = documents_for(request.user, self.get_project()).filter(pk=doc_id).first()
        if doc is None:
            raise NotFound()
        rows = (DocumentRevision.objects.filter(document=doc).order_by("revision_sequence")
                .prefetch_related("status_history__new_status", "status_history__old_status", "status_history__changed_by"))
        out = [{"revision": r.revision_code, "revision_id": str(r.id), "history": HistorySerializer(r.status_history.all(), many=True).data} for r in rows]
        return Response(out)


# ================================================================== attachments
class AttachmentViewSet(ActionPermissionMixin, viewsets.GenericViewSet):
    serializer_class = AttachmentSerializer
    action_permissions = {"destroy": "document.edit"}

    def get_queryset(self):
        return attachments_for(self.request.user, self.get_project(), include_transmitted=self.action == "download")

    def download(self, request, *args, **kwargs):
        att = self.get_object()
        try:
            handle = storage.storage().open(att.storage_key, "rb")
        except FileNotFoundError:
            raise NotFound("The stored file is missing.")
        audit.record(action="attachment.downloaded", entity_type="attachment", entity_id=att.id, actor=request.user, project=att.project,
                     request=request, metadata={"filename": att.original_filename})
        resp = FileResponse(handle, as_attachment=True, filename=att.original_filename, content_type=att.mime_type)
        resp["X-Content-Type-Options"] = "nosniff"
        resp["Cache-Control"] = "private, no-store"
        return resp

    def destroy(self, request, *args, **kwargs):
        services.delete_attachment(actor=request.user, attachment=self.get_object(), request=request)
        return Response(status=http.HTTP_204_NO_CONTENT)


# ================================================================== imports
class ImportJobViewSet(ActionPermissionMixin, viewsets.GenericViewSet):
    serializer_class = ImportJobSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    default_permission = "document.import"
    pagination_class = None

    def get_queryset(self):
        return ImportJob.objects.filter(project=self.get_project()).select_related("created_by")

    def list(self, request, *args, **kwargs):
        return Response(ImportJobSerializer(self.get_queryset()[:50], many=True).data)

    def retrieve(self, request, *args, **kwargs):
        return Response(ImportJobSerializer(self.get_object()).data)

    def create(self, request, *args, **kwargs):
        upload = request.FILES.get("file")
        if upload is None:
            raise DomainError("No file uploaded.", details={"file": ["This field is required."]})
        name = storage.clean_filename(upload.name)
        if storage.extension(name) not in ("xlsx", "csv"):
            raise DomainError("Only .xlsx and .csv files are supported.", details={"file": ["Only .xlsx and .csv files are supported."]})
        from django.conf import settings
        if upload.size > settings.IMPORT_FILE_MAX_MB * 1024 * 1024:
            raise DomainError("File is too large.", details={"file": [f"Maximum {settings.IMPORT_FILE_MAX_MB} MB."]}, status_code=413)
        table = exchange.load_table(upload, name)
        upload.seek(0)
        project = self.get_project()
        key = storage.save(project.id, upload)
        preview = [[str(c) for c in row] for _, row in table["rows"][:10]]
        job = ImportJob.objects.create(project=project, original_filename=name, storage_key=key, created_by=request.user,
                                       sheet=table["sheet"], summary={"sheets": table["sheets"], "headers": table["headers"], "preview": preview,
                                                                       "rows": len(table["rows"])})
        audit.record(action="import.uploaded", entity_type="import_job", entity_id=job.id, actor=request.user, project=project, request=request,
                     metadata={"file": name, "rows": len(table["rows"])})
        return Response(ImportJobSerializer(job).data, status=http.HTTP_201_CREATED)

    def validate(self, request, *args, **kwargs):
        job = self.get_object()
        if job.status in ("completed", "running", "queued"):
            raise DomainError("This import can no longer be validated.", code="CONFLICT", status_code=409)
        mode, mapping = request.data.get("mode", "create"), request.data.get("mapping")
        create_missing = request.data.get("create_missing_codes") in (True, "true", "1", 1)
        if create_missing:
            self.require("project.manage")  # creating disciplines / document types is a project-configuration change
        exchange.validate_mapping(mapping, mode)
        job.sheet = request.data.get("sheet") or job.sheet
        table = import_runner.read_job_table(job)
        _, errors, summary = exchange.dry_run(job.project, table, mapping, mode, create_missing)
        job.mapping, job.mode, job.errors = mapping, mode, errors
        job.summary = {**{k: v for k, v in job.summary.items() if k in ("sheets", "headers", "preview")}, **summary}
        job.status = "validated"
        job.save()
        return Response(ImportJobSerializer(job).data)

    def execute(self, request, *args, **kwargs):
        from django.conf import settings
        job = self.get_object()
        if job.status != "validated":
            raise DomainError("Validate the import before executing it.", code="NOT_VALIDATED", status_code=409)
        if job.errors:
            raise DomainError("Fix the validation errors first.", code="HAS_ERRORS", status_code=409)
        if job.summary.get("create_missing"):
            self.require("project.manage")
        if job.summary.get("rows", 0) > settings.IMPORT_SYNC_MAX_ROWS:
            from .tasks import run_import_job
            job.status = "queued"
            job.save(update_fields=["status", "updated_at"])
            run_import_job.delay(str(job.id), str(request.user.id))
            job.refresh_from_db()
        else:
            job = import_runner.run_job(job.id, request.user, request)
        return Response(ImportJobSerializer(job).data, status=http.HTTP_200_OK)

    def errors_csv(self, request, *args, **kwargs):
        job = self.get_object()
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["row", "field", "message"])
        for e in job.errors:
            w.writerow([e.get("row", ""), e.get("field", ""), exchange._safe(e.get("message", ""))])
        resp = HttpResponse("\ufeff" + buf.getvalue(), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="import-errors-{job.id}.csv"'
        return resp
