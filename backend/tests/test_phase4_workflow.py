"""Phase 4: workflow engine, tasks, SLA, outbox/events and notifications."""
import copy
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.engineering.models import DocumentRevision, DocumentStatus
from apps.notifications.models import Notification, NotificationPreference
from apps.smartcore.dispatcher import consumer, dispatch_pending
from apps.smartcore.events import publish
from apps.smartcore.models import ConsumerReceipt, OutboxEvent
from apps.workflow import services as wf
from apps.workflow.defaults import DOCUMENT_REVIEW
from apps.workflow.models import WorkflowActionLog, WorkflowDefinition, WorkflowInstance, WorkflowTask

from .conftest import api, join, make_company, make_doc, make_user, results


def u(p, tail=""):
    return f"/api/v1/projects/{p.id}/{tail}"


@pytest.fixture
def ww(ew):
    ew.lead = make_user("lead1", ew.epc)
    join(ew.p1, ew.lead, ew.epc, "discipline_lead")
    ew.pm = make_user("pm1", ew.epc)
    join(ew.p1, ew.pm, ew.epc, "project_manager")
    ew.rev_a = make_user("reva", ew.owner)
    join(ew.p1, ew.rev_a, ew.owner, "reviewer")
    ew.rev_b = make_user("revb", ew.owner)
    join(ew.p1, ew.rev_b, ew.owner, "reviewer")
    return ew


def definition(w, key="document_review"):
    return WorkflowDefinition.objects.get(project=w.p1, key=key, status__in=["draft", "active"])


def activate(w, key="document_review"):
    d = definition(w, key)
    r = api(w.admin1).post(u(w.p1, f"workflows/{d.id}/activate/"))
    assert r.status_code == 200, r.json()
    return d


def custom(w, body, key="custom", **extra):
    r = api(w.admin1).post(u(w.p1, "workflows/"), {"key": key, "name": key, "definition": body, **extra}, format="json")
    assert r.status_code == 201, r.json()
    r = api(w.admin1).post(u(w.p1, f"workflows/{r.json()['id']}/activate/"))
    assert r.status_code == 200, r.json()
    return WorkflowDefinition.objects.get(pk=r.json()["id"])


def submit(w, user=None, **doc_over):
    doc = make_doc(w, **doc_over)
    rid = doc["current_revision"]["id"]
    r = api(user or w.eng1).post(u(w.p1, f"revisions/{rid}/submit/"))
    assert r.status_code == 200, r.json()
    return DocumentRevision.objects.get(pk=rid)


def complete(w, user, task, decision, code=200):
    r = api(user).post(u(w.p1, f"tasks/{task.id}/complete/"), {"decision": decision, "comments": "ok"}, format="json")
    assert r.status_code == code, r.json()
    return r


def open_tasks(inst):
    return list(WorkflowTask.objects.filter(instance=inst, status="open"))


