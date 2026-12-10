from datetime import timedelta

from django.db import transaction
from django.db.models import Count, F
from django.http import FileResponse
from django.utils import timezone
from rest_framework import serializers, status as http
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.core.exceptions import DomainError
from apps.engineering import storage
from apps.engineering.selectors import overdue_q
from apps.projects.policy import has_permission
from apps.projects.views import ProjectNestedMixin

from . import catalog, render
from .models import FinalBook, FinalBookStatus
from .progress import filtered_documents, planned_vs_actual, progress_breakdown, s_curve

D = lambda v: v.isoformat() if v else ""  # noqa: E731


def _params(request):
    return {k: v for k, v in request.query_params.items() if v not in (None, "")}


class DashboardView(ProjectNestedMixin, APIView):
    """Project dashboard (Blueprint 16.1). Every block is computed with the same visibility rules as the registers; blocks the user
    has no permission for are omitted."""

    def get(self, request, project_id):
        project = self.get_project()
        user = request.user
        if not has_permission(user, project.id, "project.view"):
            raise PermissionDenied()
        p = _params(request)
        today = timezone.localdate()
        out = {"generated_at": timezone.now(), "filters": p}
        can = lambda code: has_permission(user, project.id, code)  # noqa: E731
        if can("document.view"):
            docs = filtered_documents(user, project, p)
            out["progress"] = progress_breakdown(docs)
            out["planned_vs_actual"] = planned_vs_actual(docs, today)
            out["by_status"] = list(docs.values(code=F("current_status__code"), name=F("current_status__name"), color=F("current_status__color"))
                                    .annotate(count=Count("id")).order_by("current_status__sort_order"))
            out["overdue_documents"] = [
                {"id": str(d.id), "number": d.document_number, "title": d.title[:120], "due": D(d.forecast_date or d.planned_date),
                 "status": d.current_status.code if d.current_status else ""}
                for d in docs.filter(overdue_q(today)).order_by("forecast_date", "planned_date")[:10]]
            from apps.workflow.models import WorkflowInstance, WorkflowTask
            tasks = WorkflowTask.objects.filter(project=project, status="open")
            done = WorkflowInstance.objects.filter(project=project, entity_type="document_revision", status="completed", completed_at__isnull=False)
            durations = [(c - s).total_seconds() / 86400 for s, c in done.values_list("started_at", "completed_at")[:2000]]
            out["workflow"] = {"open_tasks": tasks.count(), "overdue_tasks": tasks.filter(due_date__lt=timezone.now()).count(),
                               "pending_reviews": tasks.filter(task_type__in=["review", "approval"]).count(),
                               "avg_review_days": round(sum(durations) / len(durations), 1) if durations else None}
            from apps.transmittals.selectors import transmittals_for
            trs = transmittals_for(user, project)
            out["transmittals"] = {"by_status": {r["status"]: r["n"] for r in trs.values("status").annotate(n=Count("id", distinct=True))},
                                   "awaiting_response": trs.filter(status__in=["sent", "received"], response_due_date__lt=today).count()}
            from apps.comments.models import OUTSTANDING
            from apps.comments.selectors import comments_for
            cm = comments_for(user, project)
            out["comments"] = {"by_status": {r["resolution_status"]: r["n"] for r in cm.values("resolution_status").annotate(n=Count("id"))},
                               "outstanding": cm.filter(resolution_status__in=OUTSTANDING, carried_to__isnull=True).count()}
        from apps.tq.selectors import can_view_tqs, tqs_for
        if can_view_tqs(user, project):
            from apps.tq.views import tq_summary
            out["tq"] = tq_summary(tqs_for(user, project))
        if can("material.view"):
            from apps.procurement.consumers import overdue_vdrl_q
            from apps.procurement.models import MaterialRequisition, PurchaseOrder, VendorDocument
            by = lambda qs, f: {r[f]: r["n"] for r in qs.values(f).annotate(n=Count("id"))}  # noqa: E731
            pos = PurchaseOrder.objects.filter(project=project)
            out["procurement"] = {
                "requisitions": by(MaterialRequisition.objects.filter(project=project), "status"), "purchase_orders": by(pos, "status"),
                "late_orders": pos.filter(actual_delivery_date__isnull=True, delivery_date__lt=today).exclude(status__in=["cancelled", "closed", "delivered"]).count(),
                "vendor_documents": by(VendorDocument.objects.filter(project=project), "status"),
                "vendor_documents_overdue": VendorDocument.objects.filter(project=project).filter(overdue_vdrl_q(today)).count()}
        if can("audit.view"):
            from apps.audit.models import AuditLog
            out["recent_activity"] = [{"at": a.timestamp, "user": a.actor.username if a.actor else "system", "action": a.action,
                                       "entity_type": a.entity_type} for a in AuditLog.objects.filter(project=project).select_related("actor")
                                      .order_by("-timestamp")[:12]]
        return Response(out)


class SCurveView(ProjectNestedMixin, APIView):
    def get(self, request, project_id):
        project = self.get_project()
        self.require("document.view")
        return Response(s_curve(filtered_documents(request.user, project, _params(request))))


class ReportCatalogView(ProjectNestedMixin, APIView):
    def get(self, request, project_id):
        project = self.get_project()
        self.require("report.view")
        return Response([dict(r.describe(), can_export=has_permission(request.user, project.id, "report.export"))
                         for r in catalog.REPORTS if r.allowed(request.user, project)])


