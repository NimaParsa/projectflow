from django.urls import path

from . import views as v

P = "projects/<uuid:project_id>/procurement/"


def crud(prefix, vs, name, extra=()):
    out = [
        path(f"{P}{prefix}/", vs.as_view({"get": "list", "post": "create"}), name=f"{name}-list"),
        path(f"{P}{prefix}/export/", vs.as_view({"get": "export"}), name=f"{name}-export"),
        path(f"{P}{prefix}/<uuid:pk>/", vs.as_view({"get": "retrieve", "patch": "partial_update"}), name=f"{name}-detail"),
    ]
    for a in extra:
        out.append(path(f"{P}{prefix}/<uuid:pk>/{a.rstrip('_').replace('_', '-')}/", vs.as_view({"post": a}), name=f"{name}-{a.rstrip('_')}"))
    return out


urlpatterns = [
    *crud("packages", v.PackageViewSet, "pp"),
    path(f"{P}materials/import-mto/", v.MaterialViewSet.as_view({"post": "import_mto"}), name="material-import"),
    *crud("materials", v.MaterialViewSet, "material"),
    path(f"{P}mto/", v.MTOViewSet.as_view({"get": "list", "post": "create"}), name="mto-list"),
    path(f"{P}mto/<uuid:pk>/", v.MTOViewSet.as_view({"delete": "destroy"}), name="mto-detail"),
    *crud("requisitions", v.MRViewSet, "mr", ("submit", "approve", "return_", "issue", "revise", "cancel")),
    *crud("purchase-orders", v.POViewSet, "po", ("milestones", "default_milestones", "add_note")),
    path(f"{P}purchase-orders/<uuid:pk>/milestones/<uuid:mid>/", v.POViewSet.as_view({"patch": "milestone", "delete": "milestone"}), name="po-milestone"),
    *crud("vendor-documents", v.VDRLViewSet, "vdrl", ("create_document", "link_document")),
    path(f"{P}dashboard/", v.DashboardView.as_view(), name="procurement-dashboard"),
]
