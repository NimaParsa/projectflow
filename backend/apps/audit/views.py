from rest_framework import viewsets

from apps.projects.models import Project

from .models import AuditLog
from .serializers import AuditLogSerializer


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """Superusers see everything. Others see only entries of projects where they hold `audit.view`
    (global entries such as logins are system-administrator only)."""

    serializer_class = AuditLogSerializer
    filterset_fields = {"project": ["exact"], "action": ["exact"], "entity_type": ["exact"], "entity_id": ["exact"],
                        "actor": ["exact"], "timestamp": ["gte", "lte"]}
    ordering_fields = ["timestamp"]
    search_fields = ["action", "entity_type"]

    def get_queryset(self):
        user = self.request.user
        qs = AuditLog.objects.select_related("actor", "project")
        if user.is_superuser:
            return qs
        return qs.filter(project__in=Project.objects.for_user(user, "audit.view"))
