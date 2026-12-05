"""Creating notifications (called from outbox consumers) and delivering e-mails."""
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.projects.models import ProjectMembership

from . import catalog
from .models import EmailStatus, Notification, NotificationPreference

log = logging.getLogger(__name__)


def _can_see_project(user, project):
    if project is None or user.is_superuser:
        return True
    return ProjectMembership.objects.effective().filter(user=user, project=project).exists()


def notify(recipients, ntype, *, project=None, params=None, entity_type="", entity_id=None, link="", event=None):
    """Project-aware and permission-aware: inactive users, users without access to the project and users who muted the type are
    skipped. One notification per (event, recipient, type), so a retried event never notifies twice."""
    made = []
    seen = set()
    email_on = getattr(settings, "NOTIFICATION_EMAIL_ENABLED", False)
    for user in recipients:
        if user is None or user.id in seen or not user.is_active:
            continue
        seen.add(user.id)
        if not _can_see_project(user, project):
            continue
        pref = NotificationPreference.objects.filter(user=user).first()
        if pref and ntype in (pref.muted_types or []):
            continue
        title, message = catalog.render(ntype, getattr(user, "preferred_language", "fa"), params)
        wants_mail = email_on and bool(user.email) and (pref is None or pref.email_enabled)
        try:
            with transaction.atomic():
                n = Notification.objects.create(
                    project=project, recipient=user, notification_type=ntype, title=title, message=message, entity_type=entity_type,
                    entity_id=entity_id, link=link, event_id=getattr(event, "id", None),
                    email_status=EmailStatus.PENDING if wants_mail else EmailStatus.NONE)
        except IntegrityError:   # duplicate delivery of the same event
            continue
        made.append(n)
    if any(n.email_status == EmailStatus.PENDING for n in made):
        transaction.on_commit(_kick_mail)
    return made


def _kick_mail():
    try:
        from .tasks import send_pending_emails
        send_pending_emails.delay()
    except Exception:
        log.warning("Could not enqueue e-mail delivery; the periodic job will retry.", exc_info=True)


def send_pending(limit=200):
    """Deliver pending/failed e-mails (max 5 attempts each). Returns the number sent."""
    sent = 0
    base = getattr(settings, "APP_BASE_URL", "").rstrip("/")
    qs = Notification.objects.filter(email_status__in=[EmailStatus.PENDING, EmailStatus.FAILED], email_attempts__lt=5).select_related("recipient")[:limit]
    for n in qs:
        body = n.message + (f"\n\n{base}{n.link}" if base and n.link else "")
        try:
            send_mail(n.title, body, None, [n.recipient.email], fail_silently=False)
            n.email_status, n.email_error = EmailStatus.SENT, ""
            sent += 1
        except Exception as e:  # SMTP errors: keep for retry
            n.email_status, n.email_error = EmailStatus.FAILED, str(e)[:500]
        n.email_attempts += 1
        n.save(update_fields=["email_status", "email_error", "email_attempts"])
    return sent


def mark_read(user, ids=None):
    qs = Notification.objects.filter(recipient=user, is_read=False)
    if ids is not None:
        qs = qs.filter(id__in=ids)
    return qs.update(is_read=True, read_at=timezone.now())
