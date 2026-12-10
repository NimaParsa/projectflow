"""Render a report as Excel, CSV or PDF. PDF uses WeasyPrint (Persian shaping) and degrades to a clear error when the native
libraries (Pango) are missing on the host - Excel/CSV always work."""
import codecs
import csv
import io
from pathlib import Path

from django.http import HttpResponse
from django.template.loader import render_to_string
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from apps.core.exceptions import DomainError
from apps.engineering.exchange import _safe

XLSX_MAX_ROWS = 50000
PDF_MAX_ROWS = 3000
FONT_DIR = Path(__file__).resolve().parent.parent / "transmittals" / "fonts"


def _resp(content, ctype, filename):
    resp = HttpResponse(content, content_type=ctype)
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


def xlsx(title, headers, rows, filename, meta=None):
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31].replace("/", "-")
    r0 = 1
    if meta:
        ws.cell(row=1, column=1, value=meta).font = Font(bold=True)
        r0 = 3
    for i, h in enumerate(headers, start=1):
        c = ws.cell(row=r0, column=i, value=h)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F4E79")
    n = 0
    for n, row in enumerate(rows, start=1):
        if n > XLSX_MAX_ROWS:
            raise DomainError(f"Too many rows for Excel (limit {XLSX_MAX_ROWS}); use CSV or add filters.", code="EXPORT_TOO_LARGE", status_code=413)
        for j, v in enumerate(row, start=1):
            ws.cell(row=r0 + n, column=j, value=_safe("" if v is None else (v if isinstance(v, (int, float)) else str(v))))
    ws.freeze_panes = ws.cell(row=r0 + 1, column=1)
    for col in ws.columns:
        width = max((len(str(c.value or "")) for c in list(col)[:200]), default=8)
        ws.column_dimensions[col[0].column_letter].width = min(max(width + 2, 8), 60)
    buf = io.BytesIO()
    wb.save(buf)
    return _resp(buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{filename}.xlsx")


def csv_(headers, rows, filename):
    buf = io.StringIO()
    buf.write(codecs.BOM_UTF8.decode("utf-8"))
    w = csv.writer(buf)
    w.writerow(headers)
    for row in rows:
        w.writerow([_safe("" if v is None else str(v)) for v in row])
    return _resp(buf.getvalue().encode("utf-8"), "text/csv; charset=utf-8", f"{filename}.csv")


def pdf_bytes(title, headers, rows, project, subtitle="", lang="fa"):
    try:
        from weasyprint import HTML
    except Exception as e:  # pragma: no cover - depends on the host's native libraries
        raise DomainError("PDF output is not available on this server (WeasyPrint/Pango missing). Use Excel or CSV.",
                          code="PDF_UNAVAILABLE", status_code=503, details={"pdf": [str(e)[:200]]})
    data = []
    for n, row in enumerate(rows, start=1):
        if n > PDF_MAX_ROWS:
            raise DomainError(f"Too many rows for PDF (limit {PDF_MAX_ROWS}); use Excel or add filters.", code="EXPORT_TOO_LARGE", status_code=413)
        data.append(["" if v is None else str(v) for v in row])
    html = render_to_string("reports/report.html", {
        "title": title, "subtitle": subtitle, "headers": headers, "rows": data, "project": project, "rtl": lang == "fa",
        "generated": timezone.localtime().strftime("%Y-%m-%d %H:%M"), "count": len(data),
        "font_pt": 7.5 if len(headers) <= 10 else 6.5 if len(headers) <= 15 else 5.5,
        "font_regular": (FONT_DIR / "Vazirmatn-Regular.ttf").as_uri(), "font_bold": (FONT_DIR / "Vazirmatn-Bold.ttf").as_uri()})
    try:
        return HTML(string=html, base_url=str(FONT_DIR)).write_pdf()
    except OSError as e:  # pragma: no cover
        raise DomainError("PDF output is not available on this server. Use Excel or CSV.", code="PDF_UNAVAILABLE", status_code=503,
                          details={"pdf": [str(e)[:200]]})


def pdf(title, headers, rows, filename, project, subtitle="", lang="fa"):
    return _resp(pdf_bytes(title, headers, rows, project, subtitle, lang), "application/pdf", f"{filename}.pdf")
