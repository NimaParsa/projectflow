"""Phase 7: dashboard (weighted progress, S-curve, KPIs), report catalog with Excel/CSV/PDF exports, Final Book handover package."""
import io
import zipfile
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.engineering import services as eng
from apps.engineering.models import DocumentRevision, DocumentStatus
from apps.reports.final_book import build
from apps.reports.models import FinalBook

from .conftest import api, cfg, make_doc


def u(p, tail=""):
    return f"/api/v1/projects/{p.id}/{tail}"


def set_status(w, doc, *codes):
    rev = DocumentRevision.objects.get(pk=doc["current_revision"]["id"])
    for c in codes:
        rev = eng.change_status(actor=w.admin1, revision=rev, new_status=DocumentStatus.objects.get(project=w.p1, code=c))


@pytest.fixture
def rw(ew):
    today = timezone.localdate()
    ew.d1 = make_doc(ew, title="Light", document_weight="1", planned_date=str(today - timedelta(days=40)))
    ew.d2 = make_doc(ew, title="Heavy", document_weight="3", planned_date=str(today + timedelta(days=40)),
                     discipline=str(cfg(ew.p1, "Discipline", "PI").id))
    set_status(ew, ew.d2, "IFA", "AFC")
    return ew


def test_dashboard_weighted_progress_and_filters(rw):
    r = api(rw.admin1).get(u(rw.p1, "dashboard/"))
    assert r.status_code == 200
    d = r.json()
    assert d["progress"]["overall"] == pytest.approx((1 * 10 + 3 * 95) / 4)
    by = {g["code"]: g["progress"] for g in d["progress"]["by_discipline"]}
    assert by == {"PR": 10.0, "PI": 95.0}
    assert d["planned_vs_actual"]["planned_to_date"] == 1 and d["planned_vs_actual"]["overdue"] == 1
    assert {s["code"]: s["count"] for s in d["by_status"]} == {"IFC": 1, "AFC": 1}
    assert d["overdue_documents"][0]["title"] == "Light"
    assert "procurement" in d and "recent_activity" in d and "tq" in d
    f = api(rw.admin1).get(u(rw.p1, f"dashboard/?discipline={cfg(rw.p1, 'Discipline', 'PI').id}")).json()
    assert f["progress"]["overall"] == 95.0 and f["progress"]["documents"] == 1
    # an engineer sees the document blocks but not procurement / audit
    e = api(rw.eng1).get(u(rw.p1, "dashboard/")).json()
    assert "progress" in e and "procurement" not in e and "recent_activity" not in e
    assert api(rw.outsider).get(u(rw.p1, "dashboard/")).status_code == 404


def test_s_curve_planned_and_actual(rw):
    pts = api(rw.admin1).get(u(rw.p1, "dashboard/s-curve/")).json()["points"]
    assert pts[-1]["planned"] == 100.0
    this_month = timezone.localdate().strftime("%Y-%m")
    cur = next(p for p in pts if p["month"] == this_month)
    assert cur["actual"] == pytest.approx((1 * 10 + 3 * 95) / 4)
    assert all(p["actual"] is None for p in pts if p["month"] > this_month)


def test_report_catalog_preview_and_exports(rw):
    keys = {r["key"] for r in api(rw.admin1).get(u(rw.p1, "reports/")).json()}
    assert {"mdr", "engineering_progress", "s_curve", "tq_register", "po_register", "audit", "outstanding_comments"} <= keys
    eng_keys = {r["key"] for r in api(rw.eng1).get(u(rw.p1, "reports/")).json()}
    assert "po_register" not in eng_keys and "audit" not in eng_keys and "mdr" in eng_keys
    prev = api(rw.eng1).get(u(rw.p1, "reports/engineering_progress/")).json()
    assert prev["rows"][0][:3] == ["TOTAL", "", 2]
    assert api(rw.eng1).get(u(rw.p1, "reports/mdr/?file_format=xlsx")).status_code == 403   # preview yes, export needs report.export
    assert api(rw.eng1).get(u(rw.p1, "reports/audit/")).status_code == 403
    r = api(rw.admin1).get(u(rw.p1, "reports/mdr/?file_format=xlsx"))
    assert r.status_code == 200 and r["Content-Disposition"].endswith('.xlsx"')
    r = api(rw.admin1).get(u(rw.p1, "reports/overdue_documents/?file_format=csv"))
    assert r.status_code == 200 and "Light" in r.content.decode("utf-8-sig")
    r = api(rw.admin1).get(u(rw.p1, "reports/mdr_by_discipline/?file_format=pdf&lang=fa"))
    assert r.status_code in (200, 503)
    if r.status_code == 200:
        assert r.content.startswith(b"%PDF")
    assert api(rw.admin1).get(u(rw.p1, "reports/nope/")).status_code == 404


def test_final_book_package(rw):
    rev = DocumentRevision.objects.get(pk=rw.d1["current_revision"]["id"])
    f = io.BytesIO(b"%PDF-1.4 light")
    f.name = "light.pdf"
    r = api(rw.admin1).post(u(rw.p1, f"revisions/{rev.id}/attachments/"), {"file": f}, format="multipart")
    assert r.status_code == 201, r.json()
    assert api(rw.eng1).post(u(rw.p1, "reports/final-books/"), {}, format="json").status_code == 403
    with pytest.MonkeyPatch.context() as mp:   # build synchronously in the test
        mp.setattr("django.db.transaction.on_commit", lambda fn, *a, **k: None)
        r = api(rw.admin1).post(u(rw.p1, "reports/final-books/"), {"name": "Handover 1"}, format="json")
    assert r.status_code == 202, r.json()
    fb = build(r.json()["id"])
    assert fb.status == "ready" and fb.document_count == 2 and fb.file_count == 1
    r = api(rw.admin1).get(u(rw.p1, f"reports/final-books/{fb.id}/download/"))
    assert r.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(b"".join(r.streaming_content)))
    names = z.namelist()
    number = rev.document.document_number
    assert f"Handover 1/PR/{number}_Rev{rev.revision_code}/light.pdf" in names
    assert "Handover 1/00-INDEX/MDR-index.xlsx" in names
    manifest = z.read("Handover 1/00-INDEX/manifest-sha256.txt").decode()
    assert f"PR/{number}_Rev{rev.revision_code}/light.pdf" in manifest
    assert FinalBook.objects.get(pk=fb.id).checksum
    listed = api(rw.admin1).get(u(rw.p1, "reports/final-books/")).json()
    assert listed[0]["status"] == "ready"


def test_phase8_system_status_and_health(rw):
    r = api().get("/api/v1/health/")
    assert r.status_code == 200
    assert api(rw.admin1).get("/api/v1/system/status/").status_code == 403
    s = api(rw.root).get("/api/v1/system/status/").json()
    names = {c["name"] for c in s["checks"]}
    assert "database character set utf8mb4" in names and "file storage writable" in names and "outbox" in s


def test_phase8_backup_and_verify_commands(rw, tmp_path):
    from django.core.management import call_command
    call_command("backup_data", "--dir", str(tmp_path), "--keep", "1")
    files = list(tmp_path.glob("pmis-backup-*.zip"))
    assert len(files) == 1
    names = zipfile.ZipFile(files[0]).namelist()
    assert "database.sql" in names or "database.json" in names
    call_command("verify_attachments")   # no attachments yet: nothing missing
