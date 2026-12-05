import csv
import datetime
import hashlib
import io
import os

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook

from apps.audit.models import AuditLog
from apps.engineering import exchange, storage
from apps.engineering.models import Attachment, Document, DocumentRevision, ImportJob

from .conftest import api, cfg, join, make_company, make_doc, make_user, results

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n" + os.urandom(64)


def u(p, tail=""):
    return f"/api/v1/projects/{p.id}/{tail}"


def rev_of(ew, doc, user=None, project=None):
    project = project or ew.p1
    return api(user or ew.admin1).get(u(project, f"documents/{doc['id']}/revisions/")).json()[0]["id"]


def up(client, project, rev, name="drawing.pdf", content=PDF, **extra):
    return client.post(u(project, f"revisions/{rev}/attachments/"), {"file": SimpleUploadedFile(name, content), **extra}, format="multipart")


def download(client, project, att_id):
    r = client.get(u(project, f"attachments/{att_id}/download/"))
    return r, (b"".join(r.streaming_content) if r.status_code == 200 else None)


def files_on_disk(root):
    return {os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs}


# ================================================================== attachments
def test_upload_download_roundtrip_with_random_key_checksum_and_audit(ew, settings):
    d = make_doc(ew)
    rev = rev_of(ew, d)
    r = up(api(ew.admin1), ew.p1, rev, name="P&ID Rev 0 (final).pdf")
    assert r.status_code == 201
    att = Attachment.objects.get(pk=r.json()["id"])
    assert att.checksum == hashlib.sha256(PDF).hexdigest() and att.file_size == len(PDF) and att.original_filename == "P&ID Rev 0 (final).pdf"
    assert not att.storage_key.startswith("/") and "P&ID" not in att.storage_key and "pdf" not in att.storage_key.lower()
    assert att.stored_filename == att.storage_key.rsplit("/", 1)[-1] and len(att.stored_filename) == 32
    assert os.path.exists(os.path.join(settings.FILE_STORAGE_ROOT, att.storage_key))
    resp, body = download(api(ew.eng1), ew.p1, att.id)
    assert resp.status_code == 200 and body == PDF
    assert "attachment" in resp["Content-Disposition"] and resp["X-Content-Type-Options"] == "nosniff" and "no-store" in resp["Cache-Control"]
    actions = set(AuditLog.objects.filter(entity_id=att.id).values_list("action", flat=True))
    assert {"attachment.uploaded", "attachment.downloaded"} <= actions
    assert api(ew.admin1).get(u(ew.p1, f"revisions/{rev}/attachments/")).json()[0]["original_filename"] == "P&ID Rev 0 (final).pdf"


@pytest.mark.parametrize("name,content,code", [
    ("tool.exe", b"MZ" + b"\x00" * 50, "FILE_TYPE_NOT_ALLOWED"),
    ("page.html", b"<script>alert(1)</script>", "FILE_TYPE_NOT_ALLOWED"),
    ("noext", b"hello", "FILE_TYPE_NOT_ALLOWED"),
    ("model.xyz", b"hello", "FILE_TYPE_NOT_ALLOWED"),
    ("fake.pdf", b"this is not a pdf at all", "FILE_CONTENT_MISMATCH"),
    ("fake.docx", b"plain text", "FILE_CONTENT_MISMATCH"),
    ("empty.pdf", b"", None),
])
def test_upload_validation(ew, name, content, code):
    rev = rev_of(ew, make_doc(ew))
    r = up(api(ew.admin1), ew.p1, rev, name=name, content=content)
    assert r.status_code == 400
    if code:
        assert r.json()["error"]["code"] == code
    assert not Attachment.objects.exists()


def test_size_limit_is_configurable_per_project(ew):
    rev = rev_of(ew, make_doc(ew))
    api(ew.admin1).patch(u(ew.p1, "engineering/settings/"), {"attachments": {"max_file_size_mb": 1}}, format="json")
    big = b"%PDF-" + b"0" * (1024 * 1024 + 10)
    assert up(api(ew.admin1), ew.p1, rev, content=big).status_code == 413
    assert up(api(ew.admin1), ew.p1, rev, content=PDF).status_code == 201


