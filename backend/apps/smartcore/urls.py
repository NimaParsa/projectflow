from django.urls import path

from .views import EventViewSet as E

P = "projects/<uuid:project_id>/"
urlpatterns = [
    path(f"{P}events/", E.as_view({"get": "list"}), name="event-list"),
    path(f"{P}events/summary/", E.as_view({"get": "summary"}), name="event-summary"),
    path(f"{P}events/<uuid:pk>/retry/", E.as_view({"post": "retry"}), name="event-retry"),
]
