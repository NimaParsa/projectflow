import pytest
from django.contrib.auth import get_user_model

from apps.audit.models import AuditLog, ImmutableError
from apps.projects import services
from apps.projects.models import ProjectCompany, Role

from .conftest import PASSWORD, api, join, make_company, make_user, results

User = get_user_model()


def url(p, tail=""):
    return f"/api/v1/projects/{p.id}/{tail}"


# ---------------------------------------------------------------- projects & companies
def test_only_superuser_creates_projects_and_gets_initial_admin(w):
    body = {"project_code": "NEW-1", "name": "New", "initial_admin_user": str(w.outsider.id), "initial_admin_company": str(w.owner.id)}
    assert api(w.admin1).post("/api/v1/projects/", body, format="json").status_code == 403
    r = api(w.root).post("/api/v1/projects/", body, format="json")
    assert r.status_code == 201
    assert "NEW-1" in {p["project_code"] for p in results(api(w.outsider).get("/api/v1/projects/"))}
    assert "project.manage" in results(api(w.outsider).get("/api/v1/projects/"))[0]["my_permissions"]


def test_initial_admin_requires_both_fields(w):
    r = api(w.root).post("/api/v1/projects/", {"project_code": "X1", "name": "x", "initial_admin_user": str(w.outsider.id)}, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_project_code_unique_case_insensitive_reusable_after_delete_and_immutable(w):
    c = api(w.root)
    assert c.post("/api/v1/projects/", {"project_code": "p1", "name": "dup"}, format="json").status_code == 409
    assert api(w.admin1).patch(url(w.p1), {"project_code": "CHANGED"}, format="json").status_code == 400
    assert api(w.admin1).patch(url(w.p1), {"name": "Renamed"}, format="json").status_code == 200
    assert api(w.admin1).delete(url(w.p1)).status_code == 204
    assert c.post("/api/v1/projects/", {"project_code": "P1", "name": "again"}, format="json").status_code == 201


def test_project_date_validation(w):
    r = api(w.root).post("/api/v1/projects/", {"project_code": "D1", "name": "d", "start_date": "2026-05-01", "end_date": "2026-04-01"}, format="json")
    assert r.status_code == 400 and "end_date" in r.json()["error"]["details"]


def test_company_code_conflicts_including_case_variants(w):
    c = api(w.admin1)
    assert c.post("/api/v1/companies/", {"name": "N", "company_code": "NEW-C"}, format="json").status_code == 201
    r = c.post("/api/v1/companies/", {"name": "N2", "company_code": "new-c"}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "CONFLICT"


# ---------------------------------------------------------------- last administrator protection
def test_cannot_remove_or_demote_the_last_project_administrator(w):
    c = api(w.root)
    admin = w.m.admin1
    assert c.delete(url(w.p1, f"members/{admin.id}/")).status_code == 409
    viewer = Role.objects.get(project=None, code="viewer")
    assert c.patch(url(w.p1, f"members/{admin.id}/"), {"role": str(viewer.id)}, format="json").status_code == 409
    link = ProjectCompany.objects.get(project=w.p1, company=w.owner)
    assert c.patch(url(w.p1, f"companies/{link.id}/"), {"is_active": False}, format="json").status_code == 409
    admin.refresh_from_db()
    assert admin.is_active and admin.role.code == "project_admin"


def test_removing_an_admin_is_fine_when_another_exists(w):
    second = join(w.p1, make_user("admin1b", w.owner), w.owner, "project_admin")
    assert api(w.admin1).delete(url(w.p1, f"members/{second.id}/")).status_code == 204
    second.refresh_from_db()
    assert second.is_active is False  # deactivated, history kept


def test_cannot_strip_manage_from_the_only_managing_custom_role(w):
    role = services.create_role(actor=w.root, project=w.p2, name="Custom admin", code="custom_admin", permissions=["project.view", "project.manage"])
    w.m.admin2.role = role
    w.m.admin2.save()
    r = api(w.admin2).patch(f"/api/v1/roles/{role.id}/", {"permissions": ["project.view"]}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "LAST_ADMIN"
    assert "project.manage" in services.role_permission_codes(role)


# ---------------------------------------------------------------- roles
def test_system_roles_are_immutable_and_project_roles_work(w):
    c = api(w.admin1)
    viewer = Role.objects.get(project=None, code="viewer")
    r = c.patch(f"/api/v1/roles/{viewer.id}/", {"name": "x"}, format="json")
    assert r.status_code == 403 and r.json()["error"]["code"] == "SYSTEM_ROLE_IMMUTABLE"
    assert c.delete(f"/api/v1/roles/{viewer.id}/").status_code == 403

    r = c.post("/api/v1/roles/", {"project": str(w.p1.id), "code": "doc_reader", "name": "Doc Reader", "copy_from": str(viewer.id),
                                  "permissions": ["document.create"]}, format="json")
    assert r.status_code == 201
    assert set(r.json()["permissions"]) == {"project.view", "document.view", "material.view", "report.view", "document.create"}
    rid = r.json()["id"]
    assert c.post("/api/v1/roles/", {"project": str(w.p1.id), "code": "DOC_READER", "name": "dup"}, format="json").status_code == 409
    assert c.patch(f"/api/v1/roles/{rid}/", {"permissions": ["nope.nope"]}, format="json").status_code == 400
    assert c.patch(f"/api/v1/roles/{rid}/", {"permissions": ["project.view"]}, format="json").status_code == 200
    listed = {x["code"] for x in c.get(f"/api/v1/roles/?project={w.p1.id}").json()}
    assert {"doc_reader", "viewer", "project_admin"} <= listed


def test_role_in_use_cannot_be_deleted_and_non_manager_cannot_create(w):
    role = services.create_role(actor=w.root, project=w.p1, name="R", code="r1", permissions=["project.view"])
    join_user = make_user("temp", w.epc)
    services.add_member(actor=w.root, project=w.p1, user=join_user, company=w.epc, role=role)
    assert api(w.admin1).delete(f"/api/v1/roles/{role.id}/").status_code == 409
    assert api(w.eng1).post("/api/v1/roles/", {"project": str(w.p1.id), "code": "z", "name": "z"}, format="json").status_code == 403


def test_default_roles_and_permissions_are_seeded(db):
    assert Role.objects.filter(project=None, is_system=True).count() == 13
    admin = Role.objects.get(project=None, code="project_admin")
    from apps.projects.models import Permission
    assert set(services.role_permission_codes(admin)) == set(Permission.objects.values_list("code", flat=True))


def test_membership_lifecycle_and_reactivation(w):
    c = api(w.admin1)
    role = str(Role.objects.get(project=None, code="engineer").id)
    body = {"user": str(w.outsider.id), "company": str(w.epc.id), "role": role}
    r = c.post(url(w.p1, "members/"), body, format="json")
    assert r.status_code == 201
    assert c.post(url(w.p1, "members/"), body, format="json").status_code == 409
    mid = r.json()["id"]
    assert c.delete(url(w.p1, f"members/{mid}/")).status_code == 204
    assert api(w.outsider).get(url(w.p1)).status_code == 404
    assert c.post(url(w.p1, "members/"), body, format="json").status_code == 201  # reactivated, same row
    assert api(w.outsider).get(url(w.p1)).status_code == 200


# ---------------------------------------------------------------- users
def test_superuser_user_management_and_password_policy(w):
    c = api(w.root)
    weak = {"username": "newbie", "email": "n@example.com", "password": "123"}
    assert c.post("/api/v1/users/", weak, format="json").status_code == 400
    ok = c.post("/api/v1/users/", {**weak, "password": PASSWORD}, format="json")
    assert ok.status_code == 201 and "password" not in ok.json()
    u = User.objects.get(username="newbie")
    assert u.check_password(PASSWORD) and u.password != PASSWORD
    dup = c.post("/api/v1/users/", {**weak, "username": "other", "password": PASSWORD}, format="json")  # same e-mail
    assert dup.status_code == 400 and "email" in dup.json()["error"]["details"]
    r = c.patch(f"/api/v1/users/{u.id}/", {"is_superuser": True}, format="json")
    u.refresh_from_db()
    assert u.is_superuser is False  # cannot be escalated via the API


# ---------------------------------------------------------------- audit
def test_audit_records_changes_with_old_and_new_values(w):
    api(w.admin1).patch(url(w.p1), {"name": "Renamed"}, format="json", REMOTE_ADDR="10.1.2.3")
    entry = AuditLog.objects.get(action="project.updated", project=w.p1)
    assert entry.actor_id == w.admin1.id and entry.company_id == w.owner.id
    assert entry.old_values["name"] == "Project P1" and entry.new_values["name"] == "Renamed"
    assert entry.ip_address == "10.1.2.3"


def test_audit_never_contains_passwords_or_tokens(w):
    api(w.root).post("/api/v1/users/", {"username": "aud", "email": "a@example.com", "password": PASSWORD}, format="json")
    api().post("/api/v1/auth/login/", {"username": "root", "password": PASSWORD}, format="json")
    api().post("/api/v1/auth/login/", {"username": "root", "password": "WrongPassword1!"}, format="json")
    blob = " ".join(str([e.old_values, e.new_values, e.metadata]) for e in AuditLog.objects.all())
    assert PASSWORD not in blob and "WrongPassword1!" not in blob and "eyJ" not in blob


def test_login_and_failed_login_are_audited(w):
    api().post("/api/v1/auth/login/", {"username": "eng1", "password": PASSWORD}, format="json")
    api().post("/api/v1/auth/login/", {"username": "eng1", "password": "bad-password-1"}, format="json")
    assert AuditLog.objects.filter(action="auth.login", actor=w.eng1).count() == 1
    failed = AuditLog.objects.get(action="auth.login_failed")
    assert failed.actor is None and failed.metadata["username"] == "eng1"


def test_audit_visibility_is_project_scoped_and_read_only(w):
    api(w.admin1).patch(url(w.p1), {"name": "A"}, format="json")
    api(w.admin2).patch(url(w.p2), {"name": "B"}, format="json")
    api().post("/api/v1/auth/login/", {"username": "root", "password": PASSWORD}, format="json")
    mine = results(api(w.admin1).get("/api/v1/audit/"))
    assert mine and {e["project"] for e in mine} == {str(w.p1.id)}
    assert results(api(w.eng1).get("/api/v1/audit/")) == []  # engineer lacks audit.view
    root_actions = {e["action"] for e in results(api(w.root).get("/api/v1/audit/"))}
    assert {"project.updated", "auth.login"} <= root_actions
    assert not any(e["action"] == "auth.login" for e in mine)  # global entries are system-admin only
    assert api(w.root).post("/api/v1/audit/", {}, format="json").status_code == 405
    entry_id = results(api(w.root).get("/api/v1/audit/"))[0]["id"]
    assert api(w.root).delete(f"/api/v1/audit/{entry_id}/").status_code == 405
    assert api(w.admin2).get(f"/api/v1/audit/?project={w.p1.id}").json()["results"] == []


def test_audit_records_are_immutable_in_the_application(w):
    entry = AuditLog.objects.create(action="x", entity_type="t")
    entry.action = "y"
    with pytest.raises(ImmutableError):
        entry.save()
    with pytest.raises(ImmutableError):
        entry.delete()
    with pytest.raises(ImmutableError):
        AuditLog.objects.filter(pk=entry.pk).update(action="z")
    with pytest.raises(ImmutableError):
        AuditLog.objects.all().delete()


@pytest.mark.django_db(transaction=True)
def test_database_level_audit_triggers_block_raw_sql():
    from django.core.management import call_command
    from django.db import connection
    from django.db.utils import DatabaseError

    entry = AuditLog.objects.create(action="x", entity_type="t")
    call_command("install_audit_triggers")
    try:
        with connection.cursor() as cur:
            with pytest.raises(DatabaseError):
                cur.execute("UPDATE audit_auditlog SET action = 'hacked'")
            with pytest.raises(DatabaseError):
                cur.execute("DELETE FROM audit_auditlog")
    finally:
        call_command("install_audit_triggers", "--remove")
    AuditLog.objects.filter(pk=entry.pk)  # still present
    with connection.cursor() as cur:
        cur.execute("DELETE FROM audit_auditlog")


def test_login_rate_limit_applies_and_is_audited(w, monkeypatch):
    from rest_framework.throttling import ScopedRateThrottle
    monkeypatch.setitem(ScopedRateThrottle.THROTTLE_RATES, "login", "3/min")
    codes = [api().post("/api/v1/auth/login/", {"username": "eng1", "password": "bad-password-1"}, format="json").status_code for _ in range(5)]
    assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429]
    assert AuditLog.objects.filter(action="auth.login_throttled").count() == 2
