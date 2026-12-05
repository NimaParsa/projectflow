"""Application services: all writes for organizations/projects/roles/users. Each runs in one transaction together with its audit record."""
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction

from apps.audit import service as audit
from apps.core.exceptions import DomainError
from apps.organizations.models import Company

from .models import Permission, Project, ProjectCompany, ProjectMembership, Role, RolePermission

User = get_user_model()

COMPANY_FIELDS = ["name", "legal_name", "company_code", "company_type", "country", "email", "phone", "address", "is_active"]
PROJECT_FIELDS = ["name", "description", "client_company", "start_date", "end_date", "status", "settings", "timezone"]
USER_FIELDS = ["username", "email", "first_name", "last_name", "phone", "company", "is_active", "is_staff"]


def conflict(message, field=None):
    return DomainError(message, details={field: [message]} if field else {}, code="CONFLICT", status_code=409)


def _save_unique(obj, field, message):
    try:
        with transaction.atomic():
            obj.save()
    except IntegrityError:
        raise conflict(message, field)


def _has_manager(project):
    return ProjectMembership.objects.effective().filter(
        project=project, role__role_permissions__permission__code="project.manage"
    ).exists()


def _guard_last_manager(project, had_manager):
    if had_manager and not _has_manager(project):
        raise DomainError(
            "This change would leave the project without any active Project Administrator.",
            code="LAST_ADMIN", status_code=409,
        )


def _apply(obj, data, fields):
    for f in fields:
        if f in data:
            setattr(obj, f, data[f])


# ---------------------------------------------------------------- companies
@transaction.atomic
def create_company(*, actor, data, request=None):
    company = Company(**{k: v for k, v in data.items() if k in COMPANY_FIELDS})
    _save_unique(company, "company_code", "A company with this code already exists.")
    audit.record(action="company.created", entity_type="company", entity_id=company.id, actor=actor,
                 new=audit.snapshot(company, COMPANY_FIELDS), request=request)
    return company


@transaction.atomic
def update_company(*, actor, company, data, request=None):
    old = audit.snapshot(company, COMPANY_FIELDS)
    _apply(company, data, COMPANY_FIELDS)
    _save_unique(company, "company_code", "A company with this code already exists.")
    audit.record(action="company.updated", entity_type="company", entity_id=company.id, actor=actor,
                 old=old, new=audit.snapshot(company, COMPANY_FIELDS), request=request)
    return company


# ---------------------------------------------------------------- projects
def _global_role(code):
    return Role.objects.get(project__isnull=True, code=code)


@transaction.atomic
def create_project(*, actor, data, initial_admin_user=None, initial_admin_company=None, request=None):
    project = Project(project_code=data["project_code"], **{k: v for k, v in data.items() if k in PROJECT_FIELDS})
    _save_unique(project, "project_code", "A project with this code already exists.")
    if project.client_company_id:
        ProjectCompany.objects.get_or_create(project=project, company=project.client_company, defaults={"project_role": "owner"})
    if initial_admin_user and initial_admin_company:
        ProjectCompany.objects.get_or_create(
            project=project, company=initial_admin_company, defaults={"project_role": initial_admin_company.company_type}
        )
        ProjectMembership.objects.create(project=project, user=initial_admin_user, company=initial_admin_company,
                                         role=_global_role("project_admin"))
    audit.record(action="project.created", entity_type="project", entity_id=project.id, actor=actor, project=project,
                 new=audit.snapshot(project, ["project_code", *PROJECT_FIELDS]), request=request)
    from apps.engineering.services import seed_project_defaults  # lazy: engineering depends on projects

    seed_project_defaults(project, actor=actor)
    return project


@transaction.atomic
def update_project(*, actor, project, data, request=None):
    old = audit.snapshot(project, PROJECT_FIELDS)
    _apply(project, data, PROJECT_FIELDS)
    project.save()
    audit.record(action="project.updated", entity_type="project", entity_id=project.id, actor=actor, project=project,
                 old=old, new=audit.snapshot(project, PROJECT_FIELDS), request=request)
    return project


@transaction.atomic
def delete_project(*, actor, project, request=None):
    project.soft_delete()
    audit.record(action="project.deleted", entity_type="project", entity_id=project.id, actor=actor, project=project,
                 metadata={"soft_delete": True}, request=request)


# ---------------------------------------------------------------- project companies
@transaction.atomic
def add_project_company(*, actor, project, company, project_role, request=None):
    if not company.is_active:
        raise DomainError("Company is inactive.", details={"company": ["Company is inactive."]})
    link = ProjectCompany(project=project, company=company, project_role=project_role)
    _save_unique(link, "company", "This company is already linked to the project.")
    audit.record(action="project.company.added", entity_type="project_company", entity_id=link.id, actor=actor, project=project,
                 new={"company": str(company.id), "project_role": project_role}, request=request)
    return link


@transaction.atomic
def update_project_company(*, actor, link, data, request=None):
    had = _has_manager(link.project)
    old = {"project_role": link.project_role, "is_active": link.is_active}
    _apply(link, data, ["project_role", "is_active"])
    link.save()
    _guard_last_manager(link.project, had)
    audit.record(action="project.company.updated", entity_type="project_company", entity_id=link.id, actor=actor,
                 project=link.project, old=old, new={"project_role": link.project_role, "is_active": link.is_active}, request=request)
    return link


