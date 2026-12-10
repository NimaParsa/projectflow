"""Give existing projects the TQ approval workflow template as a DRAFT definition (activate it in Project -> Workflows). Idempotent."""
import uuid

from django.db import migrations
from django.utils import timezone


def seed(apps, schema_editor):
    from apps.workflow.defaults import TQ_APPROVAL
    Project = apps.get_model("projects", "Project")
    Definition = apps.get_model("workflow", "WorkflowDefinition")
    for project in Project.objects.filter(deleted_at__isnull=True):
        if not Definition.objects.filter(project=project, key="tq_approval").exists():
            Definition.objects.create(id=uuid.uuid4(), project=project, key="tq_approval", name="Technical Query Approval",
                                      entity_type="technical_query", definition=TQ_APPROVAL, status="draft", version=1, auto_start=True,
                                      created_at=timezone.now())


class Migration(migrations.Migration):
    dependencies = [("tq", "0001_initial"), ("workflow", "0003_alter_workflowdefinition_entity_type")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
