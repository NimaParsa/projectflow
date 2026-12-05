"""Phase 5: procurement - materials, MTO, MR, packages, POs, expediting, VDRL, dashboard."""
import io
from datetime import date, timedelta

import pytest
from django.utils import timezone

from apps.notifications.models import Notification
from apps.procurement.models import Material, MaterialRequisition, MTOItem, VendorDocument
from apps.smartcore.dispatcher import dispatch_pending
from apps.smartcore.periodic import run_all
from apps.workflow.models import WorkflowDefinition, WorkflowInstance, WorkflowTask

from .conftest import api, cfg, join, make_doc, make_user, results


def u(p, tail=""):
    return f"/api/v1/projects/{p.id}/procurement/{tail}"


@pytest.fixture
def pw(ew):
    ew.pm = make_user("procman", ew.epc)
    join(ew.p1, ew.pm, ew.epc, "procurement_manager")
    ew.pe = make_user("proceng", ew.epc)
    join(ew.p1, ew.pe, ew.epc, "procurement_engineer")
    ew.lead = make_user("lead1", ew.epc)
    join(ew.p1, ew.lead, ew.epc, "discipline_lead")
    return ew


def post(w, user, tail, body, code=201, project=None):
    r = api(user).post(u(project or w.p1, tail), body, format="json")
    assert r.status_code == code, r.json()
    return r.json()


def material(w, code="PIPE-6-CS", **over):
    return post(w, w.pe, "materials/", {"material_code": code, "description": "Pipe 6in CS SCH40", "unit": "M", "quantity": "120",
                                        "discipline": str(cfg(w.p1, "Discipline", "PI").id), **over})


def test_packages_materials_and_mto_totals(pw):
    pkg = post(pw, pw.pe, "packages/", {"package_number": "PKG-01", "title": "Piping bulk", "package_type": "bulk"})
    blank = post(pw, pw.pe, "packages/", {"package_number": "PKG-00", "title": "From the UI", "description": None, "discipline": None})  # UI sends null
    assert blank["description"] == "" and blank["discipline"] is None
    m = material(pw, package=pkg["id"])
    assert m["package_number"] == "PKG-01" and m["mto_quantity"] == "0.0000"
    r = api(pw.pe).post(u(pw.p1, "materials/"), {"material_code": "pipe-6-cs", "description": "dup", "unit": "M"}, format="json")
    assert r.status_code == 409                                       # codes are unique per project (case-insensitive collation)
    # references must belong to the project
    other_disc = cfg(pw.p2, "Discipline", "PI")
    r = api(pw.pe).post(u(pw.p1, "materials/"), {"material_code": "X", "description": "x", "discipline": str(other_disc.id)}, format="json")
    assert r.status_code == 400
    doc = make_doc(pw)
    post(pw, pw.pe, "mto/", {"material": m["id"], "quantity": "80", "document_revision": doc["current_revision"]["id"], "source_reference": "ISO-001"})
    post(pw, pw.pe, "mto/", {"material": m["id"], "quantity": "45.5"})
    got = api(pw.pe).get(u(pw.p1, f"materials/{m['id']}/")).json()
    assert got["mto_quantity"] == "125.5000"
    assert len(results(api(pw.pe).get(u(pw.p1, f"mto/?document={doc['id']}")))) == 1
    # viewers can read, not write; engineers without material.view cannot read
    assert api(pw.viewer1).get(u(pw.p1, "materials/")).status_code == 200
    assert api(pw.viewer1).post(u(pw.p1, "materials/"), {"material_code": "Y", "description": "y"}, format="json").status_code == 403
    assert api(pw.eng1).get(u(pw.p1, "materials/")).status_code == 403
    assert api(pw.pm).get(u(pw.p1, "materials/export/")).status_code == 200


def test_mto_import_is_validated_and_all_or_nothing(pw):
    material(pw)
    doc = make_doc(pw)
    from apps.engineering.models import Document
    number = Document.objects.get(pk=doc["id"]).document_number
    bad = f"material_code,description,unit,quantity,discipline,document_number\nPIPE-6-CS,,M,10,PI,{number}\nVLV-01,,EA,abc,ZZ,\n"
    f = io.BytesIO(bad.encode())
    f.name = "mto.csv"
    r = api(pw.pe).post(u(pw.p1, "materials/import-mto/"), {"file": f, "dry_run": "false"}, format="multipart")
    errs = {(e["row"], e["field"]) for e in r.json()["errors"]}
    assert errs == {(3, "quantity"), (3, "discipline"), (3, "description")} and MTOItem.objects.count() == 0
    good = f"material_code,description,unit,quantity,discipline,document_number\nPIPE-6-CS,,M,10,PI,{number}\nVLV-01,Gate valve 6in,EA,4,PI,\nVLV-01,,EA,2,,\n"
    f = io.BytesIO(good.encode())
    f.name = "mto.csv"
    r = api(pw.pe).post(u(pw.p1, "materials/import-mto/"), {"file": f, "dry_run": "false"}, format="multipart")
    assert r.json() == {"rows": 3, "new_materials": 1, "errors": [], "imported": True}
    vlv = Material.objects.get(project=pw.p1, material_code="VLV-01")
    assert sum(i.quantity for i in vlv.mto_items.all()) == 6 and MTOItem.objects.filter(document_revision__isnull=False).count() == 1


