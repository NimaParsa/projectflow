"""Report catalog (Blueprint 16.5). Every report = permission(s) + headers + a row generator; the renderer turns it into Excel, CSV or PDF.
Rows always come from the same permission-aware selectors as the screens, so exports never show more than the user can see."""
import datetime

from django.db.models import Q
from django.utils import timezone

from apps.engineering.exchange import EXPORT_HEADERS as MDR_HEADERS, _export_row as mdr_row
from apps.engineering.selectors import overdue_q, revisions_for
from apps.projects.policy import has_permission

from .progress import filtered_documents, progress_breakdown, s_curve

D = lambda v: v.isoformat() if v else ""  # noqa: E731
DT = lambda v: timezone.localtime(v).strftime("%Y-%m-%d %H:%M") if v else ""  # noqa: E731


class Report:
    def __init__(self, key, title, title_fa, group, perms, headers, rows, filters=("discipline", "package", "document_type", "responsible_company")):
        self.key, self.title, self.title_fa, self.group, self.perms, self.headers, self.rows, self.filters = \
            key, title, title_fa, group, perms, headers, rows, filters

    def allowed(self, user, project):
        return all(has_permission(user, project.id, p) for p in self.perms)

    def describe(self):
        return {"key": self.key, "title": self.title, "title_fa": self.title_fa, "group": self.group, "filters": list(self.filters)}


# ------------------------------------------------------------------ engineering
def _mdr(user, project, p):
    today = datetime.date.today()
    for d in filtered_documents(user, project, p).iterator(chunk_size=2000):
        yield mdr_row(d, today)


def _mdr_grouped(field):
    def rows(user, project, p):
        today = datetime.date.today()
        qs = filtered_documents(user, project, p).order_by(f"{field}__code", "document_number")
        for d in qs.iterator(chunk_size=2000):
            g = getattr(d, field)
            yield [g.code if g else "—", *mdr_row(d, today)]
    return rows


def _status_report(user, project, p):
    from collections import Counter
    docs = filtered_documents(user, project, p)
    c = Counter(docs.values_list("discipline__code", "current_status__code"))
    statuses = sorted({s or "—" for _, s in c})
    for disc in sorted({d or "—" for d, _ in c}):
        counts = [c.get((None if disc == "—" else disc, None if s == "—" else s), 0) for s in statuses]
        yield [disc, *[f"{s}: {n}" for s, n in zip(statuses, counts) if n], sum(counts)]


def _revision_history(user, project, p):
    docs = filtered_documents(user, project, p).values("id")
    qs = revisions_for(user, project).filter(document_id__in=docs).order_by("document__document_number", "revision_sequence")
    for r in qs.iterator(chunk_size=2000):
        yield [r.document.document_number, r.document.title, r.revision_code, r.revision_type, r.issue_status.code if r.issue_status else "",
               r.review_result, D(r.revision_date), DT(r.submitted_at), DT(r.closed_at),
               (r.created_by.get_full_name() or r.created_by.username) if r.created_by else "", r.change_summary or r.description]


def _overdue(user, project, p):
    today = timezone.localdate()
    for d in filtered_documents(user, project, p).filter(overdue_q(today)).order_by("planned_date").iterator(chunk_size=2000):
        due = d.forecast_date or d.planned_date
        yield [d.document_number, d.title, d.discipline.code if d.discipline else "", d.responsible_company.company_code if d.responsible_company else "",
               d.current_revision.revision_code if d.current_revision else "", d.current_status.code if d.current_status else "",
               D(d.planned_date), D(d.forecast_date), (today - due).days if due else ""]


def _progress(user, project, p):
    b = progress_breakdown(filtered_documents(user, project, p))
    yield ["TOTAL", "", b["documents"], b["overall"]]
    for dim, key in (("Discipline", "by_discipline"), ("Package", "by_package"), ("Document type", "by_document_type"), ("Company", "by_company")):
        for g in b[key]:
            yield [dim, f"{g['code']} {'' if g['name'] == g['code'] else g['name']}".strip(), g["count"], g["progress"]]


def _scurve(user, project, p):
    for pt in s_curve(filtered_documents(user, project, p))["points"]:
        yield [pt["month"], pt["planned"], pt["forecast"], "" if pt["actual"] is None else pt["actual"]]


# ------------------------------------------------------------------ transmittals & comments
def _transmittals(kind=None):
    def rows(user, project, p):
        from apps.transmittals.selectors import transmittals_for
        qs = transmittals_for(user, project).order_by("-created_at")
        if kind:
            qs = qs.filter(transmittal_type=kind)
        if p.get("discipline"):
            qs = qs.filter(discipline_id__in=p["discipline"].split(","))
        for t in qs.iterator(chunk_size=2000):
            yield [str(t), t.transmittal_type, t.status, t.sender_company.company_code, t.recipient_company.company_code, t.purpose.code, t.subject,
                   D(t.issue_date), D(t.response_due_date), t.item_count, DT(t.sent_at), DT(t.received_at), DT(t.closed_at)]
    return rows


