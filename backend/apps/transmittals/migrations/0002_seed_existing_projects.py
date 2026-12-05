"""Give projects created before Phase 3 the standard transmittal purposes and numbering rule (idempotent)."""
import uuid

from django.db import migrations

PURPOSES = [("FR", "For Review", "Issued for review"), ("FA", "For Approval", "Issued for approval"), ("FI", "For Information", "Issued for information"),
            ("FC", "For Construction", "Issued for construction"), ("FP", "For Procurement", "Issued for procurement"), ("AB", "As-Built", "Issued as-built"),
            ("OT", "Other", "")]


def seed(apps, schema_editor):
    Project = apps.get_model("projects", "Project")
    Purpose = apps.get_model("transmittals", "TransmittalPurpose")
    Rule = apps.get_model("engineering", "NumberingRule")
    for project in Project.objects.filter(deleted_at__isnull=True):
        for i, (code, name, desc) in enumerate(PURPOSES):
            if not Purpose.objects.filter(project=project, code=code).exists():
                Purpose.objects.create(id=uuid.uuid4(), project=project, code=code, name=name, issue_description=desc, sort_order=i)
        if not Rule.objects.filter(project=project, entity_type="transmittal").exists():
            Rule.objects.create(id=uuid.uuid4(), project=project, entity_type="transmittal", pattern="TR-{SEQUENCE}", sequence_scope=[],
                                sequence_padding=3, reset_rule="never", is_active=True)


class Migration(migrations.Migration):
    dependencies = [("transmittals", "0001_initial"), ("engineering", "0002_document_classification_optional"), ("projects", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
