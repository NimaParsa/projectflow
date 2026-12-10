"""Engineering progress and S-curve (Blueprint 16.2 / 16.4).

Progress of a document = progress_contribution of its current status (configurable per project in the status list).
Engineering progress    = sum(weight x progress) / sum(weight), cancelled documents excluded.
S-curve (monthly):
    planned  = cumulative weight of documents whose planned date has passed (a document counts 100% at its planned date)
    forecast = same with forecast date (falls back to planned date)
    actual   = for every month end, each document's progress is the contribution of the latest status it had reached by then
               (from the append-only status history), weighted.
"""
import calendar
from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.engineering.models import DocumentStatusHistory
from apps.engineering.selectors import documents_for, overdue_q

FILTERS = {"discipline": "discipline_id", "package": "package_id", "document_type": "document_type_id",
           "responsible_company": "responsible_company_id", "originator_company": "originator_company_id", "status": "current_status_id"}


def filtered_documents(user, project, params):
    qs = documents_for(user, project).exclude(lifecycle_status="cancelled")
    for key, field in FILTERS.items():
        v = params.get(key)
        if v:
            qs = qs.filter(**{f"{field}__in": [x for x in str(v).split(",") if x]})
    if params.get("date_from"):
        qs = qs.filter(Q(planned_date__gte=params["date_from"]) | Q(planned_date__isnull=True))
    if params.get("date_to"):
        qs = qs.filter(Q(planned_date__lte=params["date_to"]) | Q(planned_date__isnull=True))
    return qs


def _pct(num, den):
    return round(float(num) / float(den), 2) if den else 0.0


def weighted_progress(rows):
    """rows: iterable of (weight, progress%). Returns percent (0-100)."""
    tw = sum((Decimal(w or 0) for w, _ in rows), Decimal(0))
    done = sum((Decimal(w or 0) * Decimal(p or 0) for w, p in rows), Decimal(0))
    return _pct(done, tw) if tw else 0.0


def progress_breakdown(docs):
    rows = list(docs.values("id", "document_weight", "current_status__progress_contribution", "discipline__code", "discipline__name",
                            "package__code", "package__name", "document_type__code", "responsible_company__company_code"))
    overall = weighted_progress([(r["document_weight"], r["current_status__progress_contribution"]) for r in rows])

    def group(code_key, name_key):
        g = defaultdict(list)
        names = {}
        for r in rows:
            k = r[code_key] or "—"
            g[k].append((r["document_weight"], r["current_status__progress_contribution"]))
            names[k] = r.get(name_key) or k if name_key else k
        return sorted(({"code": k, "name": names[k], "count": len(v), "progress": weighted_progress(v)} for k, v in g.items()),
                      key=lambda x: x["code"])
    return {"overall": overall, "documents": len(rows), "by_discipline": group("discipline__code", "discipline__name"),
            "by_package": group("package__code", "package__name"), "by_document_type": group("document_type__code", None),
            "by_company": group("responsible_company__company_code", None)}


def _month_end(d):
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def _next_month(d):
    return date(d.year + (d.month == 12), 1 if d.month == 12 else d.month + 1, 1)


def s_curve(docs, today=None):
    today = today or timezone.localdate()
    rows = list(docs.values("id", "document_weight", "planned_date", "forecast_date", "actual_date", "created_at"))
    if not rows:
        return {"points": [], "total_weight": 0}
    total = sum((Decimal(r["document_weight"] or 0) for r in rows), Decimal(0))
    weight = {r["id"]: Decimal(r["document_weight"] or 0) for r in rows}
    hist = defaultdict(list)   # doc id -> [(date, progress)]
    for doc_id, at, prog in (DocumentStatusHistory.objects.filter(document_revision__document_id__in=list(weight))
                             .values_list("document_revision__document_id", "changed_at", "new_status__progress_contribution")
                             .order_by("changed_at")):
        hist[doc_id].append((timezone.localdate(at) if timezone.is_aware(at) else at.date(), Decimal(prog or 0)))
    dates = [r["planned_date"] for r in rows if r["planned_date"]] + [r["forecast_date"] for r in rows if r["forecast_date"]]
    dates += [h[0][0] for h in hist.values() if h]
    dates.append(today)
    start, end = min(dates), max(dates)
    points, cur = [], date(start.year, start.month, 1)
    while cur <= end and len(points) < 240:
        me = _month_end(cur)
        planned = sum((weight[r["id"]] for r in rows if r["planned_date"] and r["planned_date"] <= me), Decimal(0))
        forecast = sum((weight[r["id"]] for r in rows if (r["forecast_date"] or r["planned_date"]) and (r["forecast_date"] or r["planned_date"]) <= me),
                       Decimal(0))
        point = {"month": cur.strftime("%Y-%m"), "planned": _pct(planned * 100, total), "forecast": _pct(forecast * 100, total), "actual": None}
        if cur <= today:
            cutoff = min(me, today)
            done = Decimal(0)
            for doc_id, events in hist.items():
                reached = [p for d, p in events if d <= cutoff]
                if reached:
                    done += weight[doc_id] * reached[-1]
            point["actual"] = _pct(done, total)
        points.append(point)
        cur = _next_month(cur)
    return {"points": points, "total_weight": float(total)}


def planned_vs_actual(docs, today=None):
    today = today or timezone.localdate()
    planned_due = docs.filter(planned_date__lte=today).count()
    completed = docs.filter(Q(actual_date__isnull=False) | Q(current_status__is_terminal=True)).count()
    completed_on_time = docs.filter(planned_date__lte=today).filter(Q(actual_date__isnull=False) | Q(current_status__is_terminal=True)).count()
    return {"planned_to_date": planned_due, "completed": completed, "completed_of_planned": completed_on_time,
            "overdue": docs.filter(overdue_q(today)).count()}
