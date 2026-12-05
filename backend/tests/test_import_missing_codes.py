"""MDR import: unknown discipline / document type codes are listed and, after one confirmation, created automatically."""
from apps.audit.models import AuditLog
from apps.engineering.models import Discipline, Document, DocumentType

from .conftest import api, join, make_doc, make_user
from .test_phase2_files_exchange import csv_file, u

HDR = "document_number,title,discipline,document_type,originator_company,responsible_company"


def upload_and_validate(client, project, f, create_missing=None):
    job = client.post(u(project, "imports/"), {"file": f}, format="multipart").json()
    body = {"mapping": {h: h for h in job["summary"]["headers"]}, "mode": "create"}
    if create_missing is not None:
        body["create_missing_codes"] = create_missing
    return job["id"], client.post(u(project, f"imports/{job['id']}/validate/"), body, format="json")


def sample():
    return csv_file("N-1,General list,GN,LIS,OWN,EPC", "N-2,Civil drawing,CV,DWG,OWN,EPC", "N-3,Another civil drawing,cv,dwg,OWN,EPC",
                    "N-4,Known codes,PR,PID,OWN,EPC", header=HDR)


def test_validation_lists_missing_codes_and_blocks_without_confirmation(ew):
    job_id, r = upload_and_validate(api(ew.admin1), ew.p1, sample())
    job = r.json()
    assert r.status_code == 200 and job["summary"]["create_missing"] is False
    assert job["summary"]["missing_codes"] == {
        "discipline": [{"code": "CV", "rows": 2}, {"code": "GN", "rows": 1}],
        "document_type": [{"code": "DWG", "rows": 2}, {"code": "LIS", "rows": 1}]}
    assert {(e["row"], e["field"]) for e in job["errors"]} == {(2, "discipline"), (2, "document_type"), (3, "discipline"), (3, "document_type"),
                                                               (4, "discipline"), (4, "document_type")}
    ex = api(ew.admin1).post(u(ew.p1, f"imports/{job_id}/execute/"))
    assert ex.status_code == 409 and not Discipline.objects.filter(project=ew.p1, code="GN").exists()


def test_confirmed_import_creates_missing_codes_then_documents(ew):
    c = api(ew.admin1)
    job_id, r = upload_and_validate(c, ew.p1, sample(), create_missing=True)
    job = r.json()
    assert job["errors"] == [] and job["summary"]["create_missing"] is True and job["summary"]["create"] == 4
    assert not Discipline.objects.filter(project=ew.p1, code="GN").exists()            # validation alone creates nothing
    ex = c.post(u(ew.p1, f"imports/{job_id}/execute/")).json()
    assert ex["status"] == "completed" and ex["summary"]["codes_created"] == {"discipline": 2, "document_type": 2}
    cv = Discipline.objects.get(project=ew.p1, code="CV")
    dwg = DocumentType.objects.get(project=ew.p1, code="DWG")
    assert (cv.name, cv.is_active, dwg.name, dwg.discipline) == ("CV", True, "DWG", None)
    assert Discipline.objects.filter(project=ew.p1, code__iexact="cv").count() == 1    # "cv" in row 4 reuses the new "CV"
    n3 = Document.objects.get(project=ew.p1, document_number="N-3")
    assert (n3.discipline_id, n3.document_type_id) == (cv.id, dwg.id)
    assert Document.objects.get(project=ew.p1, document_number="N-4").discipline.code == "PR"
    assert AuditLog.objects.filter(action="discipline.created", entity_id=cv.id).exists()
    assert not Discipline.objects.filter(project=ew.p2, code="CV").exists()           # only the importing project is changed


def test_invalid_or_inactive_codes_are_never_auto_created(ew):
    Discipline.objects.create(project=ew.p1, code="OLD", name="Old", is_active=False)
    f = csv_file("B-1,Bad code,A B,,,", "B-2,Too long,ABCDEFGHIJKLMNOPQ,,,", "B-3,Inactive,old,,,", header=HDR)
    _, r = upload_and_validate(api(ew.admin1), ew.p1, f, create_missing=True)
    job = r.json()
    assert [(e["row"], e["field"]) for e in job["errors"]] == [(2, "discipline"), (3, "discipline"), (4, "discipline")]
    assert "inactive" in job["errors"][2]["message"]
    assert job["summary"]["missing_codes"] == {"discipline": [], "document_type": []}


def test_creating_codes_needs_project_manage(ew):
    pm = make_user("pm1", ew.epc)
    join(ew.p1, pm, ew.epc, "project_manager")                                       # may import, may not change the project setup
    _, r = upload_and_validate(api(pm), ew.p1, sample(), create_missing=True)
    assert r.status_code == 403
    _, r = upload_and_validate(api(pm), ew.p1, sample())                             # plain validation still lists the codes
    assert r.status_code == 200 and len(r.json()["summary"]["missing_codes"]["discipline"]) == 2


def test_execute_rechecks_and_is_all_or_nothing(ew):
    c = api(ew.admin1)
    f = csv_file("N-1,General list,GN,LIS,OWN,EPC", "N-2,Civil drawing,CV,DWG,OWN,EPC", header=HDR)
    job_id, _ = upload_and_validate(c, ew.p1, f, create_missing=True)
    # someone creates a document with the same number between validation and execution -> nothing at all is created
    make_doc(ew, document_number="N-2")
    ex = c.post(u(ew.p1, f"imports/{job_id}/execute/")).json()
    assert ex["status"] == "failed"
    assert not Discipline.objects.filter(project=ew.p1, code__in=["GN", "CV"]).exists()
    assert not DocumentType.objects.filter(project=ew.p1, code__in=["LIS", "DWG"]).exists()
