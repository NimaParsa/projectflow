import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import connections

from apps.audit.models import AuditLog
from apps.engineering import services
from apps.engineering.models import Document, DocumentRevision, DocumentStatus, DocumentStatusHistory, NumberingSequence

from .conftest import api, cfg, doc_payload, ids, join, make_doc, make_user, results


def u(p, tail=""):
    return f"/api/v1/projects/{p.id}/{tail}"


# ================================================================== numbering
def test_auto_numbering_follows_the_rule_and_counts_per_scope(ew):
    first = make_doc(ew)
    second = make_doc(ew)
    other_type = make_doc(ew, document_type=str(cfg(ew.p1, "DocumentType", "PFD").id))
    assert [first["document_number"], second["document_number"], other_type["document_number"]] == ["P1-PR-PID-0001", "P1-PR-PID-0002", "P1-PR-PFD-0001"]
    assert make_doc(ew, project=ew.p2, user=ew.admin2)["document_number"] == "P2-PR-PID-0001"  # counters are per project


def test_manual_numbers_must_be_unique_and_auto_numbering_skips_taken_numbers(ew):
    make_doc(ew, document_number="P1-PR-PID-0001")
    r = api(ew.admin1).post(u(ew.p1, "documents/"), doc_payload(ew, document_number="p1-pr-pid-0001"), format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "DUPLICATE_DOCUMENT_NUMBER"
    assert make_doc(ew)["document_number"] == "P1-PR-PID-0002"  # 0001 was taken manually


def test_numbering_is_safe_under_concurrent_requests(tw):
    from apps.engineering.services import seed_project_defaults
    seed_project_defaults(tw.p1)
    payload = {"title": "t", "discipline": cfg(tw.p1, "Discipline", "PR"), "document_type": cfg(tw.p1, "DocumentType", "PID"),
               "originator_company": tw.owner, "responsible_company": tw.epc}
    n = 20
    barrier = threading.Barrier(n)  # one task per thread, so all n requests really start together

    def worker(_):
        try:
            barrier.wait()
            return services.create_document(actor=tw.admin1, project=tw.p1, data=dict(payload)).document_number
        finally:
            connections.close_all()

    with ThreadPoolExecutor(n) as pool:
        numbers = list(pool.map(worker, range(n)))
    assert len(set(numbers)) == n
    assert sorted(numbers) == [f"P1-PR-PID-{i:04d}" for i in range(1, n + 1)]
    assert NumberingSequence.objects.get(project=tw.p1).value == n


def test_numbering_preview_does_not_consume_the_sequence(ew):
    body = {"discipline": str(cfg(ew.p1, "Discipline", "ME").id), "document_type": str(cfg(ew.p1, "DocumentType", "EDS").id)}
    c = api(ew.admin1)
    assert c.post(u(ew.p1, "numbering-rules/preview/"), body, format="json").json()["number"] == "P1-ME-EDS-0001"
    assert c.post(u(ew.p1, "numbering-rules/preview/"), body, format="json").json()["number"] == "P1-ME-EDS-0001"
    custom = c.post(u(ew.p1, "numbering-rules/preview/"), {**body, "pattern": "{PROJECT}/{DISCIPLINE}/{YEAR}/{SEQUENCE}", "sequence_padding": 3}, format="json")
    assert custom.json()["number"].startswith("P1/ME/") and custom.json()["number"].endswith("/001")
    assert not NumberingSequence.objects.filter(project=ew.p1).exists()


def test_numbering_rule_validation_and_single_active_rule(ew):
    c = api(ew.admin1)
    assert c.post(u(ew.p1, "numbering-rules/"), {"pattern": "{PROJECT}-{NOPE}-{SEQUENCE}"}, format="json").status_code == 400
    assert c.post(u(ew.p1, "numbering-rules/"), {"pattern": "{PROJECT}-NOSEQ"}, format="json").status_code == 400
    assert c.post(u(ew.p1, "numbering-rules/"), {"pattern": "{PROJECT}-{SEQUENCE}", "sequence_scope": ["BOGUS"]}, format="json").status_code == 400
    r = c.post(u(ew.p1, "numbering-rules/"), {"pattern": "{PROJECT}-{DISCIPLINE}-{SEQUENCE}", "sequence_scope": ["DISCIPLINE"], "sequence_padding": 3}, format="json")
    assert r.status_code == 201
    active = [x for x in c.get(u(ew.p1, "numbering-rules/")).json() if x["is_active"] and x["entity_type"] == "document"]
    assert [x["id"] for x in active] == [r.json()["id"]]
    assert make_doc(ew)["document_number"] == "P1-PR-001"


def test_changing_the_rule_never_renumbers_existing_documents(ew):
    old = make_doc(ew)
    api(ew.admin1).post(u(ew.p1, "numbering-rules/"), {"pattern": "X-{SEQUENCE}", "sequence_padding": 2}, format="json")
    assert Document.objects.get(pk=old["id"]).document_number == "P1-PR-PID-0001"
    assert make_doc(ew)["document_number"] == "X-01"


def test_package_scope_allows_same_number_in_different_packages(ew):
    c = api(ew.admin1)
    pa = c.post(u(ew.p1, "packages/"), {"code": "PKG-A", "name": "A"}, format="json").json()["id"]
    pb = c.post(u(ew.p1, "packages/"), {"code": "PKG-B", "name": "B"}, format="json").json()["id"]
    make_doc(ew, document_number="DUP-1", package=pa)
    assert c.post(u(ew.p1, "documents/"), doc_payload(ew, document_number="DUP-1", package=pb), format="json").status_code == 409  # project scope
    assert c.patch(u(ew.p1, "engineering/settings/"), {"numbering_scope": "package"}, format="json").status_code == 200
    assert make_doc(ew, document_number="DUP-1", package=pb)["document_number"] == "DUP-1"
    assert c.post(u(ew.p1, "documents/"), doc_payload(ew, document_number="DUP-1", package=pb), format="json").status_code == 409


# ================================================================== document rules
def test_reference_validation(ew):
    c, url = api(ew.admin1), u(ew.p1, "documents/")
    foreign_disc = str(cfg(ew.p2, "Discipline", "PR").id)
    assert c.post(url, doc_payload(ew, discipline=foreign_disc), format="json").status_code == 400                       # other project's discipline
    assert c.post(url, doc_payload(ew, discipline=str(cfg(ew.p1, "Discipline", "EL").id)), format="json").status_code == 201  # any discipline may use PID (Phase 4 change)
    stranger = make_user("x")  # company not linked to the project
    from .conftest import make_company
    assert c.post(url, doc_payload(ew, originator_company=str(make_company("NOPE").id)), format="json").status_code == 400
    api(ew.admin1).patch(u(ew.p1, f"disciplines/{cfg(ew.p1, 'Discipline', 'PR').id}/"), {"is_active": False}, format="json")
    assert c.post(url, doc_payload(ew), format="json").status_code == 400                                                   # inactive discipline
    assert stranger  # keep linter quiet


def test_required_metadata_per_document_type(ew):
    c = api(ew.admin1)
    t = cfg(ew.p1, "DocumentType", "PID")
    c.patch(u(ew.p1, f"document-types/{t.id}/"), {"required_metadata": ["client_doc_no"]}, format="json")
    assert c.post(u(ew.p1, "documents/"), doc_payload(ew), format="json").status_code == 400
    assert make_doc(ew, metadata={"client_doc_no": "C-1"})["metadata"] == {"client_doc_no": "C-1"}


def test_document_number_cannot_be_edited_and_cancelled_documents_are_locked(ew):
    d = make_doc(ew)
    c = api(ew.admin1)
    r = c.patch(u(ew.p1, f"documents/{d['id']}/"), {"document_number": "HACK", "title": "New title"}, format="json")
    assert r.status_code == 200 and r.json()["document_number"] == d["document_number"] and r.json()["title"] == "New title"
    assert c.patch(u(ew.p1, f"documents/{d['id']}/"), {"lifecycle_status": "cancelled"}, format="json").status_code == 200
    assert c.patch(u(ew.p1, f"documents/{d['id']}/"), {"title": "again"}, format="json").status_code == 409
    assert c.post(u(ew.p1, f"documents/{d['id']}/revisions/"), {}, format="json").status_code == 409


def test_delete_only_before_a_document_has_history(ew):
    fresh, issued = make_doc(ew), make_doc(ew)
    c = api(ew.admin1)
    rev = c.get(u(ew.p1, f"documents/{issued['id']}/revisions/")).json()[0]["id"]
    assert c.post(u(ew.p1, f"revisions/{rev}/submit/")).status_code == 200
    assert c.delete(u(ew.p1, f"documents/{issued['id']}/")).status_code == 409
    assert c.delete(u(ew.p1, f"documents/{fresh['id']}/")).status_code == 204
    assert c.get(u(ew.p1, f"documents/{fresh['id']}/")).status_code == 404


# ================================================================== revisions & status
def _rev(ew, doc):
    return api(ew.admin1).get(u(ew.p1, f"documents/{doc['id']}/revisions/")).json()


def test_new_document_gets_an_initial_revision_with_history(ew):
    d = make_doc(ew)
    assert d["current_revision"]["revision_code"] == "0" and d["current_status"]["code"] == "IFC"
    rev = _rev(ew, d)[0]
    hist = api(ew.admin1).get(u(ew.p1, f"revisions/{rev['id']}/history/")).json()
    assert [(h["old_status"], h["new_status"]) for h in hist] == [(None, "IFC")]


def test_revision_restriction_close_then_create_and_previous_revisions_are_kept(ew):
    d = make_doc(ew)
    c, url = api(ew.admin1), u(ew.p1, f"documents/{d['id']}/revisions/")
    r = c.post(url, {}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "REVISION_RESTRICTED"
    rev0 = _rev(ew, d)[0]["id"]
    assert c.post(u(ew.p1, f"revisions/{rev0}/close/")).status_code == 200
    r = c.post(url, {"change_summary": "Rev 1"}, format="json")
    assert r.status_code == 201 and (r.json()["revision_code"], r.json()["revision_sequence"]) == ("1", 2)
    detail = c.get(u(ew.p1, f"documents/{d['id']}/")).json()
    assert detail["current_revision"]["revision_code"] == "1" and detail["current_status"]["code"] == "IFC"
    assert [x["revision_code"] for x in _rev(ew, d)] == ["1", "0"]


def test_revision_code_schemes_and_duplicates(ew):
    c = api(ew.admin1)
    c.patch(u(ew.p1, "engineering/settings/"), {"revision_rules": {"code_scheme": "alpha", "first_code": "A", "require_previous_closed": False}}, format="json")
    d = make_doc(ew)
    assert d["current_revision"]["revision_code"] == "A"
    url = u(ew.p1, f"documents/{d['id']}/revisions/")
    assert [c.post(url, {}, format="json").json()["revision_code"] for _ in range(2)] == ["B", "C"]
    dup = c.post(url, {"revision_code": "a"}, format="json")
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "DUPLICATE_REVISION"
    c.patch(u(ew.p1, "engineering/settings/"), {"revision_rules": {"code_scheme": "custom_list", "custom_list": ["C", "0", "1"]}}, format="json")
    assert c.post(url, {}, format="json").json()["revision_code"] == "0"  # after C comes the next entry of the list


def test_closed_revisions_are_immutable(ew):
    d = make_doc(ew)
    c = api(ew.admin1)
    rev = _rev(ew, d)[0]["id"]
    c.post(u(ew.p1, f"revisions/{rev}/close/"))
    assert c.patch(u(ew.p1, f"revisions/{rev}/"), {"description": "x"}, format="json").status_code == 409
    ifa = str(cfg(ew.p1, "DocumentStatus", "IFA").id)
    assert c.post(u(ew.p1, f"revisions/{rev}/change-status/"), {"status": ifa}, format="json").status_code == 409
    assert c.post(u(ew.p1, f"revisions/{rev}/close/")).status_code == 409
    assert c.post(u(ew.p1, f"revisions/{rev}/submit/")).status_code == 409


def test_status_transitions_follow_the_configured_graph_and_write_history(ew):
    d = make_doc(ew)
    c = api(ew.admin1)
    rev = _rev(ew, d)[0]["id"]
    st = lambda code: str(cfg(ew.p1, "DocumentStatus", code).id)  # noqa: E731
    change = lambda code, reason="": c.post(u(ew.p1, f"revisions/{rev}/change-status/"), {"status": st(code), "reason": reason}, format="json")  # noqa: E731
    assert change("AB").status_code == 409                    # IFC -> AB is not configured
    assert change("IFC").status_code == 400                   # already IFC
    assert change("IFA", "sent to client").status_code == 200
    assert change("AFC").status_code == 200 and change("AB").status_code == 200
    assert change("VOID").status_code == 409                  # AB is terminal
    detail = c.get(u(ew.p1, f"documents/{d['id']}/")).json()
    assert detail["current_status"]["code"] == "AB"
    hist = c.get(u(ew.p1, f"revisions/{rev}/history/")).json()
    assert [h["new_status"] for h in hist] == ["IFC", "IFA", "AFC", "AB"] and hist[1]["reason"] == "sent to client"
    assert AuditLog.objects.filter(action="document.status.changed", entity_id=rev).count() == 3


def test_status_of_an_old_revision_does_not_change_the_document_status(ew):
    d = make_doc(ew)
    c = api(ew.admin1)
    rev0 = _rev(ew, d)[0]["id"]
    c.post(u(ew.p1, f"revisions/{rev0}/close/"))
    c.post(u(ew.p1, f"documents/{d['id']}/revisions/"), {}, format="json")
    # rev0 is closed, so it cannot change; the current revision (1) drives the document status
    c.post(u(ew.p1, f"revisions/{_rev(ew, d)[0]['id']}/change-status/"), {"status": str(cfg(ew.p1, "DocumentStatus", "IFA").id)}, format="json")
    assert c.get(u(ew.p1, f"documents/{d['id']}/")).json()["current_status"]["code"] == "IFA"


def test_status_configuration_cannot_point_to_other_projects_and_codes_are_fixed(ew):
    c = api(ew.admin1)
    draft = cfg(ew.p1, "DocumentStatus", "IFC")
    foreign = str(cfg(ew.p2, "DocumentStatus", "IFA").id)
    assert c.patch(u(ew.p1, f"statuses/{draft.id}/"), {"allowed_next": [foreign]}, format="json").status_code == 400
    r = c.patch(u(ew.p1, f"statuses/{draft.id}/"), {"code": "HACK", "progress_contribution": "15.5", "color": "#112233"}, format="json")
    assert r.status_code == 200 and r.json()["code"] == "IFC" and r.json()["progress_contribution"] == "15.50"
    assert c.patch(u(ew.p1, f"statuses/{draft.id}/"), {"color": "red"}, format="json").status_code == 400
    assert c.post(u(ew.p1, "statuses/"), {"code": "ifc", "name": "dup"}, format="json").status_code == 409


# ================================================================== permissions, isolation, scoping
def test_permissions_per_action(ew):
    d = make_doc(ew)
    rev = _rev(ew, d)[0]["id"]
    url_docs = u(ew.p1, "documents/")
    assert api(ew.viewer1).get(url_docs).status_code == 200
    assert api(ew.viewer1).post(url_docs, doc_payload(ew), format="json").status_code == 403
    assert api(ew.eng1).post(url_docs, doc_payload(ew, title="by engineer"), format="json").status_code == 201
    assert api(ew.eng1).post(u(ew.p1, f"revisions/{rev}/close/")).status_code == 403          # no document.close
    assert api(ew.eng1).post(u(ew.p1, f"documents/{d['id']}/revisions/"), {}, format="json").status_code == 403  # no document.revise
    assert api(ew.eng1).delete(u(ew.p1, f"documents/{d['id']}/")).status_code == 403
    assert api(ew.viewer1).get(u(ew.p1, "documents/export/")).status_code == 403              # report.export
    assert api(ew.viewer1).patch(u(ew.p1, "engineering/settings/"), {"numbering_scope": "package"}, format="json").status_code == 403
    assert api(ew.viewer1).get(u(ew.p1, "engineering/settings/")).status_code == 200
    assert api(ew.viewer1).post(u(ew.p1, "disciplines/"), {"code": "ZZ", "name": "x"}, format="json").status_code == 403
    assert api(ew.viewer1).get(u(ew.p1, "disciplines/")).status_code == 200


def test_cross_project_access_is_blocked_everywhere(ew):
    p2doc = make_doc(ew, project=ew.p2, user=ew.admin2)
    p2rev = api(ew.admin2).get(u(ew.p2, f"documents/{p2doc['id']}/revisions/")).json()[0]["id"]
    c = api(ew.admin1)
    assert c.get(u(ew.p2, "documents/")).status_code == 404
    assert c.get(u(ew.p1, f"documents/{p2doc['id']}/")).status_code == 404                # P2 document id under P1's path
    assert c.get(u(ew.p1, f"documents/{p2doc['id']}/revisions/")).status_code == 404
    assert c.post(u(ew.p1, f"revisions/{p2rev}/close/")).status_code == 404
    assert c.get(u(ew.p1, f"revisions/{p2rev}/")).status_code == 404
    assert c.get(u(ew.p2, "disciplines/")).status_code == 404
    assert c.patch(u(ew.p2, "engineering/settings/"), {"numbering_scope": "package"}, format="json").status_code == 404
    assert api(ew.outsider).get(u(ew.p1, "documents/")).status_code == 404


def test_vendor_only_sees_and_creates_documents_of_its_own_company(ew):
    own = make_doc(ew, user=ew.admin1, originator_company=str(ew.va.id), responsible_company=str(ew.va.id), title="vendor A drawing")
    other = make_doc(ew, user=ew.admin1, originator_company=str(ew.vb.id), responsible_company=str(ew.vb.id), title="vendor B drawing")
    regular = make_doc(ew, title="owner doc")
    va = api(ew.uva)
    assert ids(va.get(u(ew.p1, "documents/"))) == {own["id"]}
    assert va.get(u(ew.p1, f"documents/{other['id']}/")).status_code == 404
    assert va.get(u(ew.p1, f"documents/{regular['id']}/")).status_code == 404
    other_rev = api(ew.admin1).get(u(ew.p1, f"documents/{other['id']}/revisions/")).json()[0]["id"]
    assert va.get(u(ew.p1, f"revisions/{other_rev}/")).status_code == 404
    assert va.post(u(ew.p1, "documents/"), doc_payload(ew), format="json").status_code == 403   # neither company is its own
    ok = va.post(u(ew.p1, "documents/"), doc_payload(ew, originator_company=str(ew.va.id), responsible_company=str(ew.va.id)), format="json")
    assert ok.status_code == 201
    assert len(ids(api(ew.admin1).get(u(ew.p1, "documents/")))) == 4
    assert va.patch(u(ew.p1, f"documents/{own['id']}/"), {"responsible_company": str(ew.vb.id), "originator_company": str(ew.vb.id)}, format="json").status_code == 403


# ================================================================== list / search / filter / sort
def test_listing_filters_search_sorting_pagination(ew):
    import datetime
    past = (datetime.date.today() - datetime.timedelta(days=10)).isoformat()
    future = (datetime.date.today() + datetime.timedelta(days=10)).isoformat()
    a = make_doc(ew, title="Cooling water P&ID", planned_date=past)
    b = make_doc(ew, title="Pump datasheet", discipline=str(cfg(ew.p1, "Discipline", "ME").id), document_type=str(cfg(ew.p1, "DocumentType", "EDS").id), planned_date=future)
    c_ = make_doc(ew, title="Closed one", planned_date=past, actual_date=past)
    api(ew.admin1).patch(u(ew.p1, f"documents/{c_['id']}/"), {"document_priority": "high"}, format="json")
    c, url = api(ew.admin1), u(ew.p1, "documents/")
    assert ids(c.get(url + "?discipline=" + str(cfg(ew.p1, "Discipline", "ME").id))) == {b["id"]}
    assert ids(c.get(url + "?q=cooling")) == {a["id"]}
    assert ids(c.get(url + f"?q={b['document_number'][-4:]}")) >= {b["id"]}
    assert ids(c.get(url + "?overdue=true")) == {a["id"]}                      # c_ has an actual date, b is in the future
    assert ids(c.get(url + "?overdue=false")) == {b["id"], c_["id"]}
    assert ids(c.get(url + "?document_priority=high")) == {c_["id"]}
    assert ids(c.get(url + "?status_code=IFC")) == {a["id"], b["id"], c_["id"]}
    assert ids(c.get(url + "?revision_code=0")) == {a["id"], b["id"], c_["id"]}
    order = [x["id"] for x in results(c.get(url + "?ordering=discipline__code,-planned_date"))]
    assert order == [b["id"], a["id"], c_["id"]] or order == [b["id"], c_["id"], a["id"]]
    assert c.get(url + "?ordering=password").status_code == 200                   # unknown ordering keys are ignored, never injected
    page = c.get(url + "?page_size=2").json()
    assert page["count"] == 3 and len(page["results"]) == 2
    assert [x["is_overdue"] for x in results(c.get(url + "?q=cooling"))] == [True]


def test_document_list_does_not_run_one_query_per_row(ew, django_assert_max_num_queries):
    for i in range(30):
        make_doc(ew, title=f"doc {i}")
    with django_assert_max_num_queries(12):
        r = api(ew.admin1).get(u(ew.p1, "documents/?page_size=30"))
    assert r.status_code == 200 and len(r.json()["results"]) == 30


# ================================================================== configuration & defaults
def test_new_projects_get_the_standard_configuration(w):
    r = api(w.root).post("/api/v1/projects/", {"project_code": "SEED-1", "name": "Seeded"}, format="json")
    assert r.status_code == 201
    from apps.projects.models import Project
    p = Project.objects.get(project_code="SEED-1")
    from apps.engineering.models import Discipline, DocumentStatus, DocumentType, NumberingRule
    assert (Discipline.objects.filter(project=p).count(), DocumentType.objects.filter(project=p).count(),
            DocumentStatus.objects.filter(project=p).count(), NumberingRule.objects.filter(project=p, entity_type="document").count()) == (13, 18, 5, 1)
    progress = {x.code: float(x.progress_contribution) for x in DocumentStatus.objects.filter(project=p)}
    assert progress == {"IFC": 10, "IFA": 40, "AFC": 95, "AB": 100, "VOID": 0}
    graph = {x.code: sorted(x.allowed_next.values_list("code", flat=True)) for x in DocumentStatus.objects.filter(project=p)}
    assert graph == {"IFC": ["IFA", "VOID"], "IFA": ["AFC", "VOID"], "AFC": ["AB", "VOID"], "AB": [], "VOID": []}
    again = api(w.root).post(f"/api/v1/projects/{p.id}/engineering/seed-defaults/")
    assert again.status_code == 200 and set(again.json().values()) == {0}      # idempotent


def test_engineering_settings_validation_and_merge(ew):
    c, url = api(ew.admin1), u(ew.p1, "engineering/settings/")
    assert c.get(url).json()["revision_rules"]["code_scheme"] == "numeric"
    for bad in ({"nope": 1}, {"numbering_scope": "world"}, {"revision_rules": {"code_scheme": "roman"}}, {"attachments": {"allowed_extensions": ["pdf", "exe"]}},
                {"attachments": {"max_file_size_mb": 0}}, {"allow_manual_numbers": "yes"}):
        assert c.patch(url, bad, format="json").status_code == 400, bad
    ok = c.patch(url, {"revision_rules": {"require_previous_closed": False}}, format="json").json()
    assert ok["revision_rules"] == {"code_scheme": "numeric", "first_code": "0", "custom_list": [], "require_previous_closed": False}
    assert AuditLog.objects.filter(action="engineering.settings.updated", project=ew.p1).exists()


def test_system_roles_are_kept_in_sync_with_defaults(db):
    from apps.projects.models import Role, RolePermission
    perms = lambda code: set(RolePermission.objects.filter(role__project=None, role__code=code).values_list("permission__code", flat=True))  # noqa: E731
    assert "document.import" in perms("document_controller") and "document.import" not in perms("viewer")
    assert "document.edit" in perms("vendor_document_controller")
    RolePermission.objects.filter(role=Role.objects.get(project=None, code="viewer")).delete()   # simulate drift
    from apps.projects.signals import seed_defaults
    seed_defaults(None)
    assert "project.view" in perms("viewer")


def test_document_changes_are_audited(ew):
    d = make_doc(ew)
    api(ew.admin1).patch(u(ew.p1, f"documents/{d['id']}/"), {"title": "Renamed"}, format="json")
    entry = AuditLog.objects.get(action="document.updated", entity_id=d["id"])
    assert entry.old_values["title"] == "Test document" and entry.new_values["title"] == "Renamed" and entry.project_id == ew.p1.id
    assert AuditLog.objects.filter(action="document.created", entity_id=d["id"]).exists()


def test_status_history_is_append_only(ew):
    d = make_doc(ew)
    h = DocumentStatusHistory.objects.filter(document_revision__document_id=d["id"]).first()
    h.reason = "tamper"
    with pytest.raises(RuntimeError):
        h.save()


def test_document_history_endpoint_lists_every_revision_and_respects_scope(ew):
    d = make_doc(ew, originator_company=str(ew.va.id), responsible_company=str(ew.va.id))
    c = api(ew.admin1)
    rev0 = _rev(ew, d)[0]["id"]
    c.post(u(ew.p1, f"revisions/{rev0}/change-status/"), {"status": str(cfg(ew.p1, "DocumentStatus", "IFA").id), "reason": "to client"}, format="json")
    c.post(u(ew.p1, f"revisions/{rev0}/close/"))
    c.post(u(ew.p1, f"documents/{d['id']}/revisions/"), {}, format="json")
    url = u(ew.p1, f"documents/{d['id']}/history/")
    data = c.get(url).json()
    assert [(x["revision"], [h["new_status"] for h in x["history"]]) for x in data] == [("0", ["IFC", "IFA"]), ("1", ["IFC"])]
    assert api(ew.viewer1).get(url).status_code == 200        # EPC is not a restricted company type: it sees all project documents
    assert api(ew.uva).get(url).status_code == 200            # vendor A owns the document
    assert api(ew.uvb).get(url).status_code == 404            # vendor B does not
    assert api(ew.outsider).get(url).status_code == 404
    assert api(ew.admin2).get(url).status_code == 404


def test_status_graph_and_progress_are_configured_per_project(ew):
    """Each project owns its statuses: editing progress/graph in P1 must never touch P2."""
    c = api(ew.admin1)
    p1_ifa, p1_afc = cfg(ew.p1, "DocumentStatus", "IFA"), cfg(ew.p1, "DocumentStatus", "AFC")
    r = c.patch(u(ew.p1, f"statuses/{p1_ifa.id}/"), {"progress_contribution": "55", "allowed_next": [str(p1_afc.id)]}, format="json")
    assert r.status_code == 200 and r.json()["progress_contribution"] == "55.00" and r.json()["allowed_next"] == [str(p1_afc.id)]
    assert float(cfg(ew.p2, "DocumentStatus", "IFA").progress_contribution) == 40
    assert sorted(cfg(ew.p2, "DocumentStatus", "IFA").allowed_next.values_list("code", flat=True)) == ["AFC", "VOID"]
    # the MDR shows the project's own value, and a new status can be added with its own progress
    d = make_doc(ew)
    rev = _rev(ew, d)[0]["id"]
    c.post(u(ew.p1, f"revisions/{rev}/change-status/"), {"status": str(p1_ifa.id)}, format="json")
    assert c.get(u(ew.p1, f"documents/{d['id']}/")).json()["current_status"]["progress_contribution"] == "55.00"
    new = c.post(u(ew.p1, "statuses/"), {"code": "IFR", "name": "Issued for Review", "progress_contribution": "25", "category": "under_review"}, format="json")
    assert new.status_code == 201 and new.json()["progress_contribution"] == "25.00"
    assert not api(ew.admin1).get(u(ew.p2, "statuses/")).status_code == 200                      # admin1 has no access to P2
    assert "IFR" not in [x["code"] for x in api(ew.admin2).get(u(ew.p2, "statuses/")).json()]
    assert c.patch(u(ew.p1, f"statuses/{p1_ifa.id}/"), {"progress_contribution": "101"}, format="json").status_code == 400
    assert api(ew.eng1).patch(u(ew.p1, f"statuses/{p1_ifa.id}/"), {"progress_contribution": "1"}, format="json").status_code == 403


def test_auto_numbering_names_the_fields_it_needs(ew):
    from apps.core.exceptions import DomainError
    from apps.engineering.services import create_document
    with pytest.raises(DomainError) as e:
        create_document(actor=ew.admin1, project=ew.p1, data={"title": "no classification"})
    assert set(e.value.details) == {"discipline", "document_type"}
