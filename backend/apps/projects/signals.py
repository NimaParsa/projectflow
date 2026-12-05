from .defaults import ALL, DEFAULT_ROLES, PERMISSIONS


def seed_defaults(sender, using="default", **kwargs):
    from .models import Permission, Role, RolePermission

    perms = {}
    for code, description in PERMISSIONS:
        obj, _ = Permission.objects.using(using).update_or_create(code=code, defaults={"description": description})
        perms[code] = obj

    for code, (name, codes) in DEFAULT_ROLES.items():
        role, created = Role.objects.using(using).get_or_create(
            project=None, code=code, defaults={"name": name, "is_system": True}
        )
        # System roles cannot be edited through the API, so they are kept exactly in sync with defaults.py.
        wanted = set(ALL if code == "project_admin" else codes)
        RolePermission.objects.using(using).filter(role=role).exclude(permission__code__in=wanted).delete()
        for c in wanted:
            RolePermission.objects.using(using).get_or_create(role=role, permission=perms[c])
