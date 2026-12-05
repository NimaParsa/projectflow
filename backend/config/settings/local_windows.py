"""Run on a Windows host without Docker and without Redis (demo / evaluation only).

- Cache: in-process memory instead of Redis.
- Celery: tasks run inline (CELERY_TASK_ALWAYS_EAGER), so no worker/beat/Redis is needed.
Everything else comes from dev settings and environment variables.
"""
from .dev import *  # noqa

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_BROKER_URL = "memory://"
CELERY_RESULT_BACKEND = "cache+memory://"
