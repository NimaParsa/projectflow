from django.core.management.base import BaseCommand

from apps.engineering.services import seed_project_defaults
from apps.projects.models import Project


class Command(BaseCommand):
    help = "Create the standard disciplines/types/statuses/numbering rule for existing projects (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("--project", help="project code; default: all projects")

    def handle(self, *args, **opts):
        qs = Project.objects.all()
        if opts["project"]:
            qs = qs.filter(project_code=opts["project"])
        for p in qs:
            self.stdout.write(f"{p.project_code}: {seed_project_defaults(p)}")
