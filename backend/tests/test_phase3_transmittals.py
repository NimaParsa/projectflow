import datetime
import io

import pytest

from apps.audit.models import AuditLog
from apps.engineering.models import Document
from apps.transmittals.models import Transmittal, TransmittalPurpose

from .conftest import api, cfg, ids, join, make_doc, make_user, results

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def u(p, tail=""):
    return f"/api/v1/projects/{p.id}/{tail}"


@pytest.fixture
def tw3(ew):
    """Engineering world + an EPC document controller who issues transmittals."""
    ew.dc = make_user("dc", ew.epc, first_name="Nima", last_name="Parsa", phone="+98912")
    join(ew.p1, ew.dc, ew.epc, "document_controller")
    ew.purpose = TransmittalPurpose.objects.get(project=ew.p1, code="FR")
    return ew


def header(w, **over):
    return {"sender_company": str(w.epc.id), "recipient_company": str(w.owner.id), "purpose": str(w.purpose.id), "subject": "First issue of design criteria", **over}


def new_tr(w, user=None, items=(), **over):
    c = api(user or w.dc)
    r = c.post(u(w.p1, "transmittals/"), header(w, **over), format="json")
    assert r.status_code == 201, r.json()
    t = r.json()
    if items:
        r = c.post(u(w.p1, f"transmittals/{t['id']}/items/"), {"items": [{"document_revision": rid} for rid in items]}, format="json")
        assert r.status_code == 201, r.json()
        t = r.json()
    return t


def rev_of(doc):
    return doc["current_revision"]["id"]


def act(w, t, action, user=None, **body):
    return api(user or w.dc).post(u(w.p1, f"transmittals/{t['id']}/{action}/"), body, format="json")


# ================================================================== numbering & lifecycle
def test_outgoing_transmittal_is_numbered_when_sent_like_the_sample(tw3):
    d1, d2 = make_doc(tw3), make_doc(tw3)
    t = new_tr(tw3, items=[rev_of(d1), rev_of(d2)])
    assert t["transmittal_number"] == "" and t["status"] == "draft" and t["item_count"] == 2
    assert t["sender_user"]["id"] == str(tw3.dc.id)  # defaults to the creator when they belong to the sender company
    preview = api(tw3.dc).get(u(tw3.p1, "transmittals/next-number/")).json()
    assert preview["number"] == "TR-001"
    sent = act(tw3, t, "send").json()
    assert sent["status"] == "sent" and sent["transmittal_number"] == "TR-001" and sent["issue_date"] == datetime.date.today().isoformat()
    assert all(i["response_due_date"] == (datetime.date.today() + datetime.timedelta(days=14)).isoformat() for i in sent["items"])
    second = new_tr(tw3, items=[rev_of(d1)])
    assert act(tw3, second, "send").json()["transmittal_number"] == "TR-002"


