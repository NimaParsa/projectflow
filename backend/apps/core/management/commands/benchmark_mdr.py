"""Performance check (Phase 8): create a throw-away project with N documents and time the main MDR queries."""
import time
import uuid

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.engineering.models import Document, DocumentRevision
from apps.engineering.selectors import overdue_q
from apps.projects.models import Project


class Command(BaseCommand):
    help = "Create a benchmark project with N documents (2 revisions each), time list/search/filter/progress queries, then delete it."

    def add_arguments(self, parser):
        parser.add_argument("--documents", type=int, default=20000)
        parser.add_argument("--keep", action="store_true")

    def handle(self, *args, **o):
        from apps.reports.progress import progress_breakdown, s_curve
        n = o["documents"]
        p = Project.objects.create(project_code=f"BENCH{uuid.uuid4().hex[:6]}".upper(), name="Benchmark (delete me)")
        from apps.engineering.models import Discipline, DocumentStatus, DocumentType
        disc = [Discipline.objects.create(project=p, code=c, name=c) for c in ("PR", "PI", "EL", "IN", "CV")]
        types = [DocumentType.objects.create(project=p, code=c, name=c) for c in ("PID", "DS", "SPC")]
        st = [DocumentStatus.objects.create(project=p, code=c, name=c, progress_contribution=v) for c, v in (("IFC", 10), ("IFA", 40), ("AFC", 95))]
        t0 = time.perf_counter()
        batch = []
        for i in range(n):
            batch.append(Document(project=p, document_number=f"B-{i:07d}", title=f"Benchmark document {i} pump vessel line {i % 97}",
                                  discipline=disc[i % len(disc)], document_type=types[i % len(types)], current_status=st[i % len(st)],
                                  planned_date=None))
            if len(batch) == 2000:
                Document.objects.bulk_create(batch)
                batch = []
        Document.objects.bulk_create(batch)
        revs = []
        for d in Document.objects.filter(project=p).only("id"):
            revs += [DocumentRevision(document=d, revision_code="A", revision_sequence=1), DocumentRevision(document=d, revision_code="0",
                                                                                                            revision_sequence=2)]
            if len(revs) >= 4000:
                DocumentRevision.objects.bulk_create(revs)
                revs = []
        DocumentRevision.objects.bulk_create(revs)
        self.stdout.write(f"created {n} documents / {2 * n} revisions in {time.perf_counter() - t0:.1f}s")
        qs = Document.objects.filter(project=p)

        def timed(label, fn, repeat=3):
            best = min(self._t(fn) for _ in range(repeat))
            self.stdout.write(f"{label:<45} {best * 1000:8.1f} ms")
        timed("MDR page 1 (50 rows, ordered)", lambda: list(qs.select_related("discipline", "document_type", "current_status")[:50]))
        timed("count all", lambda: qs.count())
        timed("search title icontains 'vessel line 42'", lambda: list(qs.filter(title__icontains="vessel line 42")[:50]))
        timed("search number icontains 'B-00123'", lambda: list(qs.filter(document_number__icontains="B-00123")[:50]))
        timed("filter discipline + status", lambda: list(qs.filter(discipline=disc[0], current_status=st[0])[:50]))
        timed("overdue filter count", lambda: qs.filter(overdue_q()).count())
        timed("engineering progress (all documents)", lambda: progress_breakdown(qs), 1)
        timed("S-curve (all documents)", lambda: s_curve(qs), 1)
        if not o["keep"]:
            with transaction.atomic():
                DocumentRevision.objects.filter(document__project=p).delete()
                Document.all_objects.filter(project=p).delete()
                for model in (DocumentType, Discipline, DocumentStatus):
                    model.objects.filter(project=p).delete()
                Project.all_objects.filter(pk=p.pk).delete()
            self.stdout.write("benchmark project removed")

    @staticmethod
    def _t(fn):
        t = time.perf_counter()
        fn()
        return time.perf_counter() - t
