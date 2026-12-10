"""Transmittal PDF (A4, like the sample form). WeasyPrint is used because it shapes Persian/Arabic text and handles RTL
(HarfBuzz/Pango), which ReportLab does not do without extra reshaping libraries (DECISIONS.md #31)."""
import base64
import datetime
from pathlib import Path

from django.template.loader import render_to_string

from apps.engineering import storage

from .models import BrandingAsset
from .settings_store import get_settings

FONT_DIR = Path(__file__).resolve().parent / "fonts"


def _data_uri(asset):
    if asset is None:
        return None
    try:
        with storage.storage().open(asset.storage_key, "rb") as fh:
            raw = fh.read()
    except FileNotFoundError:
        return None
    return f"data:{asset.mime_type};base64,{base64.b64encode(raw).decode()}"


def _fmt(d):
    return d or "—"


def context(transmittal, snap):
    project = transmittal.project
    cfg = get_settings(project)
    assets = {a.kind + ("" if a.kind != "signature" else f":{a.user_id}"): a for a in BrandingAsset.objects.filter(project=project)}
    sender = snap.get("sender_user") or {}
    signature = assets.get(f"signature:{sender.get('id')}") if sender.get("id") else None
    issued = transmittal.status not in ("draft", "ready")
    client = snap["project"].get("client")
    recipient_label = "RECEIVED BY (CLIENT)" if snap.get("recipient_role") in ("owner", "pmc") else "RECEIVED BY"
    footer_parts = [x for x in (sender.get("name"), sender.get("phone"), sender.get("email"), cfg["footer_website"]) if x]
    return {
        "s": snap, "title": cfg["pdf_title"] or "DOCUMENT TRANSMITTAL",
        "subtitle": ", ".join(x for x in (snap["project"]["name"], client) if x),
        "number": snap["transmittal_number"] or "DRAFT", "date": _fmt(snap["issue_date"]),
        "to": snap["recipient_company"]["name"], "from": sender.get("name") or snap["sender_company"]["name"],
        "attention": snap["attention"] or (snap.get("recipient_user") or {}).get("name") or "—",
        "purpose": snap["purpose"]["name"], "discipline": snap["discipline"] or "—",
        "rev_description": snap["purpose"]["issue_description"] or snap["purpose"]["name"],
        "remarks": snap["message"] or "—", "draft": not issued,
        "logo_left": _data_uri(assets.get("logo_left")), "logo_right": _data_uri(assets.get("logo_right")),
        "signature": _data_uri(signature) if issued else None,
        "issued_line": f"{sender.get('name') or ''} — {_fmt(snap['issue_date'])}" if issued else "Name / Date",
        "recipient_label": recipient_label, "footer_left": snap["project"]["name"], "footer_right": " | ".join(footer_parts),
        "font_regular": (FONT_DIR / "Vazirmatn-Regular.ttf").as_uri(), "font_bold": (FONT_DIR / "Vazirmatn-Bold.ttf").as_uri(),
        "generated": datetime.date.today().isoformat(),
    }


def render_pdf(transmittal, snap):
    from apps.core.exceptions import DomainError
    try:
        from weasyprint import HTML  # imported lazily: heavy native dependency, only needed here
    except Exception as e:  # pragma: no cover - host without Pango (e.g. some shared hosts / Windows without GTK)
        raise DomainError("PDF output is not available on this server (WeasyPrint/Pango missing).", code="PDF_UNAVAILABLE", status_code=503,
                          details={"pdf": [str(e)[:200]]})
    html = render_to_string("transmittals/transmittal.html", context(transmittal, snap))
    try:
        return HTML(string=html, base_url=str(FONT_DIR)).write_pdf()
    except OSError as e:  # pragma: no cover
        raise DomainError("PDF output is not available on this server.", code="PDF_UNAVAILABLE", status_code=503, details={"pdf": [str(e)[:200]]})