def test_mr_numbering_lifecycle_and_coverage(pw):
    m = material(pw)
    post(pw, pw.pe, "mto/", {"material": m["id"], "quantity": "100"})
    mr = post(pw, pw.pe, "requisitions/", {"title": "Piping bulk MR", "items": [{"material": m["id"], "quantity": "60"}, {"description": "Gaskets", "quantity": "20", "unit": "EA"}]})
    assert mr["mr_number"] == "MR-0001" and mr["status"] == "draft" and [i["line_no"] for i in mr["items"]] == [1, 2]
    assert mr["items"][0]["description"] == "Pipe 6in CS SCH40" and mr["items"][0]["unit"] == "M"
    mr2 = post(pw, pw.pe, "requisitions/", {"title": "Second", "mr_number": "MR-PI-77"})
    assert mr2["mr_number"] == "MR-PI-77"
    assert api(pw.pe).post(u(pw.p1, f"requisitions/{mr2['id']}/submit/")).status_code == 409   # no lines
    act = lambda name, body=None, code=200, user=None: post(pw, user or pw.pm, f"requisitions/{mr['id']}/{name}/", body or {}, code)  # noqa: E731
    assert act("submit")["status"] == "under_review"
    assert api(pw.pe).patch(u(pw.p1, f"requisitions/{mr['id']}/"), {"title": "x"}, format="json").status_code == 409
    act("return", code=400)                                          # reason required
    assert act("return", {"reason": "Add spec"})["status"] == "returned"
    r = api(pw.pe).patch(u(pw.p1, f"requisitions/{mr['id']}/"), {"items": [{"material": m["id"], "quantity": "100"}]}, format="json")
    assert r.status_code == 200 and r.json()["item_count"] == 1
    act("submit")
    assert act("approve")["status"] == "approved"
    assert act("issue")["status"] == "issued"
    rev = act("revise", {"reason": "qty change"})
    assert rev["status"] == "draft" and rev["revision_code"] == "1"
    dash = api(pw.pm).get(u(pw.p1, "dashboard/")).json()
    assert dash["materials"] == {"total": 1, "with_mto": 1, "covered_by_mr": 1, "coverage_percent": 100.0}
    assert act("cancel", {"reason": "dup"})["status"] == "cancelled"
    assert api(pw.pm).get(u(pw.p1, "dashboard/")).json()["materials"]["covered_by_mr"] == 0   # cancelled MRs do not count
    dispatch_pending()
    assert Notification.objects.filter(recipient=pw.pm, notification_type="mr.created").exists()


