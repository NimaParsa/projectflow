from rest_framework import serializers

from .catalog import TYPES
from .models import Notification, NotificationPreference


class NotificationSerializer(serializers.ModelSerializer):
    project_code = serializers.CharField(source="project.project_code", read_only=True, default=None)

    class Meta:
        model = Notification
        fields = ["id", "project", "project_code", "notification_type", "title", "message", "entity_type", "entity_id", "link", "is_read",
                  "created_at", "read_at"]


class PreferenceSerializer(serializers.ModelSerializer):
    muted_types = serializers.ListField(child=serializers.ChoiceField(choices=TYPES), required=False)

    class Meta:
        model = NotificationPreference
        fields = ["email_enabled", "muted_types"]