# ---------------------------------------------------------------- memberships
@transaction.atomic
def add_member(*, actor, project, user, company, role, request=None):
    if not ProjectCompany.objects.filter(project=project, company=company, is_active=True).exists():
        raise DomainError("The company is not an active participant of this project.", details={"company": ["Not an active project company."]})
    if role.project_id not in (None, project.id):
        raise DomainError("Role belongs to another project.", details={"role": ["Role belongs to another project."]})
    if not user.is_active:
        raise DomainError("User is inactive.", details={"user": ["User is inactive."]})
    existing = ProjectMembership.objects.filter(project=project, user=user, company=company).first()
    if existing and existing.is_active:
        raise conflict("This user is already a member of the project for this company.", "user")
    if existing:
        existing.role, existing.is_active = role, True
        existing.save()
        membership, action = existing, "project.member.reactivated"
    else:
        membership, action = ProjectMembership.objects.create(project=project, user=user, company=company, role=role), "project.member.added"
    audit.record(action=action, entity_type="project_membership", entity_id=membership.id, actor=actor, project=project,
                 new={"user": str(user.id), "company": str(company.id), "role": role.code}, request=request)
    return membership


@transaction.atomic
def update_member(*, actor, membership, role=None, is_active=None, request=None):
    project = membership.project
    had = _has_manager(project)
    old = {"role": membership.role.code, "is_active": membership.is_active}
    if role is not None:
        if role.project_id not in (None, project.id):
            raise DomainError("Role belongs to another project.", details={"role": ["Role belongs to another project."]})
        membership.role = role
    if is_active is not None:
        membership.is_active = is_active
    membership.save()
    _guard_last_manager(project, had)
    removed = is_active is False and old["is_active"]
    audit.record(action="project.member.removed" if removed else "project.member.updated", entity_type="project_membership",
                 entity_id=membership.id, actor=actor, project=project, old=old,
                 new={"role": membership.role.code, "is_active": membership.is_active}, request=request)
    return membership


# ---------------------------------------------------------------- roles
def _permissions_by_code(codes):
    codes = list(dict.fromkeys(codes))
    found = {p.code: p for p in Permission.objects.filter(code__in=codes)}
    unknown = [c for c in codes if c not in found]
    if unknown:
        raise DomainError("Unknown permission codes.", details={"permissions": unknown})
    return [found[c] for c in codes]


def role_permission_codes(role):
    return sorted(RolePermission.objects.filter(role=role).values_list("permission__code", flat=True))


@transaction.atomic
def create_role(*, actor, project, name, code, description="", permissions=(), copy_from=None, request=None):
    role = Role(project=project, name=name, code=code, description=description)
    _save_unique(role, "code", "A role with this code already exists in the project.")
    codes = list(permissions)
    if copy_from is not None:
        codes += role_permission_codes(copy_from)
    for perm in _permissions_by_code(codes):
        RolePermission.objects.create(role=role, permission=perm)
    audit.record(action="role.created", entity_type="role", entity_id=role.id, actor=actor, project=project,
                 new={"code": code, "name": name, "permissions": role_permission_codes(role)}, request=request)
    return role


@transaction.atomic
def update_role(*, actor, role, data, request=None):
    if role.project_id is None or role.is_system:
        raise DomainError("System roles cannot be modified; create a project role instead.", code="SYSTEM_ROLE_IMMUTABLE", status_code=403)
    had = _has_manager(role.project)
    old = {"name": role.name, "description": role.description, "permissions": role_permission_codes(role)}
    _apply(role, data, ["name", "description"])
    role.save()
    if "permissions" in data:
        wanted = _permissions_by_code(data["permissions"])
        RolePermission.objects.filter(role=role).delete()
        for perm in wanted:
            RolePermission.objects.create(role=role, permission=perm)
    _guard_last_manager(role.project, had)
    audit.record(action="role.updated", entity_type="role", entity_id=role.id, actor=actor, project=role.project, old=old,
                 new={"name": role.name, "description": role.description, "permissions": role_permission_codes(role)}, request=request)
    return role


@transaction.atomic
def delete_role(*, actor, role, request=None):
    if role.project_id is None or role.is_system:
        raise DomainError("System roles cannot be deleted.", code="SYSTEM_ROLE_IMMUTABLE", status_code=403)
    if ProjectMembership.objects.filter(role=role).exists():
        raise conflict("Role is assigned to members and cannot be deleted.")
    project, role_id, code = role.project, role.id, role.code
    role.delete()
    audit.record(action="role.deleted", entity_type="role", entity_id=role_id, actor=actor, project=project, old={"code": code}, request=request)


# ---------------------------------------------------------------- users (system administration)
@transaction.atomic
def create_user(*, actor, data, password, request=None):
    user = User(**data)
    user.set_password(password)
    _save_unique(user, "username", "A user with this username or email already exists.")
    audit.record(action="user.created", entity_type="user", entity_id=user.id, actor=actor,
                 new=audit.snapshot(user, USER_FIELDS), request=request)
    return user


@transaction.atomic
def update_user(*, actor, user, data, password=None, request=None):
    old = audit.snapshot(user, USER_FIELDS)
    _apply(user, data, USER_FIELDS)
    if password:
        user.set_password(password)
    _save_unique(user, "username", "A user with this username or email already exists.")
    audit.record(action="user.updated", entity_type="user", entity_id=user.id, actor=actor, old=old,
                 new=audit.snapshot(user, USER_FIELDS), metadata={"password_changed": bool(password)}, request=request)
    return user