TR_HEADERS = ["transmittal_number", "type", "status", "sender", "recipient", "purpose", "subject", "issue_date", "response_due_date", "documents",
              "sent_at", "received_at", "closed_at"]


def _comments(outstanding=False):
    def rows(user, project, p):
        from apps.comments.models import OUTSTANDING
        from apps.comments.selectors import comments_for
        from apps.comments.views import _export_rows
        qs = comments_for(user, project).order_by("sheet__document_revision__document__document_number", "comment_number")
        if outstanding:
            qs = qs.filter(resolution_status__in=OUTSTANDING, carried_to__isnull=True)
        if p.get("discipline"):
            qs = qs.filter(Q(discipline_id__in=p["discipline"].split(",")) | Q(sheet__document_revision__document__discipline_id__in=p["discipline"].split(",")))
        yield from _export_rows(qs.iterator(chunk_size=2000))
    return rows


CM_HEADERS = ["sheet", "document", "revision", "reviewer", "number", "type", "priority", "discipline", "page", "drawing_ref", "comment", "response",
              "status", "responded_by", "responded_at", "resolved_at", "carried_from"]


# ------------------------------------------------------------------ TQ
def _tq(overdue=False):
    def rows(user, project, p):
        from apps.tq.selectors import tqs_for
        from apps.tq.services import overdue_q as tq_overdue
        from apps.tq.views import export_rows
        qs = tqs_for(user, project).order_by("tq_number")
        if overdue:
            qs = qs.filter(tq_overdue(timezone.localdate()))
        if p.get("discipline"):
            qs = qs.filter(discipline_id__in=p["discipline"].split(","))
        yield from export_rows(qs)
    return rows


# ------------------------------------------------------------------ procurement
def _materials(user, project, p):
    from apps.procurement.selectors import materials_with_totals
    for m in materials_with_totals(project).order_by("material_code").iterator(chunk_size=2000):
        yield [m.material_code, m.description, m.material_type, m.tag_number, m.discipline.code if m.discipline else "", m.unit, m.quantity,
               m.mto_quantity, m.requested_quantity, m.package.package_number if m.package else "", m.status]


def _mrs(user, project, p):
    from apps.procurement.models import MaterialRequisition
    for m in MaterialRequisition.objects.filter(project=project).select_related("discipline", "package").order_by("mr_number", "revision_code"):
        yield [m.mr_number, m.revision_code, m.title, m.discipline.code if m.discipline else "", m.package.package_number if m.package else "",
               m.status, m.review_result, D(m.requested_date), D(m.required_date), m.items.count()]


def _pos(user, project, p):
    from apps.procurement.selectors import pos_for
    for o in pos_for(user, project).order_by("po_number"):
        yield [o.po_number, o.title, o.vendor.name, o.purchase_package.package_number if o.purchase_package else "", o.status, D(o.issue_date),
               D(o.delivery_date), D(o.forecast_delivery_date), D(o.actual_delivery_date)]


def _vdrl(user, project, p):
    from apps.procurement.selectors import vdrl_for
    for v in vdrl_for(user, project):
        yield [v.vendor_document_number, v.document_title, v.vendor.name, v.purchase_order.po_number if v.purchase_order else "",
               v.document_type.code if v.document_type else "", D(v.planned_submission_date), D(v.actual_submission_date), v.status, v.review_result,
               v.document.current_revision.revision_code if v.document and v.document.current_revision else ""]


# ------------------------------------------------------------------ audit
def _audit(user, project, p):
    from apps.audit.models import AuditLog
    qs = AuditLog.objects.filter(project=project).select_related("actor").order_by("-timestamp")
    if p.get("date_from"):
        qs = qs.filter(timestamp__date__gte=p["date_from"])
    if p.get("date_to"):
        qs = qs.filter(timestamp__date__lte=p["date_to"])
    for a in qs[:50000].iterator(chunk_size=2000):
        yield [DT(a.timestamp), a.actor.username if a.actor else "system", a.action, a.entity_type, str(a.entity_id or ""), a.ip_address or ""]


