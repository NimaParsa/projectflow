from django.contrib import admin
from django.conf import settings
from django.urls import include, path, re_path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include("apps.core.urls")),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.projects.urls")),
    path("api/v1/", include("apps.engineering.urls")),
    path("api/v1/", include("apps.transmittals.urls")),
    path("api/v1/", include("apps.comments.urls")),
    path("api/v1/", include("apps.workflow.urls")),
    path("api/v1/", include("apps.notifications.urls")),
    path("api/v1/", include("apps.smartcore.urls")),
    path("api/v1/", include("apps.procurement.urls")),
    path("api/v1/", include("apps.tq.urls")),
    path("api/v1/", include("apps.reports.urls")),
    path("api/v1/", include("apps.audit.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
]

if settings.FRONTEND_DIST:
    from apps.core.spa import index

    urlpatterns += [re_path(r"^(?!api/|admin/|static/).*$", index, name="spa")]