# ------------------------------------------------------------------ definitions
def test_templates_are_seeded_as_drafts_and_activation_is_validated(ww):
    d = definition(ww)
    assert d.status == "draft" and WorkflowDefinition.objects.filter(project=ww.p1, key="mr_approval").exists()
    # drafts never start automatically
    rev = submit(ww)
    assert not WorkflowInstance.objects.filter(entity_id=rev.id).exists()
    # only workflow.configure may change definitions
    assert api(ww.eng1).post(u(ww.p1, f"workflows/{d.id}/activate/")).status_code == 403
    bad = copy.deepcopy(DOCUMENT_REVIEW)
    bad["steps"][0]["assignees"] = [{"role": "no_such_role"}]
    bad["steps"][0]["transitions"] = [{"on": ["approved"], "to": "nowhere"}]
    r = api(ww.admin1).post(u(ww.p1, "workflows/validate/"), {"definition": bad}, format="json")
    assert r.json()["valid"] is False and len(r.json()["errors"]) == 2
    r = api(ww.admin1).post(u(ww.p1, "workflows/"), {"key": "bad", "name": "Bad", "definition": {"steps": []}}, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_WORKFLOW"
    activate(ww)
    d.refresh_from_db()
    assert d.status == "active"
    # active versions are frozen
    r = api(ww.admin1).patch(u(ww.p1, f"workflows/{d.id}/"), {"name": "x"}, format="json")
    assert r.status_code == 409


def test_versioning_keeps_running_instances_on_their_version(ww):
    d1 = activate(ww)
    rev = submit(ww)
    inst = WorkflowInstance.objects.get(entity_id=rev.id)
    r = api(ww.admin1).post(u(ww.p1, f"workflows/{d1.id}/new-version/"))
    assert r.status_code == 201 and r.json()["version"] == 2
    body = copy.deepcopy(DOCUMENT_REVIEW)
    body["steps"][0]["name"] = "Lead check"
    assert api(ww.admin1).patch(u(ww.p1, f"workflows/{r.json()['id']}/"), {"definition": body}, format="json").status_code == 200
    assert api(ww.admin1).post(u(ww.p1, f"workflows/{r.json()['id']}/activate/")).status_code == 200
    d1.refresh_from_db()
    assert d1.status == "retired"
    inst.refresh_from_db()
    assert inst.definition_id == d1.id and open_tasks(inst)[0].step_name == "Internal review"
    rev2 = submit(ww)
    assert WorkflowInstance.objects.get(entity_id=rev2.id).definition.version == 2


def test_overlapping_auto_start_definitions_are_rejected(ww):
    activate(ww)
    r = api(ww.admin1).post(u(ww.p1, "workflows/"), {"key": "other", "name": "Other", "definition": DOCUMENT_REVIEW}, format="json")
    r = api(ww.admin1).post(u(ww.p1, f"workflows/{r.json()['id']}/activate/"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "WORKFLOW_OVERLAP"


# ------------------------------------------------------------------ the standard review
def test_document_review_end_to_end(ww):
    activate(ww)
    rev = submit(ww)
    inst = WorkflowInstance.objects.get(entity_id=rev.id)
    [t1] = open_tasks(inst)
    dispatch_pending()
    assert t1.step_id == "internal_review" and t1.assigned_role.code == "discipline_lead" and t1.due_date is not None
    # the lead sees it in "my tasks" (with a link to the document); the engineer does not and cannot complete it
    mine = api(ww.lead).get("/api/v1/tasks/my/").json()
    assert [x["id"] for x in mine] == [str(t1.id)] and mine[0]["can_act"] and mine[0]["instance"]["link"].startswith("/mdr/")
    assert api(ww.eng1).get("/api/v1/tasks/my/").json() == []
    complete(ww, ww.eng1, t1, "approved", 403)
    complete(ww, ww.lead, t1, "no_objection", 400)          # not an allowed result of this step
    complete(ww, ww.lead, t1, "approved")
    # client review: one task per company with project role owner (no PMC in this project)
    tasks = open_tasks(inst)
    assert [(t.step_id, t.assigned_company_id) for t in tasks] == [("client_review", ww.owner.id)]
    complete(ww, ww.rev_a, tasks[0], "approved_with_comments")
    inst.refresh_from_db()
    rev.refresh_from_db()
    assert inst.status == "completed" and inst.outcome == "approved_with_comments" and rev.review_result == "approved_with_comments"
    actions = list(WorkflowActionLog.objects.filter(instance=inst).values_list("action", flat=True))
    assert actions[0] == "started" and actions[-1] == "completed" and actions.count("task_completed") == 2
    # instance detail for the document page
    r = api(ww.eng1).get(u(ww.p1, f"workflow-instances/?entity_type=document_revision&entity_id={rev.id}"))
    assert results(r)[0]["outcome"] == "approved_with_comments"
    d = api(ww.eng1).get(u(ww.p1, f"workflow-instances/{inst.id}/")).json()
    assert [s["state"] for s in d["steps"]] == ["done", "done"] and len(d["tasks"]) == 2
    # the submitter is notified of the result after the outbox runs
    dispatch_pending()
    assert Notification.objects.filter(recipient=ww.eng1, notification_type="workflow.completed").exists()
    assert Notification.objects.filter(recipient=ww.lead, notification_type="workflow.task.assigned").exists()


def test_rejection_at_internal_review_ends_the_workflow(ww):
    activate(ww)
    rev = submit(ww)
    inst = WorkflowInstance.objects.get(entity_id=rev.id)
    complete(ww, ww.lead, open_tasks(inst)[0], "revise_resubmit")
    inst.refresh_from_db()
    assert inst.status == "completed" and inst.outcome == "revise_resubmit"


def test_parallel_review_all_takes_the_worst_result_and_any_cancels_siblings(ww):
    body = {"initial_step": "r", "steps": [{"id": "r", "name": "Review", "assignees": [{"user": "reva"}, {"user": "revb"}], "mode": "all"}]}
    custom(ww, body)
    inst = WorkflowInstance.objects.get(entity_id=submit(ww).id)
    a, b = sorted(open_tasks(inst), key=lambda t: t.assigned_user.username)
    complete(ww, ww.rev_a, a, "approved")
    inst.refresh_from_db()
    assert inst.status == "running"                          # waiting for the second reviewer
    complete(ww, ww.rev_b, b, "rejected")
    inst.refresh_from_db()
    assert inst.outcome == "rejected"
    # mode any: the first decision wins
    d = WorkflowDefinition.objects.get(project=ww.p1, key="custom")
    body["steps"][0]["mode"] = "any"
    r = api(ww.admin1).post(u(ww.p1, f"workflows/{d.id}/new-version/")).json()
    api(ww.admin1).patch(u(ww.p1, f"workflows/{r['id']}/"), {"definition": body}, format="json")
    api(ww.admin1).post(u(ww.p1, f"workflows/{r['id']}/activate/"))
    inst = WorkflowInstance.objects.get(entity_id=submit(ww).id)
    a, b = sorted(open_tasks(inst), key=lambda t: t.assigned_user.username)
    complete(ww, ww.rev_b, b, "approved")
    a.refresh_from_db()
    inst.refresh_from_db()
    assert a.status == "cancelled" and inst.outcome == "approved"


def test_conditions_skip_and_status_mapping(ww):
    body = {
        "initial_step": "route",
        "steps": [
            {"id": "route", "type": "condition", "branches": [{"when": {"field": "document_priority", "op": "eq", "value": "critical"}, "to": "pm"}],
             "default": "lead"},
            {"id": "pm", "name": "PM approval", "type": "approval", "assignees": [{"role": "project_manager"}], "transitions": [{"on": "*", "to": "lead"}]},
            {"id": "lead", "name": "Lead review", "assignees": [{"role": "discipline_lead"}],
             "skip_if": {"field": "revision_type", "op": "eq", "value": "preliminary"},
             "transitions": [{"on": ["skipped"], "to": "@end", "outcome": "reviewed"}, {"on": "*", "to": "@end"}]},
        ],
        "status_on_result": {"approved": "IFA", "reviewed": "IFA"},
    }
    custom(ww, body)
    rev = submit(ww, document_priority="critical")
    inst = WorkflowInstance.objects.get(entity_id=rev.id)
    assert [t.step_id for t in open_tasks(inst)] == ["pm"]
    complete(ww, ww.pm, open_tasks(inst)[0], "approved")
    assert [t.step_id for t in open_tasks(inst)] == ["lead"]
    complete(ww, ww.lead, open_tasks(inst)[0], "approved")
    rev.refresh_from_db()
    assert rev.issue_status.code == "IFA" and rev.review_status.code == "IFA" and rev.document.current_status.code == "IFA"
    assert rev.status_history.last().reason.startswith("Workflow custom v1")
    # skip_if: a preliminary revision of a normal-priority document skips the lead review entirely
    doc = make_doc(ww)
    rid = doc["current_revision"]["id"]
    api(ww.admin1).patch(u(ww.p1, f"revisions/{rid}/"), {"revision_type": "preliminary"}, format="json")
    api(ww.eng1).post(u(ww.p1, f"revisions/{rid}/submit/"))
    inst = WorkflowInstance.objects.get(entity_id=rid)
    assert inst.status == "completed" and inst.outcome == "reviewed"


def test_requires_workflow_status_cannot_be_set_manually(ww):
    afc = DocumentStatus.objects.get(project=ww.p1, code="IFA")
    afc.requires_workflow = True
    afc.save()
    doc = make_doc(ww)
    r = api(ww.admin1).post(u(ww.p1, f"revisions/{doc['current_revision']['id']}/change-status/"), {"status": str(afc.id)}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "WORKFLOW_REQUIRED"


def test_reassign_cancel_and_close_revision(ww):
    activate(ww)
    rev = submit(ww)
    inst = WorkflowInstance.objects.get(entity_id=rev.id)
    t = open_tasks(inst)[0]
    assert api(ww.lead).post(u(ww.p1, f"tasks/{t.id}/reassign/"), {"user": str(ww.pm.id)}, format="json").status_code == 403
    r = api(ww.admin1).post(u(ww.p1, f"tasks/{t.id}/reassign/"), {"user": str(ww.pm.id), "reason": "lead on leave"}, format="json")
    assert r.status_code == 200 and r.json()["assigned_user"]["username"] == "pm1"
    complete(ww, ww.lead, t, "approved", 403)
    # outsiders cannot be assigned
    r = api(ww.admin1).post(u(ww.p1, f"tasks/{t.id}/reassign/"), {"user": str(ww.outsider.id)}, format="json")
    assert r.status_code == 400
    # closing the revision cancels the running workflow
    assert api(ww.admin1).post(u(ww.p1, f"revisions/{rev.id}/close/")).status_code == 200
    inst.refresh_from_db()
    t.refresh_from_db()
    assert inst.status == "cancelled" and t.status == "cancelled"
    # manual start on a closed revision is refused; a running workflow cannot be started twice
    r = api(ww.admin1).post(u(ww.p1, "workflow-instances/"), {"entity_type": "document_revision", "entity_id": str(rev.id)}, format="json")
    assert r.status_code == 409
    rev2 = submit(ww)
    r = api(ww.admin1).post(u(ww.p1, "workflow-instances/"), {"entity_type": "document_revision", "entity_id": str(rev2.id)}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "WORKFLOW_RUNNING"
    inst2 = WorkflowInstance.objects.get(entity_id=rev2.id)
    r = api(ww.admin1).post(u(ww.p1, f"workflow-instances/{inst2.id}/cancel/"), {"reason": "wrong file"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"


def test_task_visibility_is_isolated(ww):
    activate(ww)
    submit(ww)
    assert len(results(api(ww.admin1).get(u(ww.p1, "tasks/")))) == 1          # workflow.assign sees all
    assert results(api(ww.viewer1).get(u(ww.p1, "tasks/"))) == []
    assert len(results(api(ww.lead).get(u(ww.p1, "tasks/?mine=1")))) == 1
    assert api(ww.admin2).get(u(ww.p1, "tasks/")).status_code == 404       # other project's admin
    assert api(ww.viewer1).get(u(ww.p1, "workflow-instances/")).status_code == 403


# ------------------------------------------------------------------ SLA
def test_sla_reminder_overdue_and_escalation(ww):
    activate(ww)
    inst = WorkflowInstance.objects.get(entity_id=submit(ww).id)
    t = open_tasks(inst)[0]                                  # due in 3 days, reminder 1 day before, escalate 2 days after due
    dispatch_pending()
    now = timezone.now()
    assert wf.sla_sweep(now) == {"reminders": 0, "overdue": 0, "escalated": 0}
    assert wf.sla_sweep(now + timedelta(days=2, hours=1))["reminders"] == 1
    assert wf.sla_sweep(now + timedelta(days=2, hours=2))["reminders"] == 0   # once only
    assert wf.sla_sweep(now + timedelta(days=3, hours=1))["overdue"] == 1
    assert wf.sla_sweep(now + timedelta(days=5, hours=1))["escalated"] == 1
    dispatch_pending()
    kinds = set(Notification.objects.filter(recipient=ww.lead).values_list("notification_type", flat=True))
    assert kinds == {"workflow.task.assigned", "workflow.task.reminder", "workflow.task.overdue"}
    assert Notification.objects.filter(recipient=ww.pm, notification_type="workflow.task.escalated").exists()
    r = api(ww.admin1).get(u(ww.p1, "tasks/?overdue=1"))
    assert len(results(r)) == 0                                # real clock: not overdue yet
    WorkflowTask.objects.filter(pk=t.pk).update(due_date=now - timedelta(hours=1))
    assert results(api(ww.admin1).get(u(ww.p1, "tasks/?overdue=1")))[0]["is_overdue"] is True
    assert api(ww.lead).get("/api/v1/tasks/my/count/").json() == {"open": 1, "overdue": 1}


# ------------------------------------------------------------------ outbox
def test_outbox_retry_dead_letter_and_idempotency(ww, settings):
    settings.OUTBOX_MAX_RETRIES = 2
    calls = []

    @consumer("test.flaky", name="tests.flaky")
    def flaky(ev):
        calls.append(ev.id)
        raise RuntimeError("boom")

    @consumer("test.flaky", name="tests.ok")
    def ok(ev):
        calls.append("ok")

    ev = publish("test.flaky", project=ww.p1, aggregate_type="x", payload={})
    dispatch_pending()
    ev.refresh_from_db()
    assert ev.status == "failed" and ev.retry_count == 1 and "boom" in ev.last_error
    OutboxEvent.objects.filter(pk=ev.pk).update(available_at=timezone.now())
    dispatch_pending()
    ev.refresh_from_db()
    assert ev.status == "dead" and calls.count("ok") == 1      # the successful consumer is not repeated on retry
    assert ConsumerReceipt.objects.filter(event=ev).count() == 1
    r = api(ww.admin1).get(u(ww.p1, "events/?status=dead"))
    assert [x["id"] for x in results(r)] == [str(ev.id)]
    assert api(ww.eng1).get(u(ww.p1, "events/")).status_code == 403


def test_duplicate_dispatch_never_duplicates_notifications(ww):
    activate(ww)
    submit(ww)
    dispatch_pending()
    n = Notification.objects.count()
    OutboxEvent.objects.update(status="pending")                # simulate redelivery
    dispatch_pending()
    assert Notification.objects.count() == n and n > 0


# ------------------------------------------------------------------ notifications
def test_notifications_api_mute_and_permission_awareness(ww):
    activate(ww)
    submit(ww)
    dispatch_pending()
    c = api(ww.lead)
    assert c.get("/api/v1/notifications/unread-count/").json() == {"unread": 1}
    n = results(c.get("/api/v1/notifications/"))[0]
    assert n["title"].startswith("کار جدید") and n["link"].startswith("/mdr/")   # Persian is the default language
    assert c.post(f"/api/v1/notifications/{n['id']}/read/").json()["is_read"] is True
    assert api(ww.eng1).post(f"/api/v1/notifications/{n['id']}/read/").status_code == 404
    # muting a type
    assert c.patch("/api/v1/notifications/preferences/", {"muted_types": ["workflow.task.assigned"]}, format="json").status_code == 200
    submit(ww)
    dispatch_pending()
    assert c.get("/api/v1/notifications/unread-count/").json() == {"unread": 0}
    assert NotificationPreference.objects.get(user=ww.lead).muted_types == ["workflow.task.assigned"]
    # a user who lost project access gets nothing
    from apps.notifications.services import notify
    assert notify([ww.uva, ww.outsider], "mr.created", project=ww.p2, params={}) == []


def test_transmittal_and_comment_events_notify_the_other_side(ww):
    from apps.transmittals.models import TransmittalPurpose
    dc = make_user("dc", ww.epc)
    join(ww.p1, dc, ww.epc, "document_controller")
    doc = make_doc(ww)
    rid = doc["current_revision"]["id"]
    api(ww.eng1).post(u(ww.p1, f"revisions/{rid}/submit/"))
    purpose = TransmittalPurpose.objects.get(project=ww.p1, code="FR")
    c = api(dc)
    t = c.post(u(ww.p1, "transmittals/"), {"sender_company": str(ww.epc.id), "recipient_company": str(ww.owner.id), "purpose": str(purpose.id),
                                            "subject": "Issue"}, format="json").json()
    c.post(u(ww.p1, f"transmittals/{t['id']}/items/"), {"items": [{"document_revision": rid}]}, format="json")
    assert c.post(u(ww.p1, f"transmittals/{t['id']}/send/")).status_code == 200
    dispatch_pending()
    assert Notification.objects.filter(recipient=ww.admin1, notification_type="transmittal.sent").exists()   # owner side, transmittal.receive
    # a comment by the owner notifies the responsible company (EPC) users who can reply
    sheet = api(ww.admin1).post(u(ww.p1, "comment-sheets/"), {"document_revision": rid, "reviewer_company": str(ww.owner.id)}, format="json").json()
    r = api(ww.admin1).post(u(ww.p1, f"comment-sheets/{sheet['id']}/comments/"), {"comment_text": "Check line sizes"}, format="json")
    assert r.status_code == 201, r.json()
    dispatch_pending()
    assert Notification.objects.filter(recipient=ww.eng1, notification_type="comment.created").exists()
    api(ww.eng1).post(u(ww.p1, f"comments/{r.json()['id']}/respond/"), {"text": "Done"}, format="json")
    dispatch_pending()
    assert Notification.objects.filter(recipient=ww.admin1, notification_type="comment.responded").exists()


def test_any_discipline_may_use_any_document_type(ww):
    """Requested by the user: e.g. a safety P&ID (discipline SF, type PID) - the type's discipline is only a default."""
    from .conftest import cfg
    doc = make_doc(ww, discipline=str(cfg(ww.p1, "Discipline", "HS").id))        # PID is defined under PR
    assert doc["document_type"] and doc["discipline"]