class ReportView(ProjectNestedMixin, APIView):
    """GET ?file_format=json (preview, first 200 rows) | xlsx | csv | pdf, plus filters."""

    def get(self, request, project_id, key):
        project = self.get_project()
        rep = catalog.get(key)
        if rep is None:
            raise NotFound()
        if not rep.allowed(request.user, project):
            raise PermissionDenied()
        p = _params(request)
        fmt = p.pop("file_format", "json")
        lang = p.pop("lang", getattr(request.user, "preferred_language", "fa") or "fa")
        rows = rep.rows(request.user, project, p)
        if fmt == "json":
            data = []
            for n, r in enumerate(rows):
                if n >= 200:
                    break
                data.append(["" if v is None else (v if isinstance(v, (int, float)) else str(v)) for v in r])
            return Response({"key": rep.key, "title": rep.title, "title_fa": rep.title_fa, "headers": rep.headers, "rows": data,
                             "truncated": len(data) >= 200})
        if not has_permission(request.user, project.id, "report.export"):
            raise PermissionDenied()
        if fmt not in ("xlsx", "csv", "pdf"):
            raise DomainError("file_format must be json, xlsx, csv or pdf.", details={"file_format": ["Invalid."]})
        name = f"{project.project_code}-{rep.key}-{timezone.localdate():%Y%m%d}"
        title = rep.title_fa if lang == "fa" else rep.title
        subtitle = ", ".join(f"{k}={v}" for k, v in p.items())
        audit.record(action="report.exported", entity_type="project", entity_id=project.id, actor=request.user, project=project, request=request,
                     metadata={"report": rep.key, "format": fmt, "filters": p})
        if fmt == "csv":
            return render.csv_(rep.headers, rows, name)
        if fmt == "pdf":
            return render.pdf(title, rep.headers, rows, name, project, subtitle, lang)
        return render.xlsx(title, rep.headers, rows, name, meta=f"{project.project_code} — {title} — {timezone.localdate()}")


class FinalBookSerializer(serializers.ModelSerializer):
    created_by = serializers.SerializerMethodField()

    class Meta:
        model = FinalBook
        fields = ["id", "name", "options", "status", "file_size", "checksum", "document_count", "file_count", "missing_files", "error", "created_by",
                  "created_at", "started_at", "finished_at"]

    def get_created_by(self, o):
        return o.created_by.get_full_name() or o.created_by.username if o.created_by else None


class FinalBookCreate(serializers.Serializer):
    name = serializers.CharField(max_length=200, required=False, allow_blank=True)
    revision_mode = serializers.ChoiceField(choices=["current", "all"], default="current")
    filters = serializers.DictField(child=serializers.CharField(allow_blank=True), required=False, default=dict)


class FinalBookListView(ProjectNestedMixin, APIView):
    def get(self, request, project_id):
        project = self.get_project()
        self.require("report.export")
        return Response(FinalBookSerializer(FinalBook.objects.filter(project=project).select_related("created_by")[:50], many=True).data)

    def post(self, request, project_id):
        project = self.get_project()
        self.require("report.export")
        self.require("document.view")
        ser = FinalBookCreate(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        if FinalBook.objects.filter(project=project, status__in=[FinalBookStatus.QUEUED, FinalBookStatus.RUNNING],
                                    created_at__gt=timezone.now() - timedelta(hours=2)).exists():
            raise DomainError("Another Final Book is being prepared for this project; wait until it is ready.", code="FINAL_BOOK_BUSY",
                              status_code=409)
        filters = {k: val for k, val in (v.get("filters") or {}).items() if k in catalog.ENG_FILTERS and val}
        name = (v.get("name") or "").strip() or f"FinalBook-{project.project_code}-{timezone.localdate():%Y%m%d}"
        fb = FinalBook.objects.create(project=project, name=name, options={"revision_mode": v["revision_mode"], "filters": filters},
                                      created_by=request.user)
        audit.record(action="final_book.requested", entity_type="final_book", entity_id=fb.id, actor=request.user, project=project, request=request,
                     metadata=fb.options)

        def kick():
            from .tasks import build_final_book
            try:
                build_final_book.delay(str(fb.id))
            except Exception:   # no broker: the periodic job builds it
                pass
        transaction.on_commit(kick)
        return Response(FinalBookSerializer(fb).data, status=http.HTTP_202_ACCEPTED)


class FinalBookDownloadView(ProjectNestedMixin, APIView):
    def get(self, request, project_id, pk):
        project = self.get_project()
        self.require("report.export")
        fb = FinalBook.objects.filter(project=project, pk=pk, status=FinalBookStatus.READY).first()
        if fb is None:
            raise NotFound()
        try:
            handle = storage.storage().open(fb.storage_key, "rb")
        except FileNotFoundError:
            raise NotFound("The package file is missing.")
        audit.record(action="final_book.downloaded", entity_type="final_book", entity_id=fb.id, actor=request.user, project=project, request=request)
        resp = FileResponse(handle, as_attachment=True, filename=f"{fb.name}.zip", content_type="application/zip")
        resp["X-Content-Type-Options"] = "nosniff"
        return resp
