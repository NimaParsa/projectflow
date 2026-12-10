"""Phase 6: Technical Query management - numbering, lifecycle, responses history, isolation, attachments, SLA/overdue, workflow, export."""
import io
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.notifications.models import Notification
from apps.smartcore.dispatcher import dispatch_pending
from apps.smartcore.periodic import run_all
from apps.tq.models import TechnicalQuery, TQResponse
from apps.workflow.models import WorkflowDefinition, WorkflowTask

from .conftest import api, cfg, join, make_doc, make_user, results


def u(p, tail=""):
    return f"/api/v1/projects/{p.id}/tqs/{tail}"


@pytest.fixture
def tw6(ew):
    ew.coord = make_user("coord", ew.epc)
    join(ew.p1, ew.coord, ew.epc, "tq_coordinator")
    ew.em = make_user("em1", ew.epc)
    join(ew.p1, ew.em, ew.epc, "engineering_manager")
    return ew


def create(w, user=None, code=201, **over):
    body = {"subject": "Nozzle orientation of V-101", "description": "Drawing and datasheet disagree.", "priority": "high",
            "discipline": str(cfg(w.p1, "Discipline", "PR").id), **over}
    r = api(user or w.eng1).post(u(w.p1), body, format="json")
    assert r.status_code == code, r.json()
    return r.json()


def act(w, user, tq, action, code=200, **body):
    r = api(user).post(u(w.p1, f"{tq['id']}/{action}/"), body, format="json")
    assert r.status_code == code, r.json()
    return r.json()


def test_numbering_and_full_lifecycle_with_history(tw6):
    doc = make_doc(tw6)
    a = create(tw6, related_documents=[doc["id"]])
    b = create(tw6)
    assert a["tq_number"] == "TQ-0001" and b["tq_number"] == "TQ-0002" and a["status"] == "draft"
    assert a["raised_by_company"] == str(tw6.epc.id)                       # defaults to the creator's company
    assert a["related_documents_detail"][0]["id"] == doc["id"]
    assert api(tw6.eng1).post(u(tw6.p1), {"tq_number": "TQ-0001", "subject": "x", "description": "y"}, format="json").status_code == 409
    a = act(tw6, tw6.eng1, a, "submit")
    assert a["status"] == "submitted" and a["response_due_date"] == str(timezone.localdate() + timedelta(days=3))   # high priority = 3 days
    act(tw6, tw6.eng1, a, "assign", code=403, assigned_to_company=str(tw6.owner.id))                  # engineers cannot assign
    a = act(tw6, tw6.coord, a, "assign", assigned_to_company=str(tw6.owner.id), assigned_to_user=str(tw6.admin1.id))
    assert a["status"] == "assigned" and a["assigned_to_user"] == str(tw6.admin1.id)
    act(tw6, tw6.coord, a, "respond", code=400)                                                         # text required
    a = act(tw6, tw6.admin1, a, "start_review")
    a = act(tw6, tw6.admin1, a, "respond", text="Follow the datasheet.")
    assert a["status"] == "answered" and a["answered_date"] == str(timezone.localdate())
    a = act(tw6, tw6.eng1, a, "request_clarification", text="Which revision of the datasheet?")
    assert a["status"] == "clarification_required" and a["answered_date"] is None
    a = act(tw6, tw6.admin1, a, "respond", text="Rev 2.")
    act(tw6, tw6.eng1, a, "close", code=403)
    a = act(tw6, tw6.coord, a, "close")
    assert a["status"] == "closed" and a["closed_date"]
    # closed TQs only change through reopen (reason + audit)
    assert api(tw6.eng1).patch(u(tw6.p1, f"{a['id']}/"), {"subject": "changed"}, format="json").status_code == 409
    act(tw6, tw6.coord, a, "reopen", code=400)
    a = act(tw6, tw6.coord, a, "reopen", reason="Client disagreed")
    assert a["status"] == "under_review"
    assert AuditLog.objects.filter(action="tq.reopened", entity_id=a["id"]).exists()
    kinds = [(r["kind"], r["is_official"]) for r in a["responses"]]
    assert kinds == [("response", True), ("clarification_request", False), ("response", True)]
    with pytest.raises(RuntimeError):
        TQResponse.objects.first().save()                                                          # history is append-only


def test_cancel_rules_and_draft_only_routing_fields(tw6):
    a = create(tw6)
    act(tw6, tw6.eng1, a, "cancel", code=400)                         # reason required
    a = act(tw6, tw6.eng1, a, "cancel", reason="duplicate")           # the author may cancel their own draft
    assert a["status"] == "cancelled"
    b = act(tw6, tw6.eng1, create(tw6), "submit")
    act(tw6, tw6.eng1, b, "cancel", code=403, reason="x")             # after submission only a coordinator
    b = act(tw6, tw6.coord, b, "cancel", reason="not needed")
    act(tw6, tw6.coord, b, "close", code=409)


