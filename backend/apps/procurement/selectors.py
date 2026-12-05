from django.db.models import DecimalField, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from apps.projects.policy import has_permission, visible_company_ids

from .models import Material, MRItem, MTOItem, PurchaseOrder, VendorDocument


def vendor_scope(user, project):
    """None = all rows; a set = only rows of these vendor companies; False = no access.
    Procurement staff (material.view) see everything unless their company is a restricted type (vendor/supplier/subcontractor);
    vendors with document access see the purchase orders and vendor documents of their own company."""
    visible = visible_company_ids(user, project.id)
    if has_permission(user, project.id, "material.view"):
        return visible
    if visible is not None and has_permission(user, project.id, "document.view"):
        return visible
    return False


def materials_with_totals(project):
    dec = DecimalField(max_digits=20, decimal_places=4)
    mto = MTOItem.objects.filter(material=OuterRef("pk")).values("material").annotate(s=Sum("quantity")).values("s")
    mr = (MRItem.objects.filter(material=OuterRef("pk")).exclude(requisition__status="cancelled")
          .values("material").annotate(s=Sum("quantity")).values("s"))
    return (Material.objects.filter(project=project).select_related("discipline", "package")
            .annotate(mto_quantity=Coalesce(Subquery(mto, output_field=dec), Value(0), output_field=dec),
                      requested_quantity=Coalesce(Subquery(mr, output_field=dec), Value(0), output_field=dec)))


def pos_for(user, project):
    qs = PurchaseOrder.objects.filter(project=project).select_related("vendor", "purchase_package", "requisition", "responsible_user")
    scope = vendor_scope(user, project)
    if scope is False:
        return qs.none()
    return qs if scope is None else qs.filter(vendor_id__in=scope)


def vdrl_for(user, project):
    qs = VendorDocument.objects.filter(project=project).select_related(
        "vendor", "purchase_order", "purchase_package", "document_type", "discipline", "document__current_revision", "document__current_status",
        "responsible_user")
    scope = vendor_scope(user, project)
    if scope is False:
        return qs.none()
    return qs if scope is None else qs.filter(vendor_id__in=scope)
