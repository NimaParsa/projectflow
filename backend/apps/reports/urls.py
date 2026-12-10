from django.urls import path

from . import views as v

P = "projects/<uuid:project_id>/"

urlpatterns = [
    path(f"{P}dashboard/", v.DashboardView.as_view(), name="project-dashboard"),
    path(f"{P}dashboard/s-curve/", v.SCurveView.as_view(), name="project-s-curve"),
    path(f"{P}reports/", v.ReportCatalogView.as_view(), name="report-catalog"),
    path(f"{P}reports/final-books/", v.FinalBookListView.as_view(), name="final-book-list"),
    path(f"{P}reports/final-books/<uuid:pk>/download/", v.FinalBookDownloadView.as_view(), name="final-book-download"),
    path(f"{P}reports/<slug:key>/", v.ReportView.as_view(), name="report"),
]
