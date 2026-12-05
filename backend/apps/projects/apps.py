from django.apps import AppConfig
from django.db.models.signals import post_migrate


class ProjectsConfig(AppConfig):
    name = "apps.projects"

    def ready(self):
        # Limited, justified signal use: idempotent seeding of permissions/system roles after migrate.
        from .signals import seed_defaults

        post_migrate.connect(seed_defaults, sender=self, dispatch_uid="projects_seed_defaults")