def test_drafts_are_unnumbered_and_can_be_deleted_only_while_draft(tw3):
    d = make_doc(tw3)
    a, b = new_tr(tw3, items=[rev_of(d)]), new_tr(tw3)  # two unnumbered drafts do not collide
    assert api(tw3.dc).delete(u(tw3.p1, f"transmittals/{b['id']}/")).status_code == 204
    act(tw3, a, "send")
    r = api(tw3.dc).delete(u(tw3.p1, f"transmittals/{a['id']}/"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "TRANSMITTAL_NOT_DELETABLE"
    assert ids(api(tw3.dc).get(u(tw3.p1, "transmittals/"))) == {a["id"]}


def test_sent_transmittal_is_frozen(tw3):
    d = make_doc(tw3, title="Original title")
    t = new_tr(tw3, items=[rev_of(d)])
    item_id = t["items"][0]["id"]
    act(tw3, t, "send")
    c = api(tw3.dc)
    assert c.patch(u(tw3.p1, f"transmittals/{t['id']}/"), {"subject": "changed"}, format="json").status_code == 409
    assert c.post(u(tw3.p1, f"transmittals/{t['id']}/items/"), {"items": [{"document_revision": rev_of(make_doc(tw3))}]}, format="json").status_code == 409
    assert c.delete(u(tw3.p1, f"transmittals/{t['id']}/items/{item_id}/")).status_code == 409
    api(tw3.admin1).patch(u(tw3.p1, f"documents/{d['id']}/"), {"title": "Renamed later"}, format="json")
    snap = Transmittal.objects.get(pk=t["id"]).snapshot
    assert snap["items"][0]["title"] == "Original title" and snap["transmittal_number"] == "TR-001"


def test_item_rules(tw3):
    d = make_doc(tw3)
    t = new_tr(tw3, items=[rev_of(d)])
    c = api(tw3.dc)
    dup = c.post(u(tw3.p1, f"transmittals/{t['id']}/items/"), {"items": [{"document_revision": rev_of(d)}]}, format="json")
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "DUPLICATE_ITEM"
    other = make_doc(tw3, project=tw3.p2, user=tw3.admin2)
    assert c.post(u(tw3.p1, f"transmittals/{t['id']}/items/"), {"items": [{"document_revision": rev_of(other)}]}, format="json").status_code == 404
    empty = new_tr(tw3)
    r = act(tw3, empty, "send")
    assert r.status_code == 409 and r.json()["error"]["code"] == "TRANSMITTAL_EMPTY"


def test_require_submitted_revision_setting(tw3):
    d = make_doc(tw3)
    api(tw3.admin1).patch(u(tw3.p1, "transmittals/settings/"), {"require_submitted_revision": True}, format="json")
    t = new_tr(tw3)
    r = api(tw3.dc).post(u(tw3.p1, f"transmittals/{t['id']}/items/"), {"items": [{"document_revision": rev_of(d)}]}, format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "REVISION_NOT_SUBMITTED"
    api(tw3.admin1).post(u(tw3.p1, f"revisions/{rev_of(d)}/submit/"))
    assert api(tw3.dc).post(u(tw3.p1, f"transmittals/{t['id']}/items/"), {"items": [{"document_revision": rev_of(d)}]}, format="json").status_code == 201
    for bad in ({"nope": 1}, {"default_response_days": -1}, {"require_submitted_revision": "yes"}):
        assert api(tw3.admin1).patch(u(tw3.p1, "transmittals/settings/"), bad, format="json").status_code == 400


def test_full_lifecycle_acknowledge_respond_close(tw3):
    t = new_tr(tw3, items=[rev_of(make_doc(tw3))])
    assert act(tw3, t, "acknowledge", tw3.admin1).status_code == 409  # not sent yet
    assert act(tw3, t, "ready").json()["status"] == "ready"
    assert act(tw3, t, "to-draft").json()["status"] == "draft"
    act(tw3, t, "send")
    assert act(tw3, t, "close").status_code == 409  # must be received first
    r = act(tw3, t, "acknowledge", tw3.admin1, note="Received hard copy")
    assert r.json()["status"] == "received" and r.json()["received_by"]["id"] == str(tw3.admin1.id)
    item = r.json()["items"][0]
    r = api(tw3.admin1).post(u(tw3.p1, f"transmittals/{t['id']}/items/{item['id']}/response/"), {"response_code": "B", "response_note": "Comments"}, format="json")
    assert r.json()["items"][0]["response_code"] == "B"
    assert act(tw3, t, "close").json()["status"] == "closed"
    assert act(tw3, t, "cancel", reason="x").status_code == 409
    actions = set(AuditLog.objects.filter(entity_id=t["id"]).values_list("action", flat=True))
    assert {"transmittal.created", "transmittal.items.added", "transmittal.sent", "transmittal.received", "transmittal.closed"} <= actions


def test_cancelling_a_sent_transmittal_needs_reason_and_close_permission(tw3):
    t = new_tr(tw3, items=[rev_of(make_doc(tw3))])
    act(tw3, t, "send")
    assert act(tw3, t, "cancel").status_code == 400  # reason required
    vendor_t = new_tr(tw3, user=tw3.uva, sender_company=str(tw3.va.id), recipient_company=str(tw3.epc.id))
    assert act(tw3, vendor_t, "cancel", tw3.uva).json()["status"] == "cancelled"  # drafts: no reason needed
    r = act(tw3, t, "cancel", reason="Wrong revision")
    assert r.json()["status"] == "cancelled" and r.json()["cancel_reason"] == "Wrong revision"


def test_incoming_transmittals_keep_the_senders_number(tw3):
    d = make_doc(tw3)
    c = api(tw3.dc)
    inc = new_tr(tw3, transmittal_type="incoming", sender_company=str(tw3.owner.id), recipient_company=str(tw3.epc.id), items=[rev_of(d)])
    r = act(tw3, inc, "register")
    assert r.status_code == 400  # needs the sender's number
    c.patch(u(tw3.p1, f"transmittals/{inc['id']}/"), {"transmittal_number": "TR-001"}, format="json")
    r = act(tw3, inc, "register")
    assert r.json()["status"] == "received" and r.json()["transmittal_number"] == "TR-001"
    assert act(tw3, inc, "send").status_code == 409
    # our own TR-001 can coexist with the client's TR-001
    out = new_tr(tw3, items=[rev_of(d)])
    assert act(tw3, out, "send").json()["transmittal_number"] == "TR-001"
    # but the same sender cannot use the same number twice
    r = c.post(u(tw3.p1, "transmittals/"), header(tw3, transmittal_type="incoming", sender_company=str(tw3.owner.id), recipient_company=str(tw3.epc.id),
                                                  transmittal_number="TR-001"), format="json")
    assert r.status_code == 409 and r.json()["error"]["code"] == "DUPLICATE_TRANSMITTAL_NUMBER"


def test_header_validation(tw3):
    c = api(tw3.dc)
    assert c.post(u(tw3.p1, "transmittals/"), header(tw3, recipient_company=str(tw3.epc.id)), format="json").status_code == 400  # same company
    assert c.post(u(tw3.p1, "transmittals/"), header(tw3, recipient_user=str(tw3.eng1.id)), format="json").status_code == 400   # eng1 is EPC, not owner
    p2_purpose = TransmittalPurpose.objects.get(project=tw3.p2, code="FR")
    assert c.post(u(tw3.p1, "transmittals/"), header(tw3, purpose=str(p2_purpose.id)), format="json").status_code == 400
    assert c.post(u(tw3.p1, "transmittals/"), header(tw3, transmittal_type="internal", recipient_company=str(tw3.epc.id)), format="json").status_code == 201


# ================================================================== permissions & isolation
def test_permissions(tw3):
    for user in (tw3.viewer1, tw3.eng1):
        assert api(user).post(u(tw3.p1, "transmittals/"), header(tw3), format="json").status_code == 403
    assert api(tw3.outsider).get(u(tw3.p1, "transmittals/")).status_code == 404
    t = new_tr(tw3, items=[rev_of(make_doc(tw3))])
    assert api(tw3.admin2).get(u(tw3.p1, f"transmittals/{t['id']}/")).status_code == 404  # other project's admin
    assert api(tw3.viewer1).get(u(tw3.p1, f"transmittals/{t['id']}/")).status_code == 200


def test_vendor_isolation(tw3):
    va_doc = make_doc(tw3, user=tw3.uva, originator_company=str(tw3.va.id), responsible_company=str(tw3.va.id))
    from_vendor = new_tr(tw3, user=tw3.uva, sender_company=str(tw3.va.id), recipient_company=str(tw3.epc.id), items=[rev_of(va_doc)])
    to_vendor = new_tr(tw3, recipient_company=str(tw3.va.id), items=[rev_of(make_doc(tw3))])
    internal = new_tr(tw3, items=[rev_of(make_doc(tw3))])
    assert ids(api(tw3.uva).get(u(tw3.p1, "transmittals/"))) == {from_vendor["id"]}  # draft to VEN-A still hidden
    act(tw3, to_vendor, "send")
    assert ids(api(tw3.uva).get(u(tw3.p1, "transmittals/"))) == {from_vendor["id"], to_vendor["id"]}
    assert ids(api(tw3.uvb).get(u(tw3.p1, "transmittals/"))) == set()
    assert api(tw3.uvb).get(u(tw3.p1, f"transmittals/{from_vendor['id']}/pdf/")).status_code == 404
    # a vendor cannot create transmittals between other companies, nor issue one sent by EPC
    assert api(tw3.uva).post(u(tw3.p1, "transmittals/"), header(tw3), format="json").status_code == 403
    assert internal["id"] not in ids(api(tw3.uva).get(u(tw3.p1, "transmittals/")))
    assert act(tw3, from_vendor, "send", tw3.uva).json()["transmittal_number"] == "TR-002"  # one counter per project


def test_copies_make_issued_transmittals_visible_to_copied_vendor(tw3):
    t = new_tr(tw3, items=[rev_of(make_doc(tw3))])
    c = api(tw3.dc)
    assert c.put(u(tw3.p1, f"transmittals/{t['id']}/copies/"), {"copies": [{"company": str(tw3.owner.id)}]}, format="json").status_code == 400  # main recipient
    r = c.put(u(tw3.p1, f"transmittals/{t['id']}/copies/"), {"copies": [{"company": str(tw3.vb.id), "method": "information"}]}, format="json")
    assert r.status_code == 200 and r.json()["copies"][0]["method"] == "information"
    assert ids(api(tw3.uvb).get(u(tw3.p1, "transmittals/"))) == set()
    act(tw3, t, "send")
    assert ids(api(tw3.uvb).get(u(tw3.p1, "transmittals/"))) == {t["id"]}


# ================================================================== numbering rules, register, export, PDF
def test_transmittal_numbering_rule_is_configurable(tw3):
    c = api(tw3.admin1)
    bad = c.post(u(tw3.p1, "numbering-rules/"), {"entity_type": "transmittal", "pattern": "{PROJECT}-{DOCUMENT_TYPE}-{SEQUENCE}"}, format="json")
    assert bad.status_code == 400
    ok = c.post(u(tw3.p1, "numbering-rules/"), {"entity_type": "transmittal", "pattern": "{PROJECT}-{COMPANY}-TR-{SEQUENCE}", "sequence_padding": 4}, format="json")
    assert ok.status_code == 201
    active = {(x["entity_type"], x["pattern"]) for x in c.get(u(tw3.p1, "numbering-rules/")).json() if x["is_active"]}
    assert active == {("document", "{PROJECT}-{DISCIPLINE}-{DOCUMENT_TYPE}-{SEQUENCE}"), ("transmittal", "{PROJECT}-{COMPANY}-TR-{SEQUENCE}")}
    t = new_tr(tw3, items=[rev_of(make_doc(tw3))])
    assert act(tw3, t, "send").json()["transmittal_number"] == "P1-EPC-TR-0001"


def test_register_search_filter_and_export(tw3):
    d = make_doc(tw3)
    a = new_tr(tw3, items=[rev_of(d)], subject="Piping package")
    new_tr(tw3, subject="Other")
    act(tw3, a, "send")
    c = api(tw3.dc)
    assert ids(c.get(u(tw3.p1, "transmittals/"), {"status": "sent"})) == {a["id"]}
    assert ids(c.get(u(tw3.p1, "transmittals/"), {"search": d["document_number"]})) == {a["id"]}
    assert ids(c.get(u(tw3.p1, "transmittals/"), {"document": d["id"]})) == {a["id"]}
    r = c.get(u(tw3.p1, "transmittals/export/"))
    assert r.status_code == 200 and r["Content-Type"].startswith("application/vnd.openxmlformats")
    assert api(tw3.eng1).get(u(tw3.p1, "transmittals/export/")).status_code == 403


def test_pdf_for_draft_and_issued_transmittal_with_persian_text(tw3):
    d = make_doc(tw3, title="معیارهای طراحی مخزن")
    t = new_tr(tw3, items=[rev_of(d)], message="لطفاً بررسی شود")
    draft = api(tw3.dc).get(u(tw3.p1, f"transmittals/{t['id']}/pdf/"))
    assert draft.status_code == 200 and draft["Content-Type"] == "application/pdf" and draft.content[:4] == b"%PDF"
    act(tw3, t, "send")
    issued = api(tw3.viewer1).get(u(tw3.p1, f"transmittals/{t['id']}/pdf/"))
    assert issued.status_code == 200 and issued.content[:4] == b"%PDF" and 'filename="TR-001.pdf"' in issued["Content-Disposition"]
    assert AuditLog.objects.filter(action="transmittal.pdf.generated", entity_id=t["id"]).count() == 2


def test_branding_uploads(tw3):
    def up(user, kind, content=PNG, name="logo.png"):
        f = io.BytesIO(content)
        f.name = name
        return api(user).post(u(tw3.p1, "branding/"), {"kind": kind, "file": f}, format="multipart")
    assert up(tw3.admin1, "logo_left").status_code == 201
    assert up(tw3.admin1, "logo_left").status_code == 201   # replaces the previous one
    assert up(tw3.dc, "logo_right").status_code == 403       # logos need project.manage
    assert up(tw3.dc, "signature").status_code == 201        # own signature
    assert up(tw3.viewer1, "signature").status_code == 403   # cannot send transmittals
    assert up(tw3.admin1, "logo_right", b"not an image", "x.png").status_code == 400
    assert up(tw3.admin1, "logo_right", PNG, "x.gif").status_code == 400
    listing = api(tw3.dc).get(u(tw3.p1, "branding/")).json()
    assert sorted(x["kind"] for x in listing) == ["logo_left", "signature"]
    sig = next(x for x in listing if x["kind"] == "signature")
    assert api(tw3.admin1).delete(u(tw3.p1, f"branding/{sig['id']}/")).status_code == 403  # someone else's signature
    assert api(tw3.dc).get(u(tw3.p1, f"branding/{sig['id']}/image/")).content == PNG
    t = new_tr(tw3, items=[rev_of(make_doc(tw3))])
    act(tw3, t, "send")
    assert api(tw3.dc).get(u(tw3.p1, f"transmittals/{t['id']}/pdf/")).status_code == 200


# ================================================================== distribution matrix
def test_distribution_matrix_suggests_recipients(tw3):
    pi = make_doc(tw3, discipline=str(cfg(tw3.p1, "Discipline", "PI").id), document_type=str(cfg(tw3.p1, "DocumentType", "ISO").id))
    pr = make_doc(tw3)
    c = api(tw3.admin1)
    rules = [
        {"company": str(tw3.owner.id), "distribution_method": "official"},                                          # everything
        {"company": str(tw3.va.id), "discipline": str(cfg(tw3.p1, "Discipline", "PI").id), "distribution_method": "copy"},
        {"company": str(tw3.owner.id), "discipline": str(cfg(tw3.p1, "Discipline", "PI").id), "distribution_method": "information", "priority": 5},
    ]
    for r in rules:
        assert c.post(u(tw3.p1, "distribution-rules/"), r, format="json").status_code == 201
    assert c.post(u(tw3.p1, "distribution-rules/"), {"company": str(tw3.va.id), "user": str(tw3.eng1.id)}, format="json").status_code == 400  # eng1 is not VEN-A
    assert api(tw3.dc).post(u(tw3.p1, "distribution-rules/"), rules[0], format="json").status_code == 403
    s = api(tw3.dc).post(u(tw3.p1, "transmittals/suggest-recipients/"), {"revisions": [rev_of(pr)]}, format="json").json()
    assert [(x["company"]["code"], x["method"]) for x in s] == [("OWN", "official")]
    s = api(tw3.dc).post(u(tw3.p1, "transmittals/suggest-recipients/"), {"revisions": [rev_of(pi)]}, format="json").json()
    assert sorted((x["company"]["code"], x["method"]) for x in s) == [("OWN", "information"), ("VEN-A", "copy")]  # priority 5 wins for OWN
    s = api(tw3.dc).post(u(tw3.p1, "transmittals/suggest-recipients/"), {"revisions": [rev_of(pi)], "exclude_companies": [str(tw3.owner.id)]}, format="json").json()
    assert [x["company"]["code"] for x in s] == ["VEN-A"]


def test_purposes_are_configurable(tw3):
    c = api(tw3.admin1)
    assert len(c.get(u(tw3.p1, "transmittal-purposes/")).json()) == 7
    r = c.post(u(tw3.p1, "transmittal-purposes/"), {"code": "FT", "name": "For Tender", "issue_description": "Issued for tender"}, format="json")
    assert r.status_code == 201
    assert c.post(u(tw3.p1, "transmittal-purposes/"), {"code": "FT", "name": "dup"}, format="json").status_code == 409
    c.patch(u(tw3.p1, f"transmittal-purposes/{r.json()['id']}/"), {"is_active": False}, format="json")
    assert api(tw3.dc).post(u(tw3.p1, "transmittals/"), header(tw3, purpose=r.json()["id"]), format="json").status_code == 400
    assert api(tw3.dc).post(u(tw3.p1, "transmittal-purposes/"), {"code": "X", "name": "x"}, format="json").status_code == 403


def test_concurrent_sends_get_unique_numbers(tw):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from django.db import connections

    from apps.engineering.services import create_document, seed_project_defaults
    from apps.transmittals import services
    from apps.transmittals.models import TransmittalItem

    seed_project_defaults(tw.p1)
    dc = make_user("dc", tw.epc)
    join(tw.p1, dc, tw.epc, "document_controller")
    purpose = TransmittalPurpose.objects.get(project=tw.p1, code="FR")
    doc = create_document(actor=tw.admin1, project=tw.p1, data={"title": "t", "discipline": cfg(tw.p1, "Discipline", "PR"),
                          "document_type": cfg(tw.p1, "DocumentType", "PID"), "originator_company": tw.owner, "responsible_company": tw.epc})
    n = 12
    trs = []
    for _ in range(n):
        t = Transmittal.objects.create(project=tw.p1, sender_company=tw.epc, recipient_company=tw.owner, purpose=purpose, subject="s", created_by=dc)
        TransmittalItem.objects.create(transmittal=t, document_revision=doc.current_revision, sequence=1)
        trs.append(t)
    barrier = threading.Barrier(n)

    def worker(t):
        try:
            barrier.wait()
            return services.send(actor=dc, transmittal=t).transmittal_number
        finally:
            connections.close_all()

    with ThreadPoolExecutor(n) as pool:
        numbers = list(pool.map(worker, trs))
    assert sorted(numbers) == [f"TR-{i:03d}" for i in range(1, n + 1)]


def test_existing_projects_are_seeded_and_documents_untouched(tw3):
    assert Document.objects.filter(project=tw3.p1).count() == 0
    assert TransmittalPurpose.objects.filter(project=tw3.p2).count() == 7


def test_recipient_vendor_can_download_transmitted_files(tw3):
    """Phase 4: the Phase 3 gap (DECISIONS #34) is closed - files of revisions sent to a vendor by an issued transmittal are downloadable."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    doc = make_doc(tw3)
    rev = rev_of(doc)
    pdf_bytes = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
    r = api(tw3.admin1).post(u(tw3.p1, f"revisions/{rev}/attachments/"), {"file": SimpleUploadedFile("pid.pdf", pdf_bytes)}, format="multipart")
    assert r.status_code == 201, r.json()
    att = r.json()["id"]
    dl = u(tw3.p1, f"attachments/{att}/download/")
    assert api(tw3.uva).get(dl).status_code == 404  # EPC document, not yet sent to VEN-A
    t = new_tr(tw3, recipient_company=str(tw3.va.id), items=[rev])
    assert api(tw3.uva).get(dl).status_code == 404  # draft does not count
    act(tw3, t, "send")
    got = api(tw3.uva).get(dl)
    assert got.status_code == 200 and b"".join(got.streaming_content) == pdf_bytes
    files = api(tw3.uva).get(u(tw3.p1, f"transmittals/{t['id']}/files/")).json()
    assert files[0]["attachments"][0]["id"] == att
    assert api(tw3.uva).get(u(tw3.p1, f"documents/{doc['id']}/")).status_code == 404  # the document itself stays hidden
    assert api(tw3.uva).delete(u(tw3.p1, f"attachments/{att}/")).status_code in (403, 404)  # read-only
    assert api(tw3.uvb).get(dl).status_code == 404  # another vendor
