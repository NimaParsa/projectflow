from django.urls import path

from . import views as v

P = "projects/<uuid:project_id>/"
doc, rev, att, job = v.DocumentViewSet, v.RevisionViewSet, v.AttachmentViewSet, v.ImportJobViewSet


def config(name, view):
    return [path(f"{P}{name}/", view.as_view({"get": "list", "post": "create"}), name=f"{name}-list"),
            path(f"{P}{name}/<uuid:pk>/", view.as_view({"get": "retrieve", "patch": "partial_update"}), name=f"{name}-detail")]


urlpatterns = [
    *config("disciplines", v.DisciplineViewSet), *config("packages", v.PackageViewSet), *config("document-types", v.DocumentTypeViewSet),
    *config("statuses", v.StatusViewSet), *config("numbering-rules", v.NumberingRuleViewSet),
    path(f"{P}numbering-rules/preview/", v.NumberingRuleViewSet.as_view({"post": "preview"}), name="numbering-preview"),
    path(f"{P}engineering/settings/", v.EngineeringSettingsView.as_view(), name="engineering-settings"),
    path(f"{P}engineering/seed-defaults/", v.SeedDefaultsView.as_view(), name="engineering-seed"),
    # documents (fixed paths first)
    path(f"{P}documents/export/", doc.as_view({"get": "export"}), name="document-export"),
    path(f"{P}documents/import-template/", doc.as_view({"get": "import_template"}), name="document-import-template"),
    path(f"{P}documents/", doc.as_view({"get": "list", "post": "create"}), name="document-list"),
    path(f"{P}documents/<uuid:pk>/", doc.as_view({"get": "retrieve", "patch": "partial_update", "delete": "destroy"}), name="document-detail"),
    path(f"{P}documents/<uuid:doc_id>/revisions/", rev.as_view({"get": "list", "post": "create"}), name="document-revisions"),
    path(f"{P}documents/<uuid:doc_id>/history/", v.DocumentHistoryView.as_view(), name="document-history"),
    # revisions
    path(f"{P}revisions/<uuid:pk>/", rev.as_view({"get": "retrieve", "patch": "partial_update"}), name="revision-detail"),
    path(f"{P}revisions/<uuid:pk>/submit/", rev.as_view({"post": "submit"}), name="revision-submit"),
    path(f"{P}revisions/<uuid:pk>/close/", rev.as_view({"post": "close"}), name="revision-close"),
    path(f"{P}revisions/<uuid:pk>/change-status/", rev.as_view({"post": "change_status"}), name="revision-change-status"),
    path(f"{P}revisions/<uuid:pk>/history/", rev.as_view({"get": "history"}), name="revision-history"),
    path(f"{P}revisions/<uuid:pk>/attachments/", rev.as_view({"get": "attachments_list", "post": "attachments_upload"}), name="revision-attachments"),
    # attachments
    path(f"{P}attachments/<uuid:pk>/download/", att.as_view({"get": "download"}), name="attachment-download"),
    path(f"{P}attachments/<uuid:pk>/", att.as_view({"delete": "destroy"}), name="attachment-detail"),
    # imports
    path(f"{P}imports/", job.as_view({"get": "list", "post": "create"}), name="import-list"),
    path(f"{P}imports/<uuid:pk>/", job.as_view({"get": "retrieve"}), name="import-detail"),
    path(f"{P}imports/<uuid:pk>/validate/", job.as_view({"post": "validate"}), name="import-validate"),
    path(f"{P}imports/<uuid:pk>/execute/", job.as_view({"post": "execute"}), name="import-execute"),
    path(f"{P}imports/<uuid:pk>/errors/", job.as_view({"get": "errors_csv"}), name="import-errors"),
]
