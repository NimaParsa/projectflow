"""Authorization policy: every access decision goes through here (never via frontend, never via a bare global permission).

Chain: User -> effective ProjectMembership (active user/membership, live project, active company, active project-company link)
       -> Role -> Permission -> project scope.
Superusers (system administrators) bypass project checks; `is_staff` alone grants nothing here.
"""
from .models import ProjectCompany, ProjectMembership

# Companies with these project roles only see their own company's people/links inside a project
# (unless the user holds project.manage). Vendors must not see other vendors.
RESTRICTED_COMPANY_ROLES = {"subcontractor", "supplier", "vendor"}


def _authed(user):
    return user is not None and user.is_authenticated


def permission_map(user):
    """{project_id: {permission codes}} for all projects the user can access (one query)."""
    out = {}
    if not _authed(user):
        return out
    rows = ProjectMembership.objects.effective().filter(user=user).values_list(
        "project_id", "role__role_permissions__permission__code"
    )
    for project_id, code in rows:
        codes = out.setdefault(project_id, set())
        if code:
            codes.add(code)
    return out


def permission_codes(user, project_id):
    if not _authed(user):
        return set()
    return set(
        ProjectMembership.objects.effective()
        .filter(user=user, project_id=project_id, role__role_permissions__permission__code__isnull=False)
        .values_list("role__role_permissions__permission__code", flat=True)
    )


def has_permission(user, project_id, code):
    if not _authed(user):
        return False
    if user.is_superuser:
        return True
    return code in permission_codes(user, project_id)


def has_any_permission(user, code):
    """True if the user holds `code` in at least one project (used for global directories, e.g. creating companies)."""
    if not _authed(user):
        return False
    if user.is_superuser:
        return True
    return ProjectMembership.objects.effective().filter(
        user=user, role__role_permissions__permission__code=code
    ).exists()


def visible_company_ids(user, project_id):
    """None = no restriction inside the project; otherwise the set of company ids the user may see."""
    if user.is_superuser or has_permission(user, project_id, "project.manage"):
        return None
    mine = set(
        ProjectMembership.objects.effective().filter(user=user, project_id=project_id).values_list("company_id", flat=True)
    )
    if not mine:
        return None
    roles = set(ProjectCompany.objects.filter(project_id=project_id, company_id__in=mine).values_list("project_role", flat=True))
    if roles and roles <= RESTRICTED_COMPANY_ROLES:
        return mine
    return None


def visible_companies(user):
    from apps.organizations.models import Company

    if not _authed(user):
        return Company.objects.none()
    if user.is_superuser or has_any_permission(user, "project.manage"):
        # Project administrators work with a shared company directory (they must be able to link existing companies).
        return Company.objects.all()
    ids = set()
    if user.company_id:
        ids.add(user.company_id)
    for project_id in set(ProjectMembership.objects.effective().filter(user=user).values_list("project_id", flat=True)):
        restricted_to = visible_company_ids(user, project_id)
        if restricted_to is None:
            ids |= set(ProjectCompany.objects.filter(project_id=project_id).values_list("company_id", flat=True))
        else:
            ids |= restricted_to
    return Company.objects.filter(id__in=ids)


def can_manage_company(user, company):
    if not _authed(user):
        return False
    if user.is_superuser:
        return True
    manageable = ProjectMembership.objects.effective().filter(
        user=user, role__role_permissions__permission__code="project.manage"
    ).values("project_id")
    return ProjectCompany.objects.filter(company=company, project_id__in=manageable).exists()