def test_vendor_isolation_and_vendor_can_answer_assigned_tq(tw6):
    a = act(tw6, tw6.coord, act(tw6, tw6.eng1, create(tw6), "submit"), "assign", assigned_to_company=str(tw6.va.id))
    create(tw6)                                                       # a TQ not related to any vendor
    assert {t["id"] for t in results(api(tw6.uva).get(u(tw6.p1)))} == {a["id"]}
    assert results(api(tw6.uvb).get(u(tw6.p1))) == []
    assert api(tw6.uvb).get(u(tw6.p1, f"{a['id']}/")).status_code == 404
    a = act(tw6, tw6.uva, a, "respond", text="Vendor answer")
    assert a["responses"][0]["responded_by_company_detail"]["company_code"] == "VEN-A"
    assert api(tw6.outsider).get(u(tw6.p1)).status_code == 404       # not a member: project is invisible
    # raising company must be the vendor's own
    r = api(tw6.uva).post(u(tw6.p1), {"subject": "s", "description": "d", "raised_by_company": str(tw6.owner.id)}, format="json")
    assert r.status_code == 403


def test_attachments_upload_download_and_lock(tw6):
    a = create(tw6)
    f = io.BytesIO(b"%PDF-1.4 test")
    f.name = "sketch.pdf"
    r = api(tw6.eng1).post(u(tw6.p1, f"{a['id']}/attachments/"), {"file": f}, format="multipart")
    assert r.status_code == 201, r.json()
    att = r.json()["attachments"][0]
    assert att["original_filename"] == "sketch.pdf"
    r = api(tw6.viewer1).get(u(tw6.p1, f"{a['id']}/attachments/{att['id']}/"))
    assert r.status_code == 200 and b"".join(r.streaming_content) == b"%PDF-1.4 test"
    bad = io.BytesIO(b"MZ")
    bad.name = "x.exe"
    assert api(tw6.eng1).post(u(tw6.p1, f"{a['id']}/attachments/"), {"file": bad}, format="multipart").status_code == 400
    assert api(tw6.em).delete(u(tw6.p1, f"{a['id']}/attachments/{att['id']}/")).status_code == 403   # not the uploader / coordinator
    assert api(tw6.eng1).delete(u(tw6.p1, f"{a['id']}/attachments/{att['id']}/")).status_code == 200


def test_overdue_notifications_dashboard_and_export(tw6):
    a = act(tw6, tw6.eng1, create(tw6), "submit")
    a = act(tw6, tw6.coord, a, "assign", assigned_to_user=str(tw6.em.id), response_due_date=str(timezone.localdate() - timedelta(days=1)))
    dispatch_pending()
    assert Notification.objects.filter(recipient=tw6.em, notification_type="tq.assigned").exists()
    run_all()
    run_all()
    assert Notification.objects.filter(recipient=tw6.em, notification_type="tq.overdue").count() == 1      # notified once
    assert Notification.objects.filter(recipient=tw6.coord, notification_type="tq.overdue").exists()
    assert results(api(tw6.eng1).get(u(tw6.p1) + "?overdue=1"))[0]["is_overdue"] is True
    d = api(tw6.viewer1).get(u(tw6.p1, "dashboard/")).json()
    assert d["overdue"] == 1 and d["open"] == 1 and d["by_status"] == {"assigned": 1}
    assert api(tw6.eng1).get(u(tw6.p1, "export/")).status_code == 403            # engineers have no report.export
    r = api(tw6.admin1).get(u(tw6.p1, "export/"))
    assert r.status_code == 200 and r["Content-Type"].startswith("application/vnd.openxmlformats")


def test_settings_change_default_due(tw6):
    r = api(tw6.admin1).patch(u(tw6.p1, "settings/"), {"response_days": {"high": 10}}, format="json")
    assert r.status_code == 200 and r.json()["response_days"]["high"] == 10
    assert api(tw6.admin1).patch(u(tw6.p1, "settings/"), {"response_days": {"urgent": 1}}, format="json").status_code == 400
    assert api(tw6.eng1).patch(u(tw6.p1, "settings/"), {"response_days": {"high": 1}}, format="json").status_code == 403
    a = act(tw6, tw6.eng1, create(tw6), "submit")
    assert a["response_due_date"] == str(timezone.localdate() + timedelta(days=10))


def test_optional_approval_workflow(tw6):
    d = WorkflowDefinition.objects.get(project=tw6.p1, key="tq_approval")
    assert d.status == "draft"
    assert api(tw6.admin1).post(f"/api/v1/projects/{tw6.p1.id}/workflows/{d.id}/activate/").status_code == 200
    a = act(tw6, tw6.eng1, create(tw6), "submit")
    assert a["workflow"]["status"] == "running"
    task = WorkflowTask.objects.get(instance_id=a["workflow"]["id"], status="open")
    r = api(tw6.em).post(f"/api/v1/projects/{tw6.p1.id}/tasks/{task.id}/complete/", {"decision": "revise_resubmit", "comments": "unclear"},
                         format="json")
    assert r.status_code == 200, r.json()
    tq = TechnicalQuery.objects.get(pk=a["id"])
    assert tq.status == "draft" and tq.review_result == "revise_resubmit"
