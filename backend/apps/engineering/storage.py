"""Secure attachment storage. Location-independent: the DB keeps only a random relative key."""
import hashlib
import importlib
import mimetypes
import os
import uuid

from django.conf import settings
from django.core.files.storage import storages
from django.utils import timezone

from apps.core.exceptions import DomainError

from .defaults import BLOCKED_EXTENSIONS

MAGIC = {"pdf": [b"%PDF"], "png": [b"\x89PNG"], "jpg": [b"\xff\xd8"], "jpeg": [b"\xff\xd8"],
         "zip": [b"PK"], "docx": [b"PK"], "xlsx": [b"PK"], "pptx": [b"PK"]}


def storage():
    return storages["attachments"]


def new_key(project_id):
    return f"{project_id}/{timezone.now():%Y/%m}/{uuid.uuid4().hex}"


def extension(filename):
    return os.path.splitext(filename)[1].lower().lstrip(".")


def clean_filename(name):
    base = os.path.basename((name or "").replace("\\", "/")).strip().replace("\x00", "")
    if not base or base in (".", ".."):
        raise DomainError("Invalid file name.", details={"file": ["Invalid file name."]})
    return base[:255]


def validate_upload(upload, att_settings, type_extensions=None):
    name = clean_filename(upload.name)
    ext = extension(name)
    if not ext or ext in BLOCKED_EXTENSIONS:
        raise DomainError("This file type is not allowed.", details={"file": [f"Extension '.{ext}' is not allowed."]}, code="FILE_TYPE_NOT_ALLOWED")
    allowed = {e.lower() for e in (type_extensions or att_settings["allowed_extensions"])}
    if ext not in allowed:
        raise DomainError("This file type is not allowed.", details={"file": [f"Allowed: {sorted(allowed)}"]}, code="FILE_TYPE_NOT_ALLOWED")
    limit = min(att_settings["max_file_size_mb"], settings.ATTACHMENT_MAX_MB) * 1024 * 1024
    if upload.size > limit:
        raise DomainError("File is too large.", details={"file": [f"Maximum size is {limit // (1024 * 1024)} MB."]}, code="FILE_TOO_LARGE", status_code=413)
    if upload.size == 0:
        raise DomainError("File is empty.", details={"file": ["File is empty."]})
    head = upload.read(8)
    upload.seek(0)
    if ext in MAGIC and not any(head.startswith(m) for m in MAGIC[ext]):
        raise DomainError("File content does not match its extension.", details={"file": [f"Content is not a valid .{ext} file."]}, code="FILE_CONTENT_MISMATCH")
    return name, ext


def scan(upload):
    """Antivirus integration point: configure ATTACHMENT_SCANNER=dotted.path.to.callable (raises on infection)."""
    path = getattr(settings, "ATTACHMENT_SCANNER", "")
    if not path:
        return
    module, _, func = path.rpartition(".")
    getattr(importlib.import_module(module), func)(upload)
    upload.seek(0)


def checksum(upload):
    h = hashlib.sha256()
    for chunk in upload.chunks():
        h.update(chunk)
    upload.seek(0)
    return h.hexdigest()


def guess_mime(filename):
    return mimetypes.guess_type(filename)[0] or "application/octet-stream"


def save(project_id, upload):
    key = new_key(project_id)
    storage().save(key, upload)  # key is random, so the name is never altered
    return key


def delete_quietly(key):
    try:
        storage().delete(key)
    except Exception:
        pass
