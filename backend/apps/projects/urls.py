from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("companies", views.CompanyViewSet, basename="company")
router.register("projects", views.ProjectViewSet, basename="project")
router.register("roles", views.RoleViewSet, basename="role")
router.register("permissions", views.PermissionViewSet, basename="permission")
router.register("users", views.UserViewSet, basename="user")

member = views.MembershipViewSet
pcompany = views.ProjectCompanyViewSet

urlpatterns = [
    path("projects/<uuid:project_id>/members/", member.as_view({"get": "list", "post": "create"}), name="project-members"),
    path("projects/<uuid:project_id>/members/<uuid:pk>/", member.as_view({"patch": "partial_update", "delete": "destroy"}), name="project-member"),
    path("projects/<uuid:project_id>/companies/", pcompany.as_view({"get": "list", "post": "create"}), name="project-companies"),
    path("projects/<uuid:project_id>/companies/<uuid:pk>/", pcompany.as_view({"patch": "partial_update"}), name="project-company"),
    *router.urls,
]
