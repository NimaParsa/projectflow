from django.urls import path

from . import views as v

N = v.NotificationViewSet
urlpatterns = [
    path("notifications/", N.as_view({"get": "list"}), name="notification-list"),
    path("notifications/unread-count/", N.as_view({"get": "unread_count"}), name="notification-unread"),
    path("notifications/read-all/", N.as_view({"post": "read_all"}), name="notification-read-all"),
    path("notifications/preferences/", v.PreferenceView.as_view(), name="notification-preferences"),
    path("notifications/<uuid:pk>/read/", N.as_view({"post": "read"}), name="notification-read"),
]
