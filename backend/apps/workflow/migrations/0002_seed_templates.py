"""Give existing projects the standard workflow templates as DRAFT definitions (activate them in Project -> Workflows). Idempotent."""
import uuid

from django.db import migrations
from django.utils import timezone


def seed(apps, schema_editor):
    from apps.workflow.defaults import TEMPLATES
    Project = apps.get_model("projects", "Project")
    Definition = apps.get_model("workflow", "WorkflowDefinition")
    for project in Project.objects.filter(deleted_at__isnull=True):
        for key, name, entity_type, body in TEMPLATES:
            if not Definition.objects.filter(project=project, key=key).exists():
                Definition.objects.create(id=uuid.uuid4(), project=project, key=key, name=name, entity_type=entity_type, definition=body,
                                          status="draft", version=1, auto_start=True, created_at=timezone.now())


class Migration(migrations.Migration):
    dependencies = [("workflow", "0001_initial"), ("projects", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
