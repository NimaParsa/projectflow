"""Final Book (handover package) builder.

Layout of the zip:
    <name>/00-INDEX/MDR-index.xlsx        one row per document: number, title, discipline, type, revision, status, files, SHA-256
    <name>/00-INDEX/manifest-sha256.txt   "<sha256>  <path>" for every file (verify with `sha256sum -c`)
    <name>/<DISCIPLINE>/<DOCUMENT NUMBER>_Rev<REV>/<original file name>

Revision modes: "current" (each document's current revision), "all" (every revision, one folder each).
Only live documents the requesting user can see are included; cancelled documents are skipped."""
import hashlib
import io
import os
import re
import tempfile
import zipfile

from django.db import transaction
from django.utils import timezone
from openpyxl import Workbook

from apps.audit import service as audit
from apps.engineering import storage
from apps.engineering.models import Attachment, DocumentRevision
from apps.smartcore.events import publish

from .models import FinalBook, FinalBookStatus
from .progress import filtered_documents

SAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_name(s, default="_"):
    s = SAFE.sub("_", (s or "").strip()).strip(". ")
    return (s or default)[:120]


def _unique(path, used):
    if path not in used:
        used.add(path)
        return path
    base, ext = os.path.splitext(path)
    n = 2
    while f"{base} ({n}){ext}" in used:
        n += 1
    path = f"{base} ({n}){ext}"
    used.add(path)
    return path


def _revisions(job, user):
    opts = job.options or {}
    docs = filtered_documents(user, job.project, opts.get("filters") or {}).order_by("discipline__code", "document_number")
    if opts.get("revision_mode") == "all":
        return list(DocumentRevision.objects.filter(document__in=docs).select_related(
            "document__discipline", "document__document_type", "issue_status").order_by("document__discipline__code", "document__document_number",
                                                                                     "revision_sequence")), docs.count()
    revs = [d.current_revision for d in docs.select_related("current_revision__issue_status") if d.current_revision_id]
    for r, d in zip(revs, [d for d in docs if d.current_revision_id]):
        r.document = d
    return revs, docs.count()


def build(job_id):
    job = FinalBook.objects.select_related("project", "created_by").get(pk=job_id)
    if job.status not in (FinalBookStatus.QUEUED, FinalBookStatus.FAILED):
        return job
    FinalBook.objects.filter(pk=job.pk).update(status=FinalBookStatus.RUNNING, started_at=timezone.now(), error="")
    try:
        _build(job)
    except Exception as e:  # recorded on the job; the user sees the error in the list
        FinalBook.objects.filter(pk=job.pk).update(status=FinalBookStatus.FAILED, error=str(e)[:2000], finished_at=timezone.now())
        raise
    return FinalBook.objects.get(pk=job.pk)


def _build(job):
    root = safe_name(job.name, "FinalBook")
    revs, doc_count = _revisions(job, job.created_by)
    att_by_rev = {}
    for a in Attachment.objects.filter(document_revision__in=[r.id for r in revs]).order_by("-is_primary", "uploaded_at"):
        att_by_rev.setdefault(a.document_revision_id, []).append(a)
    used, manifest, missing, index_rows, n_files = set(), [], [], [], 0
    tmp = tempfile.NamedTemporaryFile(prefix="finalbook-", suffix=".zip", delete=False)
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            for r in revs:
                d = r.document
                folder = f"{root}/{safe_name(d.discipline.code if d.discipline else 'GENERAL')}/{safe_name(d.document_number)}_Rev{safe_name(r.revision_code)}"
                names = []
                for a in att_by_rev.get(r.id, []):
                    path = _unique(f"{folder}/{safe_name(a.original_filename, 'file')}", used)
                    try:
                        h = hashlib.sha256()
                        with storage.storage().open(a.storage_key, "rb") as src, zf.open(path, "w", force_zip64=True) as dst:
                            for chunk in iter(lambda: src.read(1024 * 1024), b""):
                                h.update(chunk)
                                dst.write(chunk)
                    except FileNotFoundError:
                        missing.append(f"{d.document_number} Rev {r.revision_code}: {a.original_filename}")
                        continue
                    digest = h.hexdigest()
                    if a.checksum and digest != a.checksum:
                        missing.append(f"{d.document_number} Rev {r.revision_code}: {a.original_filename} (checksum mismatch)")
                    manifest.append(f"{digest}  {path[len(root) + 1:]}")
                    names.append(os.path.basename(path))
                    n_files += 1
                index_rows.append([d.document_number, d.title, d.discipline.code if d.discipline else "",
                                   d.document_type.code if d.document_type else "", r.revision_code,
                                   r.issue_status.code if r.issue_status else "", r.review_result, str(r.revision_date or ""),
                                   len(names), "; ".join(names)])
            wb = Workbook(write_only=True)
            ws = wb.create_sheet("Index")
            ws.append(["Document Number", "Title", "Discipline", "Document Type", "Revision", "Status", "Review Result", "Revision Date", "Files",
                       "File Names"])
            for row in index_rows:
                ws.append(row)
            buf = io.BytesIO()
            wb.save(buf)
            zf.writestr(f"{root}/00-INDEX/MDR-index.xlsx", buf.getvalue())
            readme = (f"Final Book: {job.name}\nProject: {job.project.project_code} - {job.project.name}\nGenerated: {timezone.now():%Y-%m-%d %H:%M} UTC\n"
                      f"Documents: {len(index_rows)}  Files: {n_files}\nVerify: cd into this folder and run `sha256sum -c 00-INDEX/manifest-sha256.txt`\n")
            if missing:
                readme += "\nMissing or damaged files:\n" + "\n".join(missing) + "\n"
            zf.writestr(f"{root}/00-INDEX/README.txt", readme)
            zf.writestr(f"{root}/00-INDEX/manifest-sha256.txt", "\n".join(manifest) + "\n")
        tmp.close()
        h = hashlib.sha256()
        with open(tmp.name, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        size = os.path.getsize(tmp.name)
        key = f"{job.project_id}/final-books/{job.id.hex}.zip"
        with open(tmp.name, "rb") as fh:
            from django.core.files import File
            storage.storage().save(key, File(fh))
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
    with transaction.atomic():
        FinalBook.objects.filter(pk=job.pk).update(status=FinalBookStatus.READY, storage_key=key, file_size=size, checksum=h.hexdigest(),
                                                   document_count=len(index_rows), file_count=n_files, missing_files=missing,
                                                   finished_at=timezone.now())
        audit.record(action="final_book.built", entity_type="final_book", entity_id=job.id, actor=job.created_by, project=job.project,
                     metadata={"documents": len(index_rows), "files": n_files, "size": size, "missing": len(missing)})
        publish("final_book.ready", project=job.project, aggregate_type="final_book", aggregate_id=job.id,
                payload={"name": job.name, "created_by_id": str(job.created_by_id or "")})
    return doc_count
