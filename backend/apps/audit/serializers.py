from rest_framework import serializers

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    actor_username = serializers.CharField(source="actor.username", read_only=True, default=None)
    project_code = serializers.CharField(source="project.project_code", read_only=True, default=None)

    class Meta:
        model = AuditLog
        fields = ["id", "project", "project_code", "actor", "actor_username", "company", "action", "entity_type", "entity_id",
                  "timestamp", "ip_address", "old_values", "new_values", "metadata"]
        read_only_fields = fields