def test_document_type_can_restrict_file_types(ew):
    rev = rev_of(ew, make_doc(ew))
    api(ew.admin1).patch(u(ew.p1, f"document-types/{cfg(ew.p1, 'DocumentType', 'PID').id}/"), {"allowed_file_types": ["dwg"]}, format="json")
    assert up(api(ew.admin1), ew.p1, rev, content=PDF).status_code == 400          # pdf no longer allowed for P&ID
    assert up(api(ew.admin1), ew.p1, rev, name="a.dwg", content=b"AC1027data").status_code == 201


def test_path_traversal_in_filename_is_neutralised(ew, settings):
    rev = rev_of(ew, make_doc(ew))
    r = up(api(ew.admin1), ew.p1, rev, name="../../../etc/evil.pdf")
    assert r.status_code == 201 and r.json()["original_filename"] == "evil.pdf"
    key = Attachment.objects.get().storage_key
    assert os.path.realpath(os.path.join(settings.FILE_STORAGE_ROOT, key)).startswith(os.path.realpath(settings.FILE_STORAGE_ROOT))


def test_files_are_only_reachable_with_access(ew):
    own = make_doc(ew, originator_company=str(ew.va.id), responsible_company=str(ew.va.id))
    rev = rev_of(ew, own)
    att = up(api(ew.admin1), ew.p1, rev).json()["id"]
    assert download(api(ew.uva), ew.p1, att)[0].status_code == 200                 # vendor A: own document
    assert download(api(ew.uvb), ew.p1, att)[0].status_code == 404                # vendor B: other vendor's document
    assert download(api(ew.outsider), ew.p1, att)[0].status_code == 404            # not a member
    assert download(api(ew.admin2), ew.p1, att)[0].status_code == 404              # admin of another project
    assert download(api(ew.admin2), ew.p2, att)[0].status_code == 404              # right id, wrong project
    assert up(api(ew.viewer1), ew.p1, rev).status_code == 403                      # read-only role cannot upload
    assert api(ew.viewer1).delete(u(ew.p1, f"attachments/{att}/")).status_code == 403
    assert up(api(ew.uvb), ew.p1, rev).status_code == 404
    assert api(ew.client_class if False else ew.uva).get(u(ew.p1, f"revisions/{rev}/attachments/")).status_code == 200


def test_delete_is_soft_audited_and_blocked_on_closed_revisions(ew, settings):
    d = make_doc(ew)
    rev = rev_of(ew, d)
    c = api(ew.admin1)
    att = up(c, ew.p1, rev).json()["id"]
    assert c.delete(u(ew.p1, f"attachments/{att}/")).status_code == 204
    assert c.get(u(ew.p1, f"revisions/{rev}/attachments/")).json() == []
    assert Attachment.all_objects.get(pk=att).deleted_at is not None
    assert os.path.exists(os.path.join(settings.FILE_STORAGE_ROOT, Attachment.all_objects.get(pk=att).storage_key))  # kept until a retention policy exists
    assert download(c, ew.p1, att)[0].status_code == 404
    assert AuditLog.objects.filter(action="attachment.deleted", entity_id=att).exists()
    att2 = up(c, ew.p1, rev).json()["id"]
    c.post(u(ew.p1, f"revisions/{rev}/close/"))
    assert up(c, ew.p1, rev).status_code == 409
    assert c.delete(u(ew.p1, f"attachments/{att2}/")).status_code == 409


def test_no_orphan_file_when_the_database_write_fails(ew, settings, monkeypatch):
    rev = rev_of(ew, make_doc(ew))
    before = files_on_disk(settings.FILE_STORAGE_ROOT)

    def boom(*a, **k):
        raise RuntimeError("db down")
    monkeypatch.setattr(Attachment.objects, "create", boom)
    client = api(ew.admin1)
    client.raise_request_exception = False
    assert up(client, ew.p1, rev).status_code == 500
    assert files_on_disk(settings.FILE_STORAGE_ROOT) == before