def test_mr_approval_workflow(pw):
    d = WorkflowDefinition.objects.get(project=pw.p1, key="mr_approval")
    assert api(pw.admin1).post(f"/api/v1/projects/{pw.p1.id}/workflows/{d.id}/activate/").status_code == 200
    m = material(pw)
    mr = post(pw, pw.pe, "requisitions/", {"title": "MR", "items": [{"material": m["id"], "quantity": "1"}]})
    post(pw, pw.pe, f"requisitions/{mr['id']}/submit/", {}, 200)
    inst = WorkflowInstance.objects.get(entity_id=mr["id"])
    task = WorkflowTask.objects.get(instance=inst)
    assert task.assigned_role.code == "procurement_manager"
    r = api(pw.pm).post(u(pw.p1, f"requisitions/{mr['id']}/approve/"), {}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "WORKFLOW_RUNNING"
    my = api(pw.pm).get("/api/v1/tasks/my/").json()
    assert my[0]["instance"]["link"] == f"/procurement/mr/{mr['id']}"
    r = api(pw.pm).post(f"/api/v1/projects/{pw.p1.id}/tasks/{task.id}/complete/", {"decision": "revise_resubmit"}, format="json")
    assert r.status_code == 200
    got = api(pw.pe).get(u(pw.p1, f"requisitions/{mr['id']}/")).json()
    assert got["status"] == "returned" and got["review_result"] == "revise_resubmit" and got["workflow"]["status"] == "completed"


def test_po_milestones_notes_and_vendor_isolation(pw):
    pkg = post(pw, pw.pe, "packages/", {"package_number": "PKG-02", "title": "Pumps"})
    po_a = post(pw, pw.pe, "purchase-orders/", {"po_number": "PO-001", "vendor": str(pw.va.id), "purchase_package": pkg["id"],
                                                "delivery_date": str(date.today() - timedelta(days=5)), "status": "issued"})
    post(pw, pw.pe, "purchase-orders/", {"po_number": "PO-002", "vendor": str(pw.vb.id)})
    r = api(pw.pe).post(u(pw.p1, "purchase-orders/"), {"po_number": "PO-003", "vendor": str(pw.vb.id), "responsible_user": str(pw.outsider.id)}, format="json")
    assert r.status_code == 400
    d = post(pw, pw.pm, f"purchase-orders/{po_a['id']}/default-milestones/", {}, 200)
    assert len(d["milestones"]) == 6
    mid = d["milestones"][0]["id"]
    r = api(pw.pm).patch(u(pw.p1, f"purchase-orders/{po_a['id']}/milestones/{mid}/"), {"planned_date": str(date.today() - timedelta(days=3))}, format="json")
    assert r.json()["milestones"][0]["delay_days"] == 3 and r.json()["milestone_summary"]["delayed"] == 1
    d = post(pw, pw.pm, f"purchase-orders/{po_a['id']}/add-note/", {"text": "Vendor promised drawings next week"})
    assert d["notes"][0]["author"]["username"] == "procman" and d["delivery_delay_days"] == 5
    # vendors see only their own orders; procurement staff see all; plain engineers none
    assert {p["po_number"] for p in results(api(pw.uva).get(u(pw.p1, "purchase-orders/")))} == {"PO-001"}
    assert {p["po_number"] for p in results(api(pw.uvb).get(u(pw.p1, "purchase-orders/")))} == {"PO-002"}
    assert api(pw.uvb).get(u(pw.p1, f"purchase-orders/{po_a['id']}/")).status_code == 404
    assert api(pw.uva).patch(u(pw.p1, f"purchase-orders/{po_a['id']}/"), {"title": "x"}, format="json").status_code == 403
    assert len(results(api(pw.pe).get(u(pw.p1, "purchase-orders/")))) == 2
    assert api(pw.eng1).get(u(pw.p1, "purchase-orders/")).status_code == 403
    assert api(pw.uva).get(u(pw.p1, "materials/")).status_code == 403
    dash = api(pw.pm).get(u(pw.p1, "dashboard/")).json()
    assert dash["purchase_orders_late"] == 1 and dash["delayed_milestones"][0]["po"] == "PO-001"
    # the periodic job notifies about the delayed milestone once
    run_all()
    run_all()
    assert Notification.objects.filter(notification_type="po.milestone.delayed").count() == 3   # material.edit holders: procman, proceng, admin1 (no responsible set)


def test_vdrl_document_link_and_status_sync(pw):
    po = post(pw, pw.pe, "purchase-orders/", {"po_number": "PO-010", "vendor": str(pw.va.id)})
    vd = post(pw, pw.pe, "vendor-documents/", {"vendor": str(pw.va.id), "purchase_order": po["id"], "document_title": "Pump GA drawing",
                                               "document_type": str(cfg(pw.p1, "DocumentType", "VD").id),
                                               "discipline": str(cfg(pw.p1, "Discipline", "ME").id), "vendor_document_number": "VA-GA-001",
                                               "planned_submission_date": str(date.today() - timedelta(days=1)), "responsible_user": str(pw.pe.id)})
    assert vd["is_overdue"] is True
    assert {v["id"] for v in results(api(pw.uva).get(u(pw.p1, "vendor-documents/")))} == {vd["id"]}
    assert results(api(pw.uvb).get(u(pw.p1, "vendor-documents/"))) == []
    run_all()
    assert Notification.objects.filter(recipient=pw.pe, notification_type="vendor_document.overdue").count() == 1
    vd = post(pw, pw.admin1, f"vendor-documents/{vd['id']}/create-document/", {}, 200)
    assert vd["document_detail"]["document_number"] == "VA-GA-001"
    assert api(pw.admin1).post(u(pw.p1, f"vendor-documents/{vd['id']}/create-document/")).status_code == 409
    # the vendor sees and submits the linked document (originator = vendor)
    doc_id = vd["document"]
    docs = api(pw.uva).get(f"/api/v1/projects/{pw.p1.id}/documents/").json()
    assert doc_id in {d["id"] for d in docs["results"]}
    rid = vd and api(pw.uva).get(f"/api/v1/projects/{pw.p1.id}/documents/{doc_id}/").json()["current_revision"]["id"]
    d = WorkflowDefinition.objects.get(project=pw.p1, key="document_review")
    api(pw.admin1).post(f"/api/v1/projects/{pw.p1.id}/workflows/{d.id}/activate/")
    assert api(pw.uva).post(f"/api/v1/projects/{pw.p1.id}/revisions/{rid}/submit/").status_code == 200
    dispatch_pending()
    v = VendorDocument.objects.get(pk=vd["id"])
    assert v.status == "under_review" and v.actual_submission_date == timezone.localdate()
    task = WorkflowTask.objects.get(instance__entity_id=rid, status="open")
    api(pw.lead).post(f"/api/v1/projects/{pw.p1.id}/tasks/{task.id}/complete/", {"decision": "rejected"}, format="json")
    dispatch_pending()
    v.refresh_from_db()
    assert v.status == "reviewed" and v.review_result == "rejected"
    dash = api(pw.pm).get(u(pw.p1, "dashboard/")).json()
    assert dash["vendor_review_results"] == {"rejected": 1} and dash["vendor_documents_overdue"] == 0
    assert api(pw.pm).get(u(pw.p1, "vendor-documents/export/")).status_code == 200
