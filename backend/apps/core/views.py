from django.db import connection
from django.core.cache import cache
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


class HealthView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def get(self, request):
        checks, ok = {}, True
        try:
            with connection.cursor() as cur:
                cur.execute("SELECT 1")
            checks["database"] = "ok"
        except Exception:
            checks["database"] = "error"
            ok = False
        try:
            cache.set("health", "1", 5)
            checks["cache"] = "ok" if cache.get("health") == "1" else "error"
            ok = ok and checks["cache"] == "ok"
        except Exception:
            checks["cache"] = "error"
            ok = False
        return Response({"status": "ok" if ok else "degraded", "checks": checks}, status=200 if ok else 503)


class SystemStatusView(APIView):
    """System administrators only: configuration checks, outbox backlog, last periodic run, version (Phase 8 monitoring)."""

    def get(self, request):
        from rest_framework.exceptions import PermissionDenied
        from django.conf import settings
        from .system import all_checks, last_heartbeat, outbox_stats
        if not request.user.is_superuser:
            raise PermissionDenied()
        return Response({"version": getattr(settings, "APP_VERSION", ""), "checks": all_checks(), "outbox": outbox_stats(),
                         "last_periodic_run": last_heartbeat()})
