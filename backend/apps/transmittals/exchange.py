"""Excel exports for transmittal and comment registers."""
import io

from django.http import HttpResponse
from openpyxl import Workbook

from apps.core.exceptions import DomainError
from apps.engineering.exchange import XLSX_MAX_ROWS, _safe


def xlsx_response(sheet, headers, rows, filename):
    wb = Workbook(write_only=True)
    ws = wb.create_sheet(sheet[:31])
    ws.append(headers)
    for r in rows:
        ws.append([_safe("" if c is None else c) for c in r])
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="{filename}.xlsx"'
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


REGISTER_HEADERS = ["transmittal_number", "type", "status", "sender", "recipient", "purpose", "subject", "issue_date", "response_due_date",
                    "documents", "sent_at", "received_at", "closed_at"]


def export_register(qs, filename):
    if qs.count() > XLSX_MAX_ROWS:
        raise DomainError(f"Too many rows for Excel export (limit {XLSX_MAX_ROWS}); add filters.", code="EXPORT_TOO_LARGE", status_code=413)
    dt = lambda v: v.strftime("%Y-%m-%d %H:%M") if v else ""  # noqa: E731
    rows = ([str(t), t.transmittal_type, t.status, t.sender_company.company_code, t.recipient_company.company_code, t.purpose.code, t.subject,
             t.issue_date or "", t.response_due_date or "", t.item_count, dt(t.sent_at), dt(t.received_at), dt(t.closed_at)] for t in qs.iterator(chunk_size=2000))
    return xlsx_response("Transmittals", REGISTER_HEADERS, rows, filename)
