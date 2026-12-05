from rest_framework import serializers, viewsets
from rest_framework.response import Response

from apps.engineering.views import ActionPermissionMixin

from .dispatcher import retry_event
from .models import OutboxEvent


class EventSerializer(serializers.ModelSerializer):
    class Meta:
        model = OutboxEvent
        fields = ["id", "event_type", "aggregate_type", "aggregate_id", "payload", "status", "retry_count", "last_error", "created_at", "processed_at"]


class EventViewSet(ActionPermissionMixin, viewsets.GenericViewSet):
    """Outbox monitor for project administrators: see failed/dead events and retry them."""
    serializer_class = EventSerializer
    default_permission = "project.manage"
    filterset_fields = ["status", "event_type"]
    ordering = ["-created_at"]

    def get_queryset(self):
        return OutboxEvent.objects.filter(project=self.get_project())

    def list(self, request, *a, **kw):
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        return self.get_paginated_response(EventSerializer(page, many=True).data)

    def summary(self, request, *a, **kw):
        from django.db.models import Count
        rows = self.get_queryset().values("status").annotate(n=Count("id"))
        return Response({r["status"]: r["n"] for r in rows})

    def retry(self, request, *a, **kw):
        ev = retry_event(self.get_object())
        from .dispatcher import dispatch_pending
        dispatch_pending()
        ev.refresh_from_db()
        return Response(EventSerializer(ev).data)
