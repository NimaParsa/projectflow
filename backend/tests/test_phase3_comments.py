import pytest

from apps.comments.models import Comment, CommentEvent

from .conftest import api, cfg, ids, join, make_doc, make_user, results
from .test_phase3_transmittals import act, new_tr, rev_of, tw3  # noqa: F401  (fixture re-export)


def u(p, tail=""):
    return f"/api/v1/projects/{p.id}/{tail}"


@pytest.fixture
def cw(tw3):  # noqa: F811
    """+ a reviewer from the owner company."""
    tw3.rev = make_user("reviewer", tw3.owner)
    join(tw3.p1, tw3.rev, tw3.owner, "reviewer")
    tw3.doc = make_doc(tw3)
    return tw3


def sheet(w, revision=None, user=None, company=None, **extra):
    r = api(user or w.rev).post(u(w.p1, "comment-sheets/"), {"document_revision": revision or rev_of(w.doc), "reviewer_company": str((company or w.owner).id), **extra},
                                format="json")
    assert r.status_code == 201, r.json()
    return r.json()


def comment(w, s, text="Check nozzle orientation", user=None, **extra):
    r = api(user or w.rev).post(u(w.p1, f"comment-sheets/{s['id']}/comments/"), {"comment_text": text, **extra}, format="json")
    assert r.status_code == 201, r.json()
    return r.json()


def do(w, c, action, user, text=""):
    return api(user).post(u(w.p1, f"comments/{c['id']}/{action}/"), {"text": text}, format="json")


def test_sheet_rounds_and_comment_numbers(cw):
    s1 = sheet(cw)
    assert s1["review_round"] == 1 and s1["sheet_number"].startswith(cw.doc["document_number"] + "-R0-CS01-OWN")
    assert [comment(cw, s1, f"c{i}")["comment_number"] for i in range(3)] == [1, 2, 3]
    assert sheet(cw)["review_round"] == 2                         # next round of the same reviewer
    assert sheet(cw, company=cw.epc, user=cw.admin1)["review_round"] == 1  # another reviewer starts at 1
    detail = api(cw.rev).get(u(cw.p1, f"comment-sheets/{s1['id']}/")).json()
    assert detail["counts"] == {"total": 3, "outstanding": 3} and len(detail["comments"]) == 3


def test_resolution_flow_and_history(cw):
    s = sheet(cw)
    c = comment(cw, s, page_number="3", drawing_reference="N1", priority="high", discipline=str(cfg(cw.p1, "Discipline", "ME").id))
    assert do(cw, c, "close", cw.rev).status_code == 409             # open -> close is not allowed
    assert do(cw, c, "respond", cw.eng1).status_code == 400          # response text required
    r = do(cw, c, "respond", cw.eng1, "Orientation revised in rev 1")
    assert r.json()["resolution_status"] == "answered" and r.json()["responded_by"]["id"] == str(cw.eng1.id)
    assert do(cw, c, "reject", cw.rev).status_code == 400            # reason required
    assert do(cw, c, "resolve", cw.rev).json()["resolution_status"] == "resolved"
    assert do(cw, c, "reopen", cw.rev).status_code == 400            # reason required
    assert do(cw, c, "reopen", cw.rev, "Not reflected in drawing").json()["resolution_status"] == "open"
    do(cw, c, "respond", cw.eng1, "Now fixed")
    do(cw, c, "resolve", cw.rev)
    assert do(cw, c, "close", cw.rev).json()["resolution_status"] == "closed"
    history = api(cw.rev).get(u(cw.p1, f"comments/{c['id']}/history/")).json()
    assert [h["action"] for h in history] == ["created", "respond", "resolve", "reopen", "respond", "resolve", "close"]
    assert history[3]["text"] == "Not reflected in drawing"


def test_permissions_on_comment_actions(cw):
    s = sheet(cw)
    c = comment(cw, s)
    assert do(cw, c, "respond", cw.viewer1, "x").status_code == 403
    assert do(cw, c, "resolve", cw.eng1).status_code == 403          # engineers reply, they do not resolve
    assert api(cw.viewer1).post(u(cw.p1, "comment-sheets/"), {"document_revision": rev_of(cw.doc), "reviewer_company": str(cw.owner.id)},
                                format="json").status_code == 403
    assert api(cw.admin2).get(u(cw.p1, f"comment-sheets/{s['id']}/")).status_code == 404


def test_only_the_author_edits_and_only_before_an_answer(cw):
    s = sheet(cw)
    c = comment(cw, s, "Typo in title")
    other = make_user("rev2", cw.owner)
    join(cw.p1, other, cw.owner, "reviewer")
    assert api(other).patch(u(cw.p1, f"comments/{c['id']}/"), {"comment_text": "x"}, format="json").status_code == 403
    r = api(cw.rev).patch(u(cw.p1, f"comments/{c['id']}/"), {"comment_text": "Typo in title block"}, format="json")
    assert r.status_code == 200 and r.json()["comment_text"] == "Typo in title block"
    do(cw, c, "respond", cw.eng1, "Fixed")
    assert api(cw.rev).patch(u(cw.p1, f"comments/{c['id']}/"), {"comment_text": "y"}, format="json").status_code == 409
    assert list(CommentEvent.objects.filter(comment_id=c["id"]).values_list("action", flat=True)) == ["created", "edited", "respond"]


