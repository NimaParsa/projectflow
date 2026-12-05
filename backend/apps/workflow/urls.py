from django.urls import path

from . import views as v

P = "projects/<uuid:project_id>/"
D, I, T = v.DefinitionViewSet, v.InstanceViewSet, v.TaskViewSet

urlpatterns = [
    path(f"{P}workflows/", D.as_view({"get": "list", "post": "create"}), name="workflow-list"),
    path(f"{P}workflows/validate/", D.as_view({"post": "validate"}), name="workflow-validate"),
    path(f"{P}workflows/seed-templates/", D.as_view({"post": "seed"}), name="workflow-seed"),
    path(f"{P}workflows/<uuid:pk>/", D.as_view({"get": "retrieve", "patch": "partial_update"}), name="workflow-detail"),
    *[path(f"{P}workflows/<uuid:pk>/{a.replace('_', '-')}/", D.as_view({"post": a}), name=f"workflow-{a}") for a in ("activate", "deactivate", "new_version")],
    path(f"{P}workflow-settings/", v.WorkflowSettingsView.as_view(), name="workflow-settings"),
    path(f"{P}workflow-instances/", I.as_view({"get": "list", "post": "start"}), name="workflow-instance-list"),
    path(f"{P}workflow-instances/<uuid:pk>/", I.as_view({"get": "retrieve"}), name="workflow-instance-detail"),
    path(f"{P}workflow-instances/<uuid:pk>/cancel/", I.as_view({"post": "cancel"}), name="workflow-instance-cancel"),
    path(f"{P}tasks/", T.as_view({"get": "list"}), name="task-list"),
    path(f"{P}tasks/<uuid:pk>/", T.as_view({"get": "retrieve"}), name="task-detail"),
    path(f"{P}tasks/<uuid:pk>/complete/", T.as_view({"post": "complete"}), name="task-complete"),
    path(f"{P}tasks/<uuid:pk>/reassign/", T.as_view({"post": "reassign"}), name="task-reassign"),
    path("tasks/my/", v.MyTasksView.as_view(), name="my-tasks"),
    path("tasks/my/count/", v.MyTaskCountView.as_view(), name="my-tasks-count"),
]
