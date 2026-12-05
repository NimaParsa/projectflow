"""MDR import/export: Excel/CSV reading, Jalali-aware date parsing, validation (dry run) and execution."""
import codecs
import csv
import datetime
import io
import re
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse, StreamingHttpResponse
from openpyxl import Workbook, load_workbook

from apps.core.exceptions import DomainError
from apps.projects.models import ProjectCompany

from . import numbering, services
from .models import Discipline, Document, DocumentStatus, DocumentType, ProjectPackage

# ------------------------------------------------------------------ dates
def jalali_to_gregorian(jy, jm, jd):
    jy += 1595
    days = -355668 + 365 * jy + (jy // 33) * 8 + ((jy % 33) + 3) // 4 + jd + ((jm - 1) * 31 if jm < 7 else (jm - 7) * 30 + 186)
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    gy += int((days - 1) / 365)
    if days > 365:
        days = (days - 1) % 365
    gd = days + 1
    leap = (gy % 4 == 0 and gy % 100 != 0) or gy % 400 == 0
    months = [0, 31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    gm = 0
    while gm < 13 and gd > months[gm]:
        gd -= months[gm]
        gm += 1
    return gy, gm, gd


DATE_RE = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$")
PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def parse_date(value):
    """Accepts date objects, YYYY-MM-DD / YYYY/MM/DD (Gregorian) and Jalali dates (year 1300-1500), Persian digits included."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    m = DATE_RE.match(str(value).strip().translate(PERSIAN_DIGITS))
    if not m:
        raise ValueError("Use YYYY-MM-DD (Gregorian) or YYYY/MM/DD (Jalali).")
    y, mo, d = (int(x) for x in m.groups())
    if 1300 <= y <= 1500:
        if not (1 <= mo <= 12 and 1 <= d <= (31 if mo <= 6 else 30 if mo <= 11 else 30)):
            raise ValueError("Invalid Jalali date.")
        y, mo, d = jalali_to_gregorian(y, mo, d)
    try:
        return datetime.date(y, mo, d)
    except ValueError:
        raise ValueError("Invalid date.")


# ------------------------------------------------------------------ reading files
ARABIC_TO_PERSIAN = str.maketrans("يك", "یک")  # Arabic yeh/kaf (common in legacy Windows files) -> Persian forms, so search works


def _norm(v):
    if v is None:
        return ""
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.date() if isinstance(v, datetime.datetime) else v
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip().translate(ARABIC_TO_PERSIAN)


def load_table(fileobj, filename, sheet=None):
    """Returns {"sheets": [...], "sheet": name, "headers": [...], "rows": [(row_number, [values])]}. Row 1 holds the headers."""
    limit = settings.IMPORT_MAX_ROWS
    name = filename.lower()
    if name.endswith(".xlsx"):
        wb = load_workbook(fileobj, read_only=True, data_only=True)
        sheets = wb.sheetnames
        ws = wb[sheet] if sheet else wb[sheets[0]]
        raw = ((i, [_norm(c) for c in row]) for i, row in enumerate(ws.iter_rows(values_only=True), start=1))
        sheet = ws.title
    elif name.endswith(".csv"):
        data = fileobj.read()
        for enc in ("utf-8-sig", "cp1256", "latin-1"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        sample = text[:4096]
        delim = max(",;\t", key=sample.count)
        raw = ((i, [_norm(c) for c in row]) for i, row in enumerate(csv.reader(io.StringIO(text), delimiter=delim), start=1))
        sheets, sheet = ["CSV"], "CSV"
    else:
        raise DomainError("Only .xlsx and .csv files are supported.", details={"file": ["Only .xlsx and .csv files are supported."]})
    headers, rows = [], []
    for i, row in raw:
        if i == 1:
            headers = [str(h) for h in row]
            continue
        if any(c != "" for c in row):
            rows.append((i, row))
            if len(rows) > limit:
                raise DomainError(f"Too many rows (limit {limit}). Split the file.", code="IMPORT_TOO_LARGE", status_code=413)
    return {"sheets": sheets, "sheet": sheet, "headers": headers, "rows": rows}


# ------------------------------------------------------------------ import
FIELDS = ["document_number", "title", "discipline", "document_type", "package", "originator_company", "responsible_company",
          "planned_date", "forecast_date", "actual_date", "document_priority", "document_weight", "revision_code", "status", "lifecycle_status"]
REQUIRED = ["document_number", "title"]  # discipline, document_type and both companies are optional on import
MODES = ("create", "update", "upsert")
MAX_ERRORS = 1000


CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
# Codes the import can create on the fly (after one confirmation): kind -> (model, field label, max code length)
AUTO_CODES = {"discipline": (Discipline, "Discipline", 16), "document_type": (DocumentType, "Document type", 32)}


class NewCode:
    """Placeholder for a discipline / document type that the import will create before the rows are applied."""

    def __init__(self, kind, code):
        self.kind, self.code, self.id, self.discipline_id = kind, code, None, None


class _Ctx:
    def __init__(self, project, create_missing=False):
        self.project = project
        self.create_missing = create_missing
        self.disc = {d.code.lower(): d for d in Discipline.objects.filter(project=project, is_active=True)}
        self.types = {t.code.lower(): t for t in DocumentType.objects.filter(project=project, is_active=True)}
        self.inactive = {
            "discipline": set(Discipline.objects.filter(project=project, is_active=False).values_list("code", flat=True)),
            "document_type": set(DocumentType.objects.filter(project=project, is_active=False).values_list("code", flat=True)),
        }
        self.inactive = {k: {c.lower() for c in v} for k, v in self.inactive.items()}
        self.missing = {"discipline": {}, "document_type": {}}  # kind -> {code_lower: {"code", "rows"}}
        self.pkgs = {p.code.lower(): p for p in ProjectPackage.objects.filter(project=project, is_active=True)}
        self.status = {s.code.lower(): s for s in DocumentStatus.objects.filter(project=project, is_active=True)}
        links = ProjectCompany.objects.filter(project=project, is_active=True, company__is_active=True).select_related("company")
        self.companies = {l.company.company_code.lower(): l.company for l in links}
        self.package_scope = services.get_settings(project)["numbering_scope"] == "package"
        self.existing = {}
        for d in Document.objects.filter(project=project).only("id", "document_number", "number_scope_key"):
            self.existing[(d.number_scope_key, d.document_number.lower())] = d.id
        self.rule = numbering.active_rule(project)


def _pick(table, value, label, errors, field, required=False):
    if value == "":
        if required:
            errors.append((field, f"{label} is required."))
        return None
    hit = table.get(str(value).lower())
    if hit is None:
        errors.append((field, f"Unknown {label.lower()} '{value}'."))
    return hit


def _pick_code(ctx, kind, value, errors):
    """Like _pick for disciplines / document types, but an unknown (well-formed) code is collected as a missing code and,
    when the user confirmed creating missing codes, returns a NewCode placeholder instead of an error."""
    table = ctx.disc if kind == "discipline" else ctx.types
    _, label, max_len = AUTO_CODES[kind]
    if value == "":
        return None
    code = str(value).strip()
    key = code.lower()
    hit = table.get(key)
    if hit is not None:
        return hit
    if key in ctx.inactive[kind]:
        errors.append((kind, f"{label} '{code}' is inactive. Reactivate it in the project settings."))
        return None
    if len(code) > max_len or not CODE_RE.match(code):
        errors.append((kind, f"Unknown {label.lower()} '{code}' (not a valid code: letters, digits, . - _ and max {max_len} characters)."))
        return None
    entry = ctx.missing[kind].setdefault(key, {"code": code, "rows": 0})
    entry["rows"] += 1
    if ctx.create_missing:
        return NewCode(kind, entry["code"])
    errors.append((kind, f"Unknown {label.lower()} '{code}'."))
    return None


def _plan_row(ctx, row, mode, seen):
    """Validate one mapped row. Returns (plan_or_None, [(field, message)])."""
    errors = []
    g = lambda f: row.get(f, "")  # noqa: E731
    number = str(g("document_number")).strip()
    disc = _pick_code(ctx, "discipline", g("discipline"), errors)
    dtype = _pick_code(ctx, "document_type", g("document_type"), errors)
    pkg = _pick(ctx.pkgs, g("package"), "Package", errors, "package")
    orig = _pick(ctx.companies, g("originator_company"), "Company", errors, "originator_company")
    resp = _pick(ctx.companies, g("responsible_company"), "Company", errors, "responsible_company")
    status = _pick(ctx.status, g("status"), "Status", errors, "status")
    title = str(g("title")).strip()
    if mode != "update" and not title:
        errors.append(("title", "Title is required."))
    data = {}
    for f in ("planned_date", "forecast_date", "actual_date"):
        try:
            v = parse_date(g(f))
            if f in row and v is not None:
                data[f] = v
        except ValueError as e:
            errors.append((f, str(e)))
    prio = str(g("document_priority")).strip().lower()
    if prio:
        if prio in ("low", "normal", "high", "critical"):
            data["document_priority"] = prio
        else:
            errors.append(("document_priority", "Use low, normal, high or critical."))
    life = str(g("lifecycle_status")).strip().lower()
    if life:
        if life in ("active", "on_hold", "cancelled", "archived"):
            data["lifecycle_status"] = life
        else:
            errors.append(("lifecycle_status", "Use active, on_hold, cancelled or archived."))
    w = str(g("document_weight")).strip()
    if w:
        try:
            data["document_weight"] = Decimal(w)
            if data["document_weight"] < 0:
                raise InvalidOperation
        except InvalidOperation:
            errors.append(("document_weight", "Weight must be a non-negative number."))

    key = (str(pkg.id) if (ctx.package_scope and pkg) else "", number.lower())
    exists_id = ctx.existing.get(key) if number else None
    if number and key in seen:
        errors.append(("document_number", f"Duplicate document number in file (first seen on row {seen[key]})."))
    action = mode
    if mode == "upsert":
        action = "update" if exists_id else "create"
    if not number:
        errors.append(("document_number", "Document number is required."))
    elif action == "create":
        if exists_id:
            errors.append(("document_number", "A document with this number already exists (use update or upsert mode)."))
    elif not exists_id:
        errors.append(("document_number", "Document not found."))
    if errors:
        return None, errors
    seen[key] = row.get("_row")
    full = {"title": title, **data}
    if disc: full["discipline"] = disc
    if dtype: full["document_type"] = dtype
    if orig: full["originator_company"] = orig
    if resp: full["responsible_company"] = resp
    if pkg or g("package") == "":
        full["package"] = pkg
    if number:
        full["document_number"] = number
    if action == "update":
        full = {k: v for k, v in full.items() if not (k == "title" and not title) and k != "document_number"}
    return {"action": action, "data": full, "status": status, "revision_code": str(g("revision_code")).strip(), "doc_id": exists_id}, []


def _mapped_rows(table, mapping):
    cols = {h: i for i, h in enumerate(table["headers"])}
    idx = {}
    for field, col in mapping.items():
        if field not in FIELDS:
            raise DomainError(f"Unknown target field '{field}'.", details={"mapping": [f"Unknown field {field}"]})
        if col not in cols:
            raise DomainError(f"Column '{col}' not found in the sheet.", details={"mapping": [f"Column '{col}' not found"]})
        idx[field] = cols[col]
    for rownum, values in table["rows"]:
        row = {f: (values[i] if i < len(values) else "") for f, i in idx.items()}
        row["_row"] = rownum
        yield rownum, row


def validate_mapping(mapping, mode):
    if mode not in MODES:
        raise DomainError("Invalid import mode.", details={"mode": [f"Use one of {list(MODES)}"]})
    if not isinstance(mapping, dict) or not mapping:
        raise DomainError("Column mapping is required.", details={"mapping": ["Map at least one column."]})
    need = REQUIRED if mode != "update" else ["document_number"]
    missing = [f for f in need if f not in mapping]
    if missing:
        raise DomainError("Required fields are not mapped.", details={"mapping": [f"Map these fields: {missing}"]})


def dry_run(project, table, mapping, mode, create_missing=False):
    """Validates every row. Unknown discipline / document type codes are listed in summary["missing_codes"]; with
    create_missing=True they are not errors and execute() creates them first."""
    ctx, seen, errors, counts = _Ctx(project, create_missing), {}, [], {"create": 0, "update": 0}
    plans = []
    for rownum, row in _mapped_rows(table, mapping):
        plan, errs = _plan_row(ctx, row, mode, seen)
        if errs:
            errors.extend({"row": rownum, "field": f, "message": m} for f, m in errs)
        else:
            counts[plan["action"]] += 1
            plans.append((rownum, plan))
    missing = {kind: sorted(v.values(), key=lambda e: e["code"].lower()) for kind, v in ctx.missing.items()}
    summary = {"rows": len(table["rows"]), **counts, "errors": len(errors), "errors_truncated": len(errors) > MAX_ERRORS,
               "missing_codes": missing, "create_missing": bool(create_missing)}
    return plans, errors[:MAX_ERRORS], summary


def _create_missing_codes(project, missing, actor, request):
    """Creates the confirmed missing disciplines / document types (name = code; edit later in the project settings)."""
    created = {}
    for kind, entries in missing.items():
        model = AUTO_CODES[kind][0]
        for e in entries:
            obj = services.config_create(actor=actor, project=project, model=model, data={"code": e["code"], "name": e["code"]}, request=request)
            created[(kind, e["code"].lower())] = obj
    return created


def execute(project, table, mapping, mode, actor, request=None, create_missing=False):
    """All-or-nothing: re-validates, then (optionally) creates missing codes and applies every row in a single transaction."""
    plans, errors, summary = dry_run(project, table, mapping, mode, create_missing)
    if errors:
        return summary, errors, False
    with transaction.atomic():
        created = _create_missing_codes(project, summary["missing_codes"], actor, request) if create_missing else {}
        for _, plan in plans:
            for field in ("discipline", "document_type"):
                v = plan["data"].get(field)
                if isinstance(v, NewCode):
                    plan["data"][field] = created[(v.kind, v.code.lower())]
        for rownum, plan in plans:
            try:
                if plan["action"] == "create":
                    services.create_document(actor=actor, project=project, data=dict(plan["data"]), revision_code=plan["revision_code"] or None,
                                             request=request, allow_manual=True, enforce_metadata=False, initial_status=plan["status"])
                else:
                    doc = Document.objects.select_related("project").get(pk=plan["doc_id"])
                    services.update_document(actor=actor, document=doc, data=dict(plan["data"]), request=request)
            except DomainError as e:
                raise DomainError(f"Row {rownum}: {e.message}", details=e.details, code=e.code, status_code=e.status_code)
    summary["codes_created"] = {kind: len(v) for kind, v in summary["missing_codes"].items()} if create_missing else {}
    return summary, [], True


# ------------------------------------------------------------------ export
EXPORT_HEADERS = ["Document Number", "Title", "Discipline", "Document Type", "Package", "Originator", "Responsible Company", "Current Revision",
                  "Current Status", "Priority", "Weight", "Planned Date", "Forecast Date", "Actual Date", "Lifecycle", "Overdue", "Updated At"]
XLSX_MAX_ROWS = 50000


def _export_row(d, today):
    due = d.forecast_date or d.planned_date
    overdue = bool(due and d.actual_date is None and d.lifecycle_status == "active" and due < today and not (d.current_status and d.current_status.is_terminal))
    return [d.document_number, d.title, d.discipline.code if d.discipline else "", d.document_type.code if d.document_type else "",
            d.package.code if d.package else "",
            d.originator_company.company_code if d.originator_company else "", d.responsible_company.company_code if d.responsible_company else "",
            d.current_revision.revision_code if d.current_revision else "", d.current_status.code if d.current_status else "",
            d.document_priority, str(d.document_weight), d.planned_date or "", d.forecast_date or "", d.actual_date or "", d.lifecycle_status,
            "yes" if overdue else "no", d.updated_at.strftime("%Y-%m-%d %H:%M")]


def _safe(cell):
    """Neutralize spreadsheet formula injection for text that starts with = + - @ (keeps ISO dates and plain numbers)."""
    if isinstance(cell, str) and cell[:1] in ("=", "+", "-", "@") and not re.match(r"^-?\d+(\.\d+)?$", cell):
        return "'" + cell
    return cell


def export_csv(qs, filename):
    today = datetime.date.today()

    class Echo:
        def write(self, v): return v

    writer = csv.writer(Echo())

    def rows():
        yield codecs.BOM_UTF8.decode("utf-8") + writer.writerow(EXPORT_HEADERS)
        for d in qs.iterator(chunk_size=2000):
            yield writer.writerow([_safe(c) for c in _export_row(d, today)])

    resp = StreamingHttpResponse(rows(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{filename}.csv"'
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


def export_xlsx(qs, filename):
    if qs.count() > XLSX_MAX_ROWS:
        raise DomainError(f"Too many rows for Excel export (limit {XLSX_MAX_ROWS}); use CSV or add filters.", code="EXPORT_TOO_LARGE", status_code=413)
    today = datetime.date.today()
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("MDR")
    ws.append(EXPORT_HEADERS)
    for d in qs.iterator(chunk_size=2000):
        ws.append([_safe(c) for c in _export_row(d, today)])
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="{filename}.xlsx"'
    resp["X-Content-Type-Options"] = "nosniff"
    return resp
