"""Audit recording. Called from application services inside the same DB transaction as the change."""
import datetime
import decimal
import uuid

from django.conf import settings

from .models import AuditLog

SENSITIVE_PARTS = ("password", "token", "secret", "authorization", "access", "refresh")


def _json_safe(value):
    if isinstance(value, (uuid.UUID, datetime.date, datetime.datetime, decimal.Decimal)):
        return str(value)
    if isinstance(value, dict):
        return {k: ("***" if any(p in str(k).lower() for p in SENSITIVE_PARTS) else _json_safe(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    return value


def snapshot(obj, fields):
    """JSON-safe dict of selected fields; FK fields are stored by id."""
    out = {}
    for f in fields:
        field = obj._meta.get_field(f)
        out[f] = getattr(obj, field.attname) if field.is_relation else getattr(obj, f)
    return _json_safe(out)


def client_ip(request):
    if request is None:
        return None
    if getattr(settings, "TRUST_X_FORWARDED_FOR", False):
        fwd = request.META.get("HTTP_X_FORWARDED_FOR")
        if fwd:
            return fwd.split(",")[0].strip() or None
    return request.META.get("REMOTE_ADDR") or None


def record(*, action, entity_type, entity_id=None, actor=None, project=None, company=None,
           old=None, new=None, metadata=None, request=None):
    if company is None and actor is not None:
        company = getattr(actor, "company", None)
    return AuditLog.objects.create(
        project=project,
        actor=actor if (actor is not None and actor.is_authenticated) else None,
        company=company,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        ip_address=client_ip(request),
        user_agent=(request.META.get("HTTP_USER_AGENT", "")[:500] if request is not None else ""),
        old_values=_json_safe(old) if old is not None else None,
        new_values=_json_safe(new) if new is not None else None,
        metadata=_json_safe(metadata or {}),
    )
