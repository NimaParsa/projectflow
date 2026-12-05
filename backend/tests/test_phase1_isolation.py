import pytest

from apps.projects.models import ProjectCompany

from .conftest import api, ids, join, make_company, make_project, make_user, results


def url(p, tail=""):
    return f"/api/v1/projects/{p.id}/{tail}"


@pytest.mark.parametrize("path", ["projects/", "companies/", "roles/", "permissions/", "users/", "audit/"])
def test_unauthenticated_is_rejected_everywhere(db, path):
    assert api().get(f"/api/v1/{path}").status_code == 401


def test_user_lists_only_their_projects(w):
    assert ids(api(w.admin1).get("/api/v1/projects/")) == {str(w.p1.id)}
    assert ids(api(w.admin2).get("/api/v1/projects/")) == {str(w.p2.id)}
    assert results(api(w.outsider).get("/api/v1/projects/")) == []
    assert ids(api(w.root).get("/api/v1/projects/")) == {str(w.p1.id), str(w.p2.id)}


def test_other_project_is_404_not_403_for_every_verb(w):
    c = api(w.admin1)  # administrator of P1, nothing in P2
    assert c.get(url(w.p2)).status_code == 404
    assert c.patch(url(w.p2), {"name": "x"}, format="json").status_code == 404
    assert c.delete(url(w.p2)).status_code == 404
    assert c.get(url(w.p2, "members/")).status_code == 404
    assert c.get(url(w.p2, "companies/")).status_code == 404
    assert c.post(url(w.p2, "members/"), {"user": str(w.outsider.id), "company": str(w.owner.id), "role": "x"}, format="json").status_code == 404


def test_changing_an_id_does_not_reach_another_projects_member(w):
    foreign = w.m.admin2  # membership of P2
    c = api(w.admin1)
    assert c.patch(url(w.p1, f"members/{foreign.id}/"), {"is_active": False}, format="json").status_code == 404
    assert c.delete(url(w.p1, f"members/{foreign.id}/")).status_code == 404
    foreign.refresh_from_db()
    assert foreign.is_active


def test_admin_of_one_project_is_not_admin_of_another(w):
    from apps.projects.policy import has_permission
    assert has_permission(w.admin1, w.p1.id, "project.manage")
    assert not has_permission(w.admin1, w.p2.id, "project.manage")


def test_member_without_manage_cannot_change_project(w):
    c = api(w.eng1)
    assert c.get(url(w.p1)).status_code == 200
    assert c.patch(url(w.p1), {"name": "Hacked"}, format="json").status_code == 403
    assert c.delete(url(w.p1)).status_code == 403
    assert c.post(url(w.p1, "members/"), {"user": str(w.outsider.id), "company": str(w.epc.id), "role": "x"}, format="json").status_code == 403
    w.p1.refresh_from_db()
    assert w.p1.name == "Project P1"


def test_viewer_can_read_members_but_not_write(w):
    c = api(w.viewer1)
    assert c.get(url(w.p1, "members/")).status_code == 200
    assert c.delete(url(w.p1, f"members/{w.m.eng1.id}/")).status_code == 403


def test_vendor_sees_only_own_company_inside_a_project(w):
    r = api(w.uva).get(url(w.p1, "members/"))
    assert {m["user"]["username"] for m in results(r)} == {"uva"}
    links = results(api(w.uva).get(url(w.p1, "companies/")))
    assert {l["company_detail"]["company_code"] for l in links} == {"VEN-A"}


def test_non_restricted_member_and_admin_see_everyone(w):
    assert len(results(api(w.eng1).get(url(w.p1, "members/")))) == 5
    assert len(results(api(w.admin1).get(url(w.p1, "members/")))) == 5


def test_vendor_company_directory_is_limited_to_own_company(w):
    codes = {c["company_code"] for c in results(api(w.uva).get("/api/v1/companies/"))}
    assert codes == {"VEN-A"}