def test_sheet_close_requires_no_outstanding_comments(cw):
    s = sheet(cw)
    c = comment(cw, s)
    r = api(cw.rev).post(u(cw.p1, f"comment-sheets/{s['id']}/close/"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "SHEET_HAS_OPEN_COMMENTS"
    do(cw, c, "reject", cw.rev, "Not applicable")
    assert api(cw.rev).post(u(cw.p1, f"comment-sheets/{s['id']}/close/")).json()["status"] == "closed"
    assert api(cw.rev).post(u(cw.p1, f"comment-sheets/{s['id']}/comments/"), {"comment_text": "late"}, format="json").status_code == 409
    assert do(cw, c, "close", cw.rev).status_code == 409             # sheet is closed
    assert api(cw.rev).post(u(cw.p1, f"comment-sheets/{s['id']}/reopen/"), {"text": ""}, format="json").status_code == 400
    assert api(cw.rev).post(u(cw.p1, f"comment-sheets/{s['id']}/reopen/"), {"text": "More comments"}, format="json").json()["status"] == "open"


def test_carry_outstanding_comments_to_the_next_revision(cw):
    s = sheet(cw)
    keep = comment(cw, s, "Open point")
    answered = comment(cw, s, "Answered point")
    done = comment(cw, s, "Done point")
    do(cw, answered, "respond", cw.eng1, "See calc")
    do(cw, done, "resolve", cw.rev)
    a = api(cw.admin1)
    a.post(u(cw.p1, f"revisions/{rev_of(cw.doc)}/close/"))
    rev1 = a.post(u(cw.p1, f"documents/{cw.doc['id']}/revisions/"), {}, format="json").json()
    other_doc = make_doc(cw)
    assert api(cw.rev).post(u(cw.p1, f"comment-sheets/{s['id']}/carry-forward/"), {"target_revision": rev_of(other_doc)}, format="json").status_code == 400
    r = api(cw.rev).post(u(cw.p1, f"comment-sheets/{s['id']}/carry-forward/"), {"target_revision": rev1["id"]}, format="json")
    assert r.status_code == 201
    new = r.json()
    assert new["document"]["revision_code"] == "1" and [c["comment_text"] for c in new["comments"]] == ["Open point", "Answered point"]
    assert new["comments"][1]["response_text"] == "See calc" and new["comments"][0]["carried_from"] == keep["id"]
    again = api(cw.rev).post(u(cw.p1, f"comment-sheets/{s['id']}/carry-forward/"), {"target_revision": rev1["id"]}, format="json")
    assert again.status_code == 409
    # originals stay as they were, the old sheet can now be closed, and the outstanding register shows only the copies
    assert Comment.objects.get(pk=keep["id"]).resolution_status == "open"
    assert api(cw.rev).post(u(cw.p1, f"comment-sheets/{s['id']}/close/")).json()["status"] == "closed"
    outstanding = results(api(cw.rev).get(u(cw.p1, "comments/"), {"outstanding": "true"}))
    assert {c["id"] for c in outstanding} == {c["id"] for c in new["comments"]}


def test_sheet_linked_to_transmittal(cw):
    t = new_tr(cw, items=[rev_of(cw.doc)])
    r = api(cw.rev).post(u(cw.p1, "comment-sheets/"), {"document_revision": rev_of(cw.doc), "reviewer_company": str(cw.owner.id), "transmittal": t["id"]},
                         format="json")
    assert r.status_code == 409  # draft transmittal
    act(cw, t, "send")
    s = sheet(cw, transmittal=t["id"])
    assert s["transmittal"]["number"] == "TR-001"
    other = make_doc(cw)
    r = api(cw.rev).post(u(cw.p1, "comment-sheets/"), {"document_revision": rev_of(other), "reviewer_company": str(cw.owner.id), "transmittal": t["id"]},
                         format="json")
    assert r.status_code == 400
    detail = api(cw.dc).get(u(cw.p1, f"transmittals/{t['id']}/")).json()
    assert [x["id"] for x in detail["comment_sheets"]] == [s["id"]]


def test_vendor_rules(cw):
    va_doc = make_doc(cw, user=cw.uva, originator_company=str(cw.va.id), responsible_company=str(cw.va.id))
    s = sheet(cw, revision=rev_of(va_doc))
    c = comment(cw, s)
    epc_sheet = sheet(cw)
    # VEN-A sees and answers comments on its own documents only, and cannot resolve or write comments as the client
    assert ids(api(cw.uva).get(u(cw.p1, "comment-sheets/"))) == {s["id"]}
    assert ids(api(cw.uvb).get(u(cw.p1, "comment-sheets/"))) == set()
    assert do(cw, c, "respond", cw.uva, "Will update").status_code == 200
    assert do(cw, c, "resolve", cw.uva).status_code == 403
    assert api(cw.uva).get(u(cw.p1, f"comment-sheets/{epc_sheet['id']}/")).status_code == 404


def test_register_filters_and_exports(cw):
    s = sheet(cw)
    comment(cw, s, "Pump datasheet", priority="critical")
    comment(cw, s, "Minor", priority="low")
    c = api(cw.rev)
    assert len(results(c.get(u(cw.p1, "comments/"), {"priority": "critical"}))) == 1
    assert len(results(c.get(u(cw.p1, "comments/"), {"search": "pump"}))) == 1
    assert len(results(c.get(u(cw.p1, "comments/"), {"sheet__document_revision__document": cw.doc["id"]}))) == 2
    r = api(cw.admin1).get(u(cw.p1, f"comment-sheets/{s['id']}/export/"))
    assert r.status_code == 200 and r["Content-Type"].startswith("application/vnd.openxmlformats")
    assert api(cw.admin1).get(u(cw.p1, "comments/export/")).status_code == 200
    assert api(cw.rev).get(u(cw.p1, "comments/export/")).status_code == 403  # reviewers have no report.export
