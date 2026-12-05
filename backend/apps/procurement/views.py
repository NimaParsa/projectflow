from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status as http, viewsets
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import DomainError
from apps.engineering import exchange as eng_exchange
from apps.engineering.views import ActionPermissionMixin
from apps.projects.views import ProjectNestedMixin
from apps.transmittals.exchange import xlsx_response

from . import services
from .consumers import delayed_milestone_q, overdue_vdrl_q
from .models import (Material, MaterialRequisition, MTOItem, POMilestone, PurchaseOrder, PurchasePackage, VendorDocument)
from .selectors import materials_with_totals, pos_for, vdrl_for, vendor_scope
from .serializers import (ActionSerializer, LinkDocumentSerializer, MaterialSerializer, MilestoneSerializer, MRSerializer, MTOSerializer,
                          NoteSerializer, PackageSerializer, PODetailSerializer, POSerializer, VendorDocumentSerializer)

WRITE = {"create": "material.create", "partial_update": "material.edit", "destroy": "material.edit"}
D = lambda v: v.isoformat() if v else ""  # noqa: E731


class CrudMixin(ActionPermissionMixin):
    model = None
    serializer_class = None
    unique_field = None
    default_permission = "material.view"
    action_permissions = {**WRITE, "export": "report.export"}
    search_fields = []

    def get_queryset(self):
        return self.model.objects.filter(project=self.get_project())

    def search(self, qs):
        q = (self.request.query_params.get("search") or "").strip()
        if q and self.search_fields:
            cond = Q()
            for f in self.search_fields:
                cond |= Q(**{f"{f}__icontains": q})
            qs = qs.filter(cond)
        return qs

    def list(self, request, *a, **kw):
        qs = self.search(self.filter_queryset(self.get_queryset()))
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(self.serializer_class(page, many=True).data)

    def retrieve(self, request, *a, **kw):
        return Response(self.get_detail_serializer()(self.get_object()).data)

    def get_detail_serializer(self):
        return self.serializer_class

    def create(self, request, *a, **kw):
        ser = self.serializer_class(data=request.data)
        ser.is_valid(raise_exception=True)
        obj = services.save_simple(actor=request.user, project=self.get_project(), model=self.model, data=ser.validated_data, request=request,
                                   unique_field=self.unique_field)
        return Response(self.get_detail_serializer()(self.get_queryset().get(pk=obj.pk)).data, status=http.HTTP_201_CREATED)

    def partial_update(self, request, *a, **kw):
        obj = self.get_object()
        ser = self.serializer_class(obj, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        services.save_simple(actor=request.user, project=self.get_project(), model=self.model, data=ser.validated_data, obj=obj, request=request,
                             unique_field=self.unique_field)
        return Response(self.get_detail_serializer()(self.get_queryset().get(pk=obj.pk)).data)


class PackageViewSet(CrudMixin, viewsets.GenericViewSet):
    model, serializer_class, unique_field = PurchasePackage, PackageSerializer, "package_number"
    filterset_fields = ["status", "package_type", "discipline", "responsible_company"]
    search_fields = ["package_number", "title"]
    ordering = ["package_number"]

    def get_queryset(self):
        return super().get_queryset().select_related("discipline", "responsible_company", "responsible_user")

    def export(self, request, *a, **kw):
        qs = self.search(self.filter_queryset(self.get_queryset()))
        rows = ([p.package_number, p.title, p.package_type, p.discipline.code if p.discipline else "", p.status,
                 p.responsible_company.company_code if p.responsible_company else "", D(p.planned_award_date)] for p in qs)
        return xlsx_response("Packages", ["package_number", "title", "type", "discipline", "status", "responsible_company", "planned_award"], rows,
                             "purchase-packages")


class MaterialViewSet(CrudMixin, viewsets.GenericViewSet):
    model, serializer_class, unique_field = Material, MaterialSerializer, "material_code"
    filterset_fields = ["status", "discipline", "package", "material_type"]
    search_fields = ["material_code", "description", "tag_number"]
    ordering = ["material_code"]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    action_permissions = {**CrudMixin.action_permissions, "import_mto": "material.create"}

    def get_queryset(self):
        return materials_with_totals(self.get_project())

    def export(self, request, *a, **kw):
        qs = self.search(self.filter_queryset(self.get_queryset()))
        rows = ([m.material_code, m.description, m.material_type, m.tag_number, m.discipline.code if m.discipline else "", m.unit, m.quantity,
                 m.mto_quantity, m.requested_quantity, m.package.package_number if m.package else "", m.status] for m in qs)
        return xlsx_response("Materials", ["material_code", "description", "material_type", "tag_number", "discipline", "unit", "design_quantity",
                                           "mto_quantity", "requested_quantity", "package", "status"], rows, "materials")

    def import_mto(self, request, *a, **kw):
        """multipart: file (.xlsx/.csv, header row = MTO columns), dry_run=true|false. All-or-nothing."""
        f = request.FILES.get("file")
        if f is None:
            raise DomainError("Upload a file.", details={"file": ["Required."]})
        table = eng_exchange.load_table(f, f.name)
        heads = [str(h).strip().lower() for h in table["headers"]]
        if "material_code" not in heads or "quantity" not in heads:
            raise DomainError("The file needs the columns material_code and quantity.", details={"file": [f"Columns: {services.MTO_COLUMNS}"]})
        rows = [{h: (r[i] if i < len(r) else "") for i, h in enumerate(heads)} for _, r in table["rows"]]
        dry = str(request.data.get("dry_run", "true")).lower() != "false"
        return Response(services.import_mto(actor=request.user, project=self.get_project(), rows=rows, dry_run=dry, request=request))


class MTOViewSet(CrudMixin, viewsets.GenericViewSet):
    model, serializer_class = MTOItem, MTOSerializer
    filterset_fields = ["material", "document_revision"]
    search_fields = ["material__material_code", "source_reference"]
    ordering = ["-created_at"]

    def get_queryset(self):
        qs = super().get_queryset().select_related("material", "document_revision__document", "created_by")
        doc = self.request.query_params.get("document")
        return qs.filter(document_revision__document_id=doc) if doc else qs

    def create(self, request, *a, **kw):
        ser = MTOSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        item = services.add_mto(actor=request.user, project=self.get_project(), data=ser.validated_data, request=request)
        return Response(MTOSerializer(item).data, status=http.HTTP_201_CREATED)

    def destroy(self, request, *a, **kw):
        services.delete_mto(actor=request.user, item=self.get_object(), request=request)
        return Response(status=http.HTTP_204_NO_CONTENT)


class MRViewSet(CrudMixin, viewsets.GenericViewSet):
    model, serializer_class = MaterialRequisition, MRSerializer
    filterset_fields = ["status", "discipline", "package"]
    search_fields = ["mr_number", "title"]
    ordering = ["-created_at"]
    action_permissions = {**CrudMixin.action_permissions, **{a: "material.edit" for a in ("submit", "approve", "return_", "issue", "revise", "cancel")}}

    def get_queryset(self):
        return super().get_queryset().select_related("discipline", "package", "created_by").prefetch_related("items__material")

    def create(self, request, *a, **kw):
        ser = MRSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        items = data.pop("items", [])
        mr = services.create_mr(actor=request.user, project=self.get_project(), data=data, items=items, request=request)
        return Response(MRSerializer(self.get_queryset().get(pk=mr.pk)).data, status=http.HTTP_201_CREATED)

    def partial_update(self, request, *a, **kw):
        mr = self.get_object()
        ser = MRSerializer(mr, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        items = data.pop("items", None)
        services.update_mr(actor=request.user, mr=mr, data=data, items=items, request=request)
        return Response(MRSerializer(self.get_queryset().get(pk=mr.pk)).data)

    def _act(self, request, name):
        ser = ActionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        mr = services.mr_action(actor=request.user, mr=self.get_object(), action=name, reason=ser.validated_data["reason"], request=request)
        return Response(MRSerializer(self.get_queryset().get(pk=mr.pk)).data)

    def submit(self, request, *a, **kw):
        return self._act(request, "submit")

    def approve(self, request, *a, **kw):
        return self._act(request, "approve")

    def return_(self, request, *a, **kw):
        return self._act(request, "return")

    def issue(self, request, *a, **kw):
        return self._act(request, "issue")

    def revise(self, request, *a, **kw):
        return self._act(request, "revise")

    def cancel(self, request, *a, **kw):
        return self._act(request, "cancel")

    def export(self, request, *a, **kw):
        qs = self.search(self.filter_queryset(self.get_queryset()))
        rows = ([m.mr_number, m.revision_code, m.title, m.discipline.code if m.discipline else "", m.package.package_number if m.package else "",
                 m.status, m.review_result, D(m.requested_date), D(m.required_date), m.items.count()] for m in qs)
        return xlsx_response("MR", ["mr_number", "revision", "title", "discipline", "package", "status", "review_result", "requested", "required",
                                    "lines"], rows, "material-requisitions")


class POViewSet(CrudMixin, viewsets.GenericViewSet):
    model, serializer_class, unique_field = PurchaseOrder, POSerializer, "po_number"
    filterset_fields = ["status", "vendor", "purchase_package"]
    search_fields = ["po_number", "title", "vendor__name"]
    ordering = ["po_number"]
    action_permissions = {**CrudMixin.action_permissions, "milestones": "material.edit", "milestone": "material.edit",
                          "default_milestones": "material.edit", "add_note": "material.edit"}

    def check_permissions(self, request):
        viewsets.GenericViewSet.check_permissions(self, request)
        perm = self.action_permissions.get(self.action)
        if perm:
            self.require(perm)
        elif vendor_scope(request.user, self.get_project()) is False:
            raise PermissionDenied()

    def get_queryset(self):
        return pos_for(self.request.user, self.get_project())

    def get_detail_serializer(self):
        return PODetailSerializer

    def milestones(self, request, *a, **kw):
        po = self.get_object()
        ser = MilestoneSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        services.save_milestone(actor=request.user, po=po, data=ser.validated_data, request=request)
        return Response(PODetailSerializer(self.get_queryset().get(pk=po.pk)).data, status=http.HTTP_201_CREATED)

    def milestone(self, request, *a, **kw):
        po = self.get_object()
        m = POMilestone.objects.filter(purchase_order=po, pk=kw["mid"]).first()
        if m is None:
            raise NotFound()
        if request.method == "DELETE":
            services.delete_milestone(actor=request.user, milestone=m, request=request)
        else:
            ser = MilestoneSerializer(m, data=request.data, partial=True)
            ser.is_valid(raise_exception=True)
            services.save_milestone(actor=request.user, po=po, data=ser.validated_data, milestone=m, request=request)
        return Response(PODetailSerializer(self.get_queryset().get(pk=po.pk)).data)

    def default_milestones(self, request, *a, **kw):
        po = self.get_object()
        services.add_default_milestones(actor=request.user, po=po, request=request)
        return Response(PODetailSerializer(self.get_queryset().get(pk=po.pk)).data)

    def add_note(self, request, *a, **kw):
        po = self.get_object()
        ser = NoteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        services.add_note(actor=request.user, po=po, text=ser.validated_data["text"], follow_up_date=ser.validated_data.get("follow_up_date"),
                          request=request)
        return Response(PODetailSerializer(self.get_queryset().get(pk=po.pk)).data, status=http.HTTP_201_CREATED)

    def export(self, request, *a, **kw):
        qs = self.search(self.filter_queryset(self.get_queryset()))
        rows = ([p.po_number, p.title, p.vendor.name, p.purchase_package.package_number if p.purchase_package else "", p.status, D(p.issue_date),
                 D(p.delivery_date), D(p.forecast_delivery_date), D(p.actual_delivery_date)] for p in qs)
        return xlsx_response("PO", ["po_number", "title", "vendor", "package", "status", "issue_date", "contract_delivery", "forecast_delivery",
                                    "actual_delivery"], rows, "purchase-orders")


class VDRLViewSet(POViewSet):
    model, serializer_class, unique_field = VendorDocument, VendorDocumentSerializer, None
    filterset_fields = ["status", "vendor", "purchase_order", "purchase_package", "document_type", "discipline"]
    search_fields = ["vendor_document_number", "document_title"]
    ordering = ["planned_submission_date", "document_title"]
    action_permissions = {**CrudMixin.action_permissions, "create_document": "document.create", "link_document": "material.edit"}

    def get_queryset(self):
        qs = vdrl_for(self.request.user, self.get_project())
        if self.request.query_params.get("overdue") in ("1", "true"):
            qs = qs.filter(overdue_vdrl_q(timezone.localdate()))
        return qs

    def get_detail_serializer(self):
        return VendorDocumentSerializer

    def create_document(self, request, *a, **kw):
        v = services.create_vdrl_document(actor=request.user, vdoc=self.get_object(), request=request)
        return Response(VendorDocumentSerializer(self.get_queryset().get(pk=v.pk)).data)

    def link_document(self, request, *a, **kw):
        ser = LinkDocumentSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = services.link_vdrl_document(actor=request.user, vdoc=self.get_object(), document=ser.validated_data["document"], request=request)
        return Response(VendorDocumentSerializer(self.get_queryset().get(pk=v.pk)).data)

    def export(self, request, *a, **kw):
        qs = self.search(self.filter_queryset(self.get_queryset()))
        rows = ([v.vendor_document_number, v.document_title, v.vendor.name, v.purchase_order.po_number if v.purchase_order else "",
                 v.document_type.code if v.document_type else "", D(v.planned_submission_date), D(v.actual_submission_date), v.status,
                 v.review_result, v.document.current_revision.revision_code if v.document and v.document.current_revision else ""] for v in qs)
        return xlsx_response("VDRL", ["vendor_document_number", "title", "vendor", "po", "document_type", "planned_submission", "actual_submission",
                                      "status", "review_result", "current_revision"], rows, "vdrl")


class DashboardView(ProjectNestedMixin, APIView):
    """Procurement dashboard: MR / PO / VDRL status counts, MTO coverage, overdue vendor documents and delayed milestones."""

    def get(self, request, project_id):
        self.require("material.view")
        project = self.get_project()
        today = timezone.localdate()
        by = lambda qs, f: {r[f]: r["n"] for r in qs.values(f).annotate(n=Count("id"))}  # noqa: E731
        mats = materials_with_totals(project).exclude(status="obsolete")
        mat_rows = list(mats.values("mto_quantity", "requested_quantity"))
        with_mto = [m for m in mat_rows if m["mto_quantity"] > 0]
        covered = [m for m in with_mto if m["requested_quantity"] >= m["mto_quantity"]]
        vd = VendorDocument.objects.filter(project=project)
        delayed = (POMilestone.objects.filter(purchase_order__project=project).exclude(purchase_order__status__in=["cancelled", "closed"])
                   .filter(delayed_milestone_q(today)).select_related("purchase_order__vendor").order_by("planned_date")[:20])
        overdue_vd = vd.filter(overdue_vdrl_q(today)).select_related("vendor").order_by("planned_submission_date")[:20]
        late_po = (PurchaseOrder.objects.filter(project=project, actual_delivery_date__isnull=True, delivery_date__lt=today)
                   .exclude(status__in=["cancelled", "closed", "delivered"]).count())
        return Response({
            "materials": {"total": len(mat_rows), "with_mto": len(with_mto), "covered_by_mr": len(covered),
                          "coverage_percent": round(100 * len(covered) / len(with_mto), 1) if with_mto else None},
            "packages": by(PurchasePackage.objects.filter(project=project), "status"),
            "requisitions": by(MaterialRequisition.objects.filter(project=project), "status"),
            "purchase_orders": by(PurchaseOrder.objects.filter(project=project), "status"),
            "purchase_orders_late": late_po,
            "vendor_documents": by(vd, "status"),
            "vendor_documents_overdue": vd.filter(overdue_vdrl_q(today)).count(),
            "vendor_review_results": by(vd.exclude(review_result=""), "review_result"),
            "delayed_milestones": [{"po_id": str(m.purchase_order_id), "po": m.purchase_order.po_number, "vendor": m.purchase_order.vendor.name,
                                    "milestone": m.name, "planned": D(m.planned_date), "forecast": D(m.forecast_date)} for m in delayed],
            "overdue_vendor_documents": [{"id": str(v.id), "number": v.vendor_document_number, "title": v.document_title, "vendor": v.vendor.name,
                                          "planned": D(v.planned_submission_date)} for v in overdue_vd],
        })