def test_primary_flag_moves_and_submit_can_require_an_attachment(ew):
    d = make_doc(ew)
    rev = rev_of(ew, d)
    c = api(ew.admin1)
    a1 = up(c, ew.p1, rev, is_primary="true").json()["id"]
    a2 = up(c, ew.p1, rev, is_primary="true").json()["id"]
    assert [x["is_primary"] for x in c.get(u(ew.p1, f"revisions/{rev}/attachments/")).json() if x["id"] in (a1, a2)].count(True) == 1
    d2 = make_doc(ew)
    rev2 = rev_of(ew, d2)
    c.patch(u(ew.p1, "engineering/settings/"), {"require_attachment_on_submit": True}, format="json")
    r = c.post(u(ew.p1, f"revisions/{rev2}/submit/"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "ATTACHMENT_REQUIRED"
    up(c, ew.p1, rev2)
    assert c.post(u(ew.p1, f"revisions/{rev2}/submit/")).status_code == 200


def test_storage_location_is_a_configuration_only_change(ew, settings, tmp_path):
    """Moving to a network share (or any other storage) must not require code changes."""
    settings.STORAGES = {**settings.STORAGES, "attachments": {"BACKEND": "django.core.files.storage.FileSystemStorage", "OPTIONS": {"location": str(tmp_path)}}}
    rev = rev_of(ew, make_doc(ew))
    att = Attachment.objects.get(pk=up(api(ew.admin1), ew.p1, rev).json()["id"])
    assert (tmp_path / att.storage_key).exists()
    assert download(api(ew.admin1), ew.p1, att.id)[1] == PDF


# ================================================================== dates
def test_jalali_conversion_known_values():
    assert exchange.jalali_to_gregorian(1405, 1, 1) == (2026, 3, 21)
    assert exchange.jalali_to_gregorian(1404, 1, 1) == (2025, 3, 21)
    assert exchange.jalali_to_gregorian(1403, 12, 30) == (2025, 3, 20)    # 1403 is a leap year
    assert exchange.jalali_to_gregorian(1400, 6, 15) == (2021, 9, 6)


def test_jalali_conversion_matches_jdatetime_for_70_years():
    jdatetime = pytest.importorskip("jdatetime")
    d = jdatetime.date(1380, 1, 1)
    end = jdatetime.date(1450, 12, 29)
    checked = 0
    while d <= end:
        assert exchange.jalali_to_gregorian(d.year, d.month, d.day) == (lambda g: (g.year, g.month, g.day))(d.togregorian()), d
        d += jdatetime.timedelta(days=1)
        checked += 1
    assert checked > 25000


@pytest.mark.parametrize("raw,expected", [
    ("2026-03-21", datetime.date(2026, 3, 21)), ("2026/03/21", datetime.date(2026, 3, 21)), ("1405/01/01", datetime.date(2026, 3, 21)),
    ("۱۴۰۵/۰۱/۰۱", datetime.date(2026, 3, 21)), ("1405-12-29", datetime.date(2027, 3, 20)), (datetime.datetime(2026, 1, 2, 5), datetime.date(2026, 1, 2)),
    ("", None), (None, None),
])
def test_parse_date_accepts_gregorian_and_jalali(raw, expected):
    assert exchange.parse_date(raw) == expected


@pytest.mark.parametrize("raw", ["21-03-2026", "2026-13-01", "2026-02-30", "1405/13/01", "1405/07/31", "hello"])
def test_parse_date_rejects_garbage(raw):
    with pytest.raises(ValueError):
        exchange.parse_date(raw)


# ================================================================== import
HEADER = "document_number,title,discipline,document_type,originator_company,responsible_company,planned_date,document_priority,document_weight,revision_code,status"


def csv_file(*rows, header=HEADER, encoding="utf-8"):
    return SimpleUploadedFile("mdr.csv", ("\n".join([header, *rows]) + "\n").encode(encoding))


def do_import(client, project, file, mapping=None, mode="create", execute=True, sheet=None):
    r = client.post(u(project, "imports/"), {"file": file}, format="multipart")
    assert r.status_code == 201, r.json()
    job = r.json()
    headers = job["summary"]["headers"]
    mapping = mapping if mapping is not None else {h: h for h in headers}
    body = {"mapping": mapping, "mode": mode, **({"sheet": sheet} if sheet else {})}
    v = client.post(u(project, f"imports/{job['id']}/validate/"), body, format="json")
    if v.status_code != 200 or not execute:
        return job["id"], v
    return job["id"], client.post(u(project, f"imports/{job['id']}/execute/"))


def test_import_existing_mdr_with_numbers_revisions_statuses_and_jalali_dates(ew):
    f = csv_file("OLD-001,Cooling water P&ID,PR,PID,OWN,EPC,1405/02/10,high,2.5,B,IFC",
                 "OLD-002,Pump datasheet,ME,EDS,OWN,VEN-A,2026-05-01,normal,,0,IFA")
    job_id, r = do_import(api(ew.admin1), ew.p1, f)
    assert r.status_code == 200 and r.json()["status"] == "completed" and r.json()["summary"]["create"] == 2
    d1, d2 = Document.objects.get(document_number="OLD-001"), Document.objects.get(document_number="OLD-002")
    assert (d1.planned_date, d1.document_priority, str(d1.document_weight)) == (datetime.date(2026, 4, 30), "high", "2.5000")
    assert (d1.current_revision.revision_code, d1.current_status.code) == ("B", "IFC")
    assert d2.document_weight == d2.document_type.default_weight and d2.responsible_company_id == ew.va.id
    assert d1.created_by_id == ew.admin1.id
    assert AuditLog.objects.filter(action="import.completed", entity_id=job_id).exists()
    assert AuditLog.objects.filter(action="document.created", entity_id=d1.id).exists()


def test_import_validation_reports_every_problem_and_blocks_execution(ew):
    make_doc(ew, document_number="EXIST-1")
    f = csv_file("EXIST-1,Dup of existing,PR,PID,OWN,EPC,,,,,",
                 "NEW-1,Fine,PR,PID,OWN,EPC,,,,,",
                 "NEW-1,Dup in file,PR,PID,OWN,EPC,,,,,",
                 "NEW-2,Bad discipline,XX,PID,OWN,EPC,,,,,",
                 "NEW-3,,PR,PID,OWN,EPC,,,,,",
                 "NEW-4,Bad date,PR,PID,OWN,EPC,31/12/2026,,,,",
                 "NEW-5,Bad weight,PR,PID,OWN,EPC,,,abc,,",
                 "NEW-6,Bad priority,PR,PID,OWN,EPC,,urgent,,,",
                 "NEW-7,Other discipline with PID is fine,EL,PID,OWN,EPC,,,,,",
                 "NEW-8,Company not in project,PR,PID,OWN,NOPE,,,,,",
                 "NEW-9,Bad status,PR,PID,OWN,EPC,,,,,WAT")
    job_id, r = do_import(api(ew.admin1), ew.p1, f, execute=False)
    job = r.json()
    assert r.status_code == 200 and job["status"] == "validated" and job["summary"]["create"] == 2  # NEW-1 and NEW-7
    by_row = {}
    for e in job["errors"]:
        by_row.setdefault(e["row"], []).append(e["field"])
    assert by_row == {2: ["document_number"], 4: ["document_number"], 5: ["discipline"], 6: ["title"], 7: ["planned_date"], 8: ["document_weight"],
                      9: ["document_priority"], 11: ["responsible_company"], 12: ["status"]}
    ex = api(ew.admin1).post(u(ew.p1, f"imports/{job_id}/execute/"))
    assert ex.status_code == 409 and ex.json()["error"]["code"] == "HAS_ERRORS"
    assert Document.objects.filter(project=ew.p1).count() == 1                    # nothing was imported
    rows = list(csv.reader(io.StringIO(api(ew.admin1).get(u(ew.p1, f"imports/{job_id}/errors/")).content.decode("utf-8-sig"))))
    assert rows[0] == ["row", "field", "message"] and len(rows) == len(job["errors"]) + 1


def test_import_mapping_is_validated(ew):
    c = api(ew.admin1)
    base = "T-1,Title,PR,PID,OWN,EPC,,,,,"
    for mapping in ({"title": "title"}, {"document_number": "document_number"},                                   # title / number missing
                    {"document_number": "document_number", "nope": "title"}, {"document_number": "document_number", "title": "no_such_column"}):
        _, r = do_import(c, ew.p1, csv_file(base), mapping=mapping)
        assert r.status_code == 400, mapping
    _, r = do_import(c, ew.p1, csv_file(base), mode="merge")
    assert r.status_code == 400
    _, r = do_import(c, ew.p1, csv_file(base), mapping={"document_number": "document_number"}, mode="update", execute=False)  # update only needs the number
    assert r.status_code == 200


def test_import_can_map_arbitrary_column_names(ew):
    f = csv_file("A-100,Pump list,PR,PID,OWN,EPC", "A-101,Heat exchanger,PR,PID,OWN,EPC", header="No,Name,Disc,Type,From,To")
    mapping = {"document_number": "No", "title": "Name", "discipline": "Disc", "document_type": "Type", "originator_company": "From", "responsible_company": "To"}
    _, r = do_import(api(ew.admin1), ew.p1, f, mapping=mapping)
    assert r.status_code == 200 and r.json()["status"] == "completed"
    assert sorted(Document.objects.filter(project=ew.p1).values_list("document_number", flat=True)) == ["A-100", "A-101"]


def test_import_requires_the_number_but_not_the_classification_fields(ew):
    """Legacy MDRs often have gaps: only document_number and title are required; the rest can be completed later."""
    c = api(ew.admin1)
    f = csv_file("LVN-PM-DR-002,DOCUMENT REGISTER,,,,", "LVN-DC-DR-003,WORD FORMAT,PR,,OWN,", ",No number at all,PR,PID,OWN,EPC",
                 header="document_number,title,discipline,document_type,originator_company,responsible_company")
    job_id, r = do_import(c, ew.p1, f, execute=False)
    assert [(e["row"], e["field"]) for e in r.json()["errors"]] == [(4, "document_number")]
    f = csv_file("LVN-PM-DR-002,DOCUMENT REGISTER,,,,", "LVN-DC-DR-003,WORD FORMAT,PR,,OWN,",
                 header="document_number,title,discipline,document_type,originator_company,responsible_company")
    _, r = do_import(c, ew.p1, f)
    assert r.json()["status"] == "completed" and r.json()["summary"]["create"] == 2
    a, b = Document.objects.get(document_number="LVN-PM-DR-002"), Document.objects.get(document_number="LVN-DC-DR-003")
    assert (a.discipline, a.document_type, a.originator_company, a.responsible_company) == (None, None, None, None)
    assert (b.discipline.code, b.document_type, b.originator_company.company_code, b.responsible_company) == ("PR", None, "OWN", None)
    assert a.current_revision.revision_code == "0" and a.document_weight == 1                      # default weight without a type

    listing = c.get(u(ew.p1, "documents/")).json()["results"]
    assert {x["document_number"]: (x["is_incomplete"], x["discipline"], x["document_type"]) for x in listing} == {
        "LVN-PM-DR-002": (True, None, None), "LVN-DC-DR-003": (True, {"id": str(b.discipline_id), "code": "PR", "name": "Process"}, None)}
    complete = make_doc(ew, title="complete one")
    assert {x["document_number"] for x in c.get(u(ew.p1, "documents/?incomplete=true")).json()["results"]} == {"LVN-PM-DR-002", "LVN-DC-DR-003"}
    assert {x["id"] for x in c.get(u(ew.p1, "documents/?incomplete=false")).json()["results"]} == {complete["id"]}
    assert c.get(u(ew.p1, "documents/?ordering=discipline__code,document_number")).status_code == 200      # sorting with empty values works

    export = b"".join(c.get(u(ew.p1, "documents/export/?file_format=csv")).streaming_content).decode("utf-8-sig")
    assert "LVN-PM-DR-002,DOCUMENT REGISTER,,,," in export
    ws = load_workbook(io.BytesIO(c.get(u(ew.p1, "documents/export/")).content)).active
    assert {r_[0].value for r_ in ws.iter_rows(min_row=2)} >= {"LVN-PM-DR-002", "LVN-DC-DR-003"}

    # completing the classification afterwards through the normal edit endpoint
    fix = c.patch(u(ew.p1, f"documents/{a.id}/"), {"discipline": str(cfg(ew.p1, "Discipline", "PM").id), "document_type": str(cfg(ew.p1, "DocumentType", "RPT").id),
                                                      "originator_company": str(ew.owner.id), "responsible_company": str(ew.epc.id)}, format="json")
    assert fix.status_code == 200 and fix.json()["is_incomplete"] is False
    assert Document.objects.get(pk=a.pk).document_number == "LVN-PM-DR-002"                       # the number never changes


def test_import_still_rejects_unknown_non_empty_values(ew):
    f = csv_file("Z-1,T,XX,,,", "Z-2,T,,NOPE,,", "Z-3,T,,,NOPE,", header="document_number,title,discipline,document_type,originator_company,responsible_company")
    _, r = do_import(api(ew.admin1), ew.p1, f, execute=False)
    assert [(e["row"], e["field"]) for e in r.json()["errors"]] == [(2, "discipline"), (3, "document_type"), (4, "originator_company")]


def test_import_update_and_upsert_modes(ew):
    make_doc(ew, document_number="U-1", title="Old title")
    c = api(ew.admin1)
    f = csv_file("U-1,New title,PR,PID,OWN,EPC,2026-09-09,critical,,,", "U-404,Missing,PR,PID,OWN,EPC,,,,,")
    _, r = do_import(c, ew.p1, f, mode="update", execute=False)
    assert r.json()["errors"] == [{"row": 3, "field": "document_number", "message": "Document not found."}] and r.json()["status"] == "validated"
    f = csv_file("U-1,New title,PR,PID,OWN,EPC,2026-09-09,critical,,,", "U-2,Brand new,PR,PID,OWN,EPC,,,,,")
    _, r = do_import(c, ew.p1, f, mode="upsert")
    assert r.json()["status"] == "completed" and (r.json()["summary"]["create"], r.json()["summary"]["update"]) == (1, 1)
    d = Document.objects.get(document_number="U-1")
    assert (d.title, str(d.planned_date), d.document_priority) == ("New title", "2026-09-09", "critical")
    assert Document.objects.filter(project=ew.p1).count() == 2


def test_import_is_all_or_nothing_when_the_data_changes_after_validation(ew):
    c = api(ew.admin1)
    f = csv_file("RACE-1,A,PR,PID,OWN,EPC,,,,,", "RACE-2,B,PR,PID,OWN,EPC,,,,,", "RACE-3,C,PR,PID,OWN,EPC,,,,,")
    r = c.post(u(ew.p1, "imports/"), {"file": f}, format="multipart").json()
    c.post(u(ew.p1, f"imports/{r['id']}/validate/"), {"mapping": {h: h for h in r["summary"]["headers"]}, "mode": "create"}, format="json")
    make_doc(ew, document_number="RACE-3")                                       # someone else creates RACE-3 in the meantime
    ex = c.post(u(ew.p1, f"imports/{r['id']}/execute/"))
    assert ex.json()["status"] == "failed"
    assert sorted(Document.objects.filter(project=ew.p1).values_list("document_number", flat=True)) == ["RACE-3"]   # RACE-1/2 rolled back
    assert ImportJob.objects.get(pk=r["id"]).status == "failed"


def test_import_reads_excel_files_with_real_dates_and_numbers(ew):
    wb = Workbook()
    ws = wb.active
    ws.title = "MDR"
    ws.append(["document_number", "title", "discipline", "document_type", "originator_company", "responsible_company", "planned_date", "document_weight"])
    ws.append(["XL-001", "Excel doc", "PR", "PID", "OWN", "EPC", datetime.date(2026, 7, 4), 3])
    ws.append([None] * 8)                                                          # empty rows are skipped
    wb.create_sheet("Other").append(["ignored"])
    buf = io.BytesIO()
    wb.save(buf)
    f = SimpleUploadedFile("mdr.xlsx", buf.getvalue())
    r = api(ew.admin1).post(u(ew.p1, "imports/"), {"file": f}, format="multipart").json()
    assert r["summary"]["sheets"] == ["MDR", "Other"] and r["summary"]["rows"] == 1
    mapping = {h: h for h in r["summary"]["headers"]}
    api(ew.admin1).post(u(ew.p1, f"imports/{r['id']}/validate/"), {"mapping": mapping, "mode": "create", "sheet": "MDR"}, format="json")
    ex = api(ew.admin1).post(u(ew.p1, f"imports/{r['id']}/execute/")).json()
    d = Document.objects.get(document_number="XL-001")
    assert ex["status"] == "completed" and (str(d.planned_date), str(d.document_weight)) == ("2026-07-04", "3.0000")


def test_import_handles_windows_persian_csv_and_persian_digits(ew):
    # cp1256 (Windows Arabic/Persian) has neither Persian digits nor Persian yeh, so the date uses Latin digits and the title Arabic yeh;
    # Persian digits are covered by test_parse_date_accepts_gregorian_and_jalali and the UTF-8 case below.
    f = csv_file("FA-1,نقشه جانمايي تجهيزات,PR,PID,OWN,EPC,1405/01/15",  # Arabic yeh, as written by legacy Windows tools
                  header="document_number,title,discipline,document_type,originator_company,responsible_company,planned_date",
                 encoding="cp1256")
    _, r = do_import(api(ew.admin1), ew.p1, f)
    d = Document.objects.get(document_number="FA-1")
    assert r.json()["status"] == "completed" and d.title == "نقشه جانمایی تجهیزات" and str(d.planned_date) == "2026-04-04"
    f2 = csv_file("FA-2,دیتاشیت پمپ,ME,EDS,OWN,EPC,۱۴۰۵/۰۱/۱۵", header="document_number,title,discipline,document_type,originator_company,responsible_company,planned_date")
    _, r2 = do_import(api(ew.admin1), ew.p1, f2)
    assert r2.json()["status"] == "completed" and str(Document.objects.get(document_number="FA-2").planned_date) == "2026-04-04"


def test_import_permissions_limits_and_file_types(ew, settings):
    f = lambda: csv_file("P-1,T,PR,PID,OWN,EPC,,,,,")  # noqa: E731
    assert api(ew.eng1).post(u(ew.p1, "imports/"), {"file": f()}, format="multipart").status_code == 403          # engineer: no document.import
    assert api(ew.viewer1).post(u(ew.p1, "imports/"), {"file": f()}, format="multipart").status_code == 403
    dc = make_user("dc", ew.epc)
    join(ew.p1, dc, ew.epc, "document_controller")
    assert api(dc).post(u(ew.p1, "imports/"), {"file": f()}, format="multipart").status_code == 201
    assert api(ew.admin1).post(u(ew.p1, "imports/"), {"file": SimpleUploadedFile("x.txt", b"a,b")}, format="multipart").status_code == 400
    assert api(ew.admin1).post(u(ew.p1, "imports/"), {}, format="multipart").status_code == 400
    settings.IMPORT_MAX_ROWS = 3
    big = csv_file(*[f"B-{i},T,PR,PID,OWN,EPC,,,,," for i in range(5)])
    assert api(ew.admin1).post(u(ew.p1, "imports/"), {"file": big}, format="multipart").status_code == 413


def test_import_jobs_are_project_scoped(ew):
    job_id, _ = do_import(api(ew.admin2), ew.p2, csv_file("Q-1,T,PR,PID,OWN,EPC,,,,,"), execute=False)
    assert api(ew.admin1).get(u(ew.p1, f"imports/{job_id}/")).status_code == 404
    assert api(ew.admin1).post(u(ew.p1, f"imports/{job_id}/execute/")).status_code == 404
    assert api(ew.admin1).get(u(ew.p2, f"imports/{job_id}/")).status_code == 404
    assert api(ew.admin2).get(u(ew.p2, f"imports/{job_id}/")).status_code == 200


def test_large_imports_run_as_a_background_task(ew, settings):
    settings.IMPORT_SYNC_MAX_ROWS = 1          # test settings run Celery eagerly, so the task executes inline
    f = csv_file("BG-1,A,PR,PID,OWN,EPC,,,,,", "BG-2,B,PR,PID,OWN,EPC,,,,,")
    _, r = do_import(api(ew.admin1), ew.p1, f)
    assert r.status_code == 200 and r.json()["status"] == "completed"
    assert Document.objects.filter(project=ew.p1).count() == 2


# ================================================================== export
def test_csv_export_respects_filters_formula_safety_and_audit(ew):
    make_doc(ew, title="Normal title")
    make_doc(ew, title="=HYPERLINK(\"http://evil\",\"click\")")
    c = api(ew.admin1)
    r = c.get(u(ew.p1, "documents/export/?file_format=csv"))
    body = b"".join(r.streaming_content)
    assert r.status_code == 200 and body.startswith(b"\xef\xbb\xbf") and r["Content-Disposition"].endswith('.csv"')
    rows = list(csv.reader(io.StringIO(body.decode("utf-8-sig"))))
    assert rows[0] == exchange.EXPORT_HEADERS and len(rows) == 3
    assert "'=HYPERLINK" in [r_[1] for r_ in rows[1:]][0] + [r_[1] for r_ in rows[1:]][1]
    only = b"".join(c.get(u(ew.p1, "documents/export/?file_format=csv&q=normal")).streaming_content).decode("utf-8-sig")
    assert only.count("\n") == 2
    entry = AuditLog.objects.filter(action="document.exported").latest("timestamp")
    assert entry.metadata["format"] == "csv" and entry.project_id == ew.p1.id


def test_xlsx_export_and_template(ew):
    make_doc(ew, title="Excel me")
    r = api(ew.admin1).get(u(ew.p1, "documents/export/"))
    ws = load_workbook(io.BytesIO(r.content)).active
    assert [c.value for c in ws[1]] == exchange.EXPORT_HEADERS and ws["B2"].value == "Excel me" and ws["I2"].value == "IFC"
    t = api(ew.admin1).get(u(ew.p1, "documents/import-template/"))
    assert t.status_code == 200 and t.content.decode("utf-8-sig").splitlines()[0] == ",".join(exchange.FIELDS)
    assert api(ew.admin1).get(u(ew.p1, "documents/export/?file_format=pdf")).status_code == 400


def test_export_is_permission_and_scope_controlled(ew):
    make_doc(ew, originator_company=str(ew.va.id), responsible_company=str(ew.va.id), title="vendor A only")
    make_doc(ew, title="owner doc")
    assert api(ew.viewer1).get(u(ew.p1, "documents/export/")).status_code == 403
    assert api(ew.outsider).get(u(ew.p1, "documents/export/")).status_code == 404
    assert api(ew.admin2).get(u(ew.p1, "documents/export/")).status_code == 404
    pm = make_user("pm", ew.va)
    join(ew.p1, pm, ew.va, "project_manager")        # has report.export but belongs to a restricted (vendor) company
    ws = load_workbook(io.BytesIO(api(pm).get(u(ew.p1, "documents/export/")).content)).active
    assert [r_[1].value for r_ in ws.iter_rows(min_row=2)] == ["vendor A only"]