DOC = ("report.view", "document.view")
ENG_FILTERS = ("discipline", "package", "document_type", "responsible_company", "originator_company", "status", "date_from", "date_to")
REPORTS = [
    Report("mdr", "MDR (Master Document Register)", "فهرست اصلی مدارک (MDR)", "engineering", DOC, MDR_HEADERS, _mdr, ENG_FILTERS),
    Report("mdr_by_discipline", "MDR by discipline", "MDR به تفکیک دیسیپلین", "engineering", DOC, ["Group", *MDR_HEADERS], _mdr_grouped("discipline"), ENG_FILTERS),
    Report("mdr_by_type", "MDR by document type", "MDR به تفکیک نوع مدرک", "engineering", DOC, ["Group", *MDR_HEADERS], _mdr_grouped("document_type"), ENG_FILTERS),
    Report("mdr_by_package", "MDR by package", "MDR به تفکیک پکیج", "engineering", DOC, ["Group", *MDR_HEADERS], _mdr_grouped("package"), ENG_FILTERS),
    Report("document_status", "Document status report", "گزارش وضعیت مدارک", "engineering", DOC, ["discipline", "status counts...", "total"], _status_report,
           ENG_FILTERS),
    Report("revision_history", "Document revision history", "تاریخچه ویرایش مدارک", "engineering", DOC,
           ["document", "title", "revision", "type", "status", "review_result", "revision_date", "submitted_at", "closed_at", "created_by", "summary"],
           _revision_history, ENG_FILTERS),
    Report("overdue_documents", "Document overdue report", "گزارش مدارک عقب‌افتاده", "engineering", DOC,
           ["document", "title", "discipline", "responsible", "revision", "status", "planned", "forecast", "days_late"], _overdue, ENG_FILTERS),
    Report("engineering_progress", "Engineering progress report", "گزارش پیشرفت مهندسی", "engineering", DOC,
           ["dimension", "group", "documents", "progress_percent"], _progress, ENG_FILTERS),
    Report("s_curve", "Engineering S-curve", "منحنی S مهندسی", "engineering", DOC, ["month", "planned_percent", "forecast_percent", "actual_percent"],
           _scurve, ENG_FILTERS),
    Report("transmittal_register", "Transmittal register", "دفتر ترنسمیتال‌ها", "transmittals", DOC, TR_HEADERS, _transmittals(), ("discipline",)),
    Report("incoming_transmittals", "Incoming transmittal register", "دفتر ترنسمیتال‌های ورودی", "transmittals", DOC, TR_HEADERS, _transmittals("incoming"),
           ("discipline",)),
    Report("outgoing_transmittals", "Outgoing transmittal register", "دفتر ترنسمیتال‌های خروجی", "transmittals", DOC, TR_HEADERS, _transmittals("outgoing"),
           ("discipline",)),
    Report("comment_register", "Comment register", "دفتر کامنت‌ها", "comments", DOC, CM_HEADERS, _comments(), ("discipline",)),
    Report("outstanding_comments", "Outstanding comments", "کامنت‌های باز", "comments", DOC, CM_HEADERS, _comments(True), ("discipline",)),
    Report("tq_register", "TQ register", "دفتر پرسش‌های فنی (TQ)", "tq", ("report.view",), None, _tq(), ("discipline",)),
    Report("tq_overdue", "TQ overdue report", "پرسش‌های فنی عقب‌افتاده", "tq", ("report.view",), None, _tq(True), ("discipline",)),
    Report("material_register", "Material register", "فهرست متریال", "procurement", ("report.view", "material.view"),
           ["material_code", "description", "material_type", "tag_number", "discipline", "unit", "design_quantity", "mto_quantity", "requested_quantity",
            "package", "status"], _materials, ()),
    Report("mr_register", "MR register", "دفتر درخواست‌های خرید (MR)", "procurement", ("report.view", "material.view"),
           ["mr_number", "revision", "title", "discipline", "package", "status", "review_result", "requested", "required", "lines"], _mrs, ()),
    Report("po_register", "PO register", "دفتر سفارش‌های خرید (PO)", "procurement", ("report.view", "material.view"),
           ["po_number", "title", "vendor", "package", "status", "issue_date", "contract_delivery", "forecast_delivery", "actual_delivery"], _pos, ()),
    Report("vdrl", "VDRL / vendor document status", "مدارک فروشنده (VDRL)", "procurement", ("report.view", "material.view"),
           ["vendor_document_number", "title", "vendor", "po", "document_type", "planned_submission", "actual_submission", "status", "review_result",
            "current_revision"], _vdrl, ()),
    Report("audit", "Audit report", "گزارش ممیزی", "audit", ("report.view", "audit.view"),
           ["timestamp", "user", "action", "entity_type", "entity_id", "ip"], _audit, ("date_from", "date_to")),
]


def _tq_headers():
    from apps.tq.views import EXPORT_HEADERS
    return EXPORT_HEADERS


BY_KEY = {r.key: r for r in REPORTS}


def get(key):
    r = BY_KEY.get(key)
    if r is not None and r.headers is None:
        r.headers = _tq_headers()
    return r
