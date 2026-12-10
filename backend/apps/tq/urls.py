from django.urls import path

from . import views as v

P = "projects/<uuid:project_id>/tqs/"
vs = v.TQViewSet

urlpatterns = [
    path(P, vs.as_view({"get": "list", "post": "create"}), name="tq-list"),
    path(f"{P}export/", vs.as_view({"get": "export"}), name="tq-export"),
    path(f"{P}dashboard/", v.TQDashboardView.as_view(), name="tq-dashboard"),
    path(f"{P}settings/", v.TQSettingsView.as_view(), name="tq-settings"),
    path(f"{P}<uuid:pk>/", vs.as_view({"get": "retrieve", "patch": "partial_update"}), name="tq-detail"),
    path(f"{P}<uuid:pk>/attachments/", vs.as_view({"post": "attachments"}), name="tq-attachments"),
    path(f"{P}<uuid:pk>/attachments/<uuid:aid>/", vs.as_view({"get": "attachment", "delete": "attachment"}), name="tq-attachment"),
    path(f"{P}<uuid:pk>/<str:name>/", vs.as_view({"post": "action_"}), name="tq-action"),
]
