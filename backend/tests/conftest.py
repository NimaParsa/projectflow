from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.organizations.models import Company
from apps.projects.models import Project, ProjectCompany, ProjectMembership, Role

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!"


@pytest.fixture(autouse=True)
def _clear_cache():
    from django.core.cache import cache
    cache.clear()
    yield
    cache.clear()


def api(user=None):
    c = APIClient()
    if user is not None:
        c.force_authenticate(user)
    return c


def results(response):
    data = response.json()
    return data["results"] if isinstance(data, dict) and "results" in data else data


def ids(response):
    return {str(x["id"]) for x in results(response)}


def make_user(username, company=None, **kw):
    return User.objects.create_user(username=username, email=f"{username}@example.com", password=PASSWORD, company=company, **kw)


def make_company(code, ctype="other", **kw):
    return Company.objects.create(name=f"Company {code}", company_code=code, company_type=ctype, **kw)


def make_project(code, **kw):
    return Project.objects.create(project_code=code, name=f"Project {code}", **kw)


def join(project, user, company, role_code):
    ProjectCompany.objects.get_or_create(project=project, company=company, defaults={"project_role": company.company_type})
    return ProjectMembership.objects.create(project=project, user=user, company=company, role=Role.objects.get(project=None, code=role_code))


def _build_world():
    """A small world: 2 projects, companies of several kinds, users with different roles."""
    owner, epc = make_company("OWN", "owner"), make_company("EPC", "epc_contractor")
    va, vb = make_company("VEN-A", "vendor"), make_company("VEN-B", "vendor")
    p1, p2 = make_project("P1"), make_project("P2")
    root = User.objects.create_superuser(username="root", email="root@example.com", password=PASSWORD)
    admin1, admin2 = make_user("admin1", owner), make_user("admin2", owner)
    eng1, viewer1 = make_user("eng1", epc), make_user("viewer1", epc)
    uva, uvb, outsider = make_user("uva", va), make_user("uvb", vb), make_user("outsider")
    m = SimpleNamespace(
        admin1=join(p1, admin1, owner, "project_admin"), admin2=join(p2, admin2, owner, "project_admin"),
        eng1=join(p1, eng1, epc, "engineer"), viewer1=join(p1, viewer1, epc, "viewer"),
        uva=join(p1, uva, va, "vendor_document_controller"), uvb=join(p1, uvb, vb, "vendor_document_controller"),
    )
    return SimpleNamespace(owner=owner, epc=epc, va=va, vb=vb, p1=p1, p2=p2, root=root, admin1=admin1, admin2=admin2,
                           eng1=eng1, viewer1=viewer1, uva=uva, uvb=uvb, outsider=outsider, m=m)


@pytest.fixture
def w(db):
    return _build_world()


@pytest.fixture
def tw(transactional_db):
    """Same world, committed (for tests that use several DB connections/threads)."""
    return _build_world()


@pytest.fixture
def ew(w):
    """World with the standard engineering configuration seeded in both projects."""
    from apps.engineering.services import seed_project_defaults
    seed_project_defaults(w.p1)
    seed_project_defaults(w.p2)
    ProjectCompany.objects.get_or_create(project=w.p2, company=w.epc, defaults={"project_role": "epc_contractor"})
    return w


def cfg(project, model_name, code):
    from apps.engineering import models as m
    return getattr(m, model_name).objects.get(project=project, code=code)


def doc_payload(w, project=None, **over):
    project = project or w.p1
    return {"title": "Test document", "discipline": str(cfg(project, "Discipline", "PR").id), "document_type": str(cfg(project, "DocumentType", "PID").id),
            "originator_company": str(w.owner.id), "responsible_company": str(w.epc.id), **over}


def make_doc(w, user=None, project=None, **over):
    project = project or w.p1
    r = api(user or w.admin1).post(f"/api/v1/projects/{project.id}/documents/", doc_payload(w, project, **over), format="json")
    assert r.status_code == 201, r.json()
    return r.json()