def test_project_admins_share_a_company_directory_but_plain_members_do_not(w):
    admin_codes = {c["company_code"] for c in results(api(w.admin1).get("/api/v1/companies/"))}
    assert {"OWN", "EPC", "VEN-A", "VEN-B"} <= admin_codes
    eng_codes = {c["company_code"] for c in results(api(w.eng1).get("/api/v1/companies/"))}
    assert eng_codes == {"OWN", "EPC", "VEN-A", "VEN-B"}  # non-restricted member sees all companies linked to the project
    assert results(api(w.outsider).get("/api/v1/companies/")) == []


def test_inactive_membership_removes_access(w):
    w.m.eng1.is_active = False
    w.m.eng1.save()
    assert api(w.eng1).get(url(w.p1)).status_code == 404


def test_deactivated_company_or_project_link_removes_access(w):
    ProjectCompany.objects.filter(project=w.p1, company=w.epc).update(is_active=False)
    assert api(w.eng1).get(url(w.p1)).status_code == 404
    w.va.is_active = False
    w.va.save()
    assert api(w.uva).get(url(w.p1)).status_code == 404


def test_soft_deleted_project_is_invisible(w):
    r = api(w.admin1).delete(url(w.p1))
    assert r.status_code == 204
    assert api(w.admin1).get(url(w.p1)).status_code == 404
    assert api(w.root).get(url(w.p1)).status_code == 404


def test_my_permissions_reflect_the_role(w):
    perms = {p["project_code"]: p["my_permissions"] for p in results(api(w.viewer1).get("/api/v1/projects/"))}
    assert "project.view" in perms["P1"] and "project.manage" not in perms["P1"] and "document.create" not in perms["P1"]
    admin_perms = results(api(w.admin1).get("/api/v1/projects/"))[0]["my_permissions"]
    assert "project.manage" in admin_perms and "audit.view" in admin_perms


def test_roles_of_another_project_cannot_be_assigned_or_listed(w):
    from apps.projects import services
    foreign_role = services.create_role(actor=w.admin2, project=w.p2, name="P2 only", code="p2_only", permissions=["project.view"])
    c = api(w.admin1)
    r = c.post(url(w.p1, "members/"), {"user": str(w.outsider.id), "company": str(w.owner.id), "role": str(foreign_role.id)}, format="json")
    assert r.status_code == 400
    assert c.get(f"/api/v1/roles/?project={w.p2.id}").status_code == 404
    assert c.post("/api/v1/roles/", {"project": str(w.p2.id), "code": "x", "name": "x"}, format="json").status_code == 404
    assert c.get(f"/api/v1/roles/{foreign_role.id}/").status_code == 404


def test_membership_requires_active_project_company(w):
    stranger = make_company("STR")
    r = api(w.admin1).post(url(w.p1, "members/"), {"user": str(w.outsider.id), "company": str(stranger.id),
                                                    "role": str(w.m.eng1.role_id)}, format="json")
    assert r.status_code == 400


def test_company_edit_rules(w):
    c = api(w.admin2)  # admin of P2: sees the directory but may not edit a company that is not in his projects
    assert c.patch(f"/api/v1/companies/{w.va.id}/", {"phone": "1"}, format="json").status_code == 403
    assert api(w.admin1).patch(f"/api/v1/companies/{w.va.id}/", {"phone": "1"}, format="json").status_code == 200
    assert api(w.viewer1).post("/api/v1/companies/", {"name": "N", "company_code": "NEW"}, format="json").status_code == 403


def test_user_directory_access(w):
    assert api(w.admin1).get("/api/v1/users/").status_code == 200
    assert results(api(w.viewer1).get("/api/v1/users/")) == []
    body = {"username": "evil", "password": "Str0ng-Passw0rd!", "email": "e@example.com"}
    assert api(w.admin1).post("/api/v1/users/", body, format="json").status_code == 403
    brief = results(api(w.admin1).get("/api/v1/users/"))[0]
    assert "password" not in brief and "is_staff" not in brief


def test_same_company_does_not_grant_access_to_another_project(w):
    p3 = make_project("P3")
    zed = make_user("zed", w.va)
    join(p3, zed, w.va, "viewer")
    assert api(zed).get(url(p3)).status_code == 200
    assert api(w.uva).get(url(p3)).status_code == 404  # same company as zed, but not a member of P3
    assert api(w.uvb).get(url(p3)).status_code == 404
