# Windows (no Docker) helper scripts

Used on the Windows server: MariaDB + Django (uvicorn) + nginx on port 8080.

- `start-projectflow.ps1` / `stop-projectflow.ps1` read variables from `.env.windows` (not committed; create it from `.env.example`).
- `nginx-projectflow.conf` proxies `/api/` and `/admin/` with `Host $http_host` (keeps the port, needed for Django admin CSRF).
- Paths inside the scripts (`C:\PMIS Project\run\...`, `C:\pf-tools\...`) match the current server; adjust them for another machine.
- Also keep `python manage.py run_periodic --loop` running for SLA reminders (no Celery/Redis on Windows).

Full steps: `docs/guides/راهنمای-نصب-روی-هاست.md`.
