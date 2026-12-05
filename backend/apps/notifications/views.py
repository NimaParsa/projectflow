from rest_framework import mixins, viewsets
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .catalog import TYPES
from .models import Notification, NotificationPreference
from .serializers import NotificationSerializer, PreferenceSerializer


class NotificationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """The user's own notifications only."""
    serializer_class = NotificationSerializer
    filterset_fields = ["is_read", "project", "notification_type"]

    def get_queryset(self):
        return Notification.objects.filter(recipient=self.request.user).select_related("project")

    def read(self, request, pk=None):
        n = self.get_queryset().filter(pk=pk).first()
        if n is None:
            raise NotFound()
        services.mark_read(request.user, [pk])
        n.refresh_from_db()
        return Response(NotificationSerializer(n).data)

    def read_all(self, request):
        return Response({"updated": services.mark_read(request.user)})

    def unread_count(self, request):
        return Response({"unread": self.get_queryset().filter(is_read=False).count()})


class PreferenceView(APIView):
    def _pref(self, user):
        return NotificationPreference.objects.get_or_create(user=user)[0]

    def get(self, request):
        return Response({**PreferenceSerializer(self._pref(request.user)).data, "types": TYPES})

    def patch(self, request):
        ser = PreferenceSerializer(self._pref(request.user), data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        return Response({**ser.data, "types": TYPES})
