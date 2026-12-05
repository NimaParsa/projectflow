import django_filters as df
from django.db.models import Q

from .models import Document
from .selectors import overdue_q


class DocumentFilter(df.FilterSet):
    q = df.CharFilter(method="search")
    status_code = df.CharFilter(field_name="current_status__code")
    revision_code = df.CharFilter(field_name="current_revision__revision_code")
    planned_from = df.DateFilter(field_name="planned_date", lookup_expr="gte")
    planned_to = df.DateFilter(field_name="planned_date", lookup_expr="lte")
    overdue = df.BooleanFilter(method="filter_overdue")
    incomplete = df.BooleanFilter(method="filter_incomplete")

    class Meta:
        model = Document
        fields = ["discipline", "document_type", "package", "current_status", "originator_company", "responsible_company",
                  "lifecycle_status", "document_priority"]

    def search(self, qs, name, value):
        value = value.strip()
        return qs.filter(Q(document_number__icontains=value) | Q(title__icontains=value)) if value else qs

    def filter_incomplete(self, qs, name, value):
        missing = (Q(discipline__isnull=True) | Q(document_type__isnull=True) | Q(originator_company__isnull=True) | Q(responsible_company__isnull=True))
        return qs.filter(missing) if value else qs.exclude(missing)

    def filter_overdue(self, qs, name, value):
        return qs.filter(overdue_q()) if value else qs.exclude(overdue_q())
