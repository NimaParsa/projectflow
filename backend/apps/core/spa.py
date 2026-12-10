"""Serves the React single-page app (index.html) for every non-API URL when FRONTEND_DIST is configured."""
from pathlib import Path

from django.conf import settings
from django.http import Http404, HttpResponse
from django.views.decorators.http import require_GET

CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
       "font-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'")


@require_GET
def index(request, *args, **kwargs):
    index_file = Path(settings.FRONTEND_DIST or "") / "index.html"
    if not settings.FRONTEND_DIST or not index_file.is_file():
        raise Http404("Frontend build not found (FRONTEND_DIST).")
    resp = HttpResponse(index_file.read_bytes(), content_type="text/html; charset=utf-8")
    resp["Cache-Control"] = "no-cache"
    resp["Content-Security-Policy"] = CSP
    return resp
