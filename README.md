# ProjectFlow PMIS

Project Management Information System for industrial EPC projects (Django + DRF, React + TypeScript + Ant Design, MariaDB, Redis, Celery).

## Deploy on cPanel shared hosting (MariaDB)
Persian step-by-step guide: `docs/guides/راهنمای-نصب-روی-cPanel.txt`. Files: `backend/passenger_wsgi.py`, `backend/config/settings/cpanel.py`, `backend/requirements/cpanel.txt`, `deploy/cpanel/` (env example, cron lines, `build-release.sh` builds the upload zip). Architecture diagram: `docs/architecture/architecture.png`.

## Run with Docker
    cp .env.example .env      # edit every value
    docker compose up --build
App: http://localhost:8080 | API docs: http://localhost:8080/api/docs/

Create the first admin:
    docker compose exec backend python manage.py createsuperuser

## Local development (without Docker)
Backend (needs MariaDB 10.11+ with utf8mb4, and Redis; on Windows/Linux `pip install mysqlclient` needs the MariaDB/MySQL client library):
    cd backend
    python -m venv .venv && . .venv/bin/activate
    pip install -r requirements/dev.txt
    export DJANGO_SETTINGS_MODULE=config.settings.dev
    python manage.py migrate && python manage.py runserver
PDF output (transmittals) uses WeasyPrint, which needs Pango on the machine: on Debian/Ubuntu `apt install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0`; on Windows install GTK3 runtime (see the WeasyPrint docs) or use Docker. The Persian font (Vazirmatn, OFL licence) ships with the code.
Frontend:
    cd frontend && npm install && npm run dev   # http://localhost:5173, proxies /api to :8000

## Tests
    cd backend && pytest
    cd frontend && npm test && npm run typecheck

## Production notes
Set DJANGO_SETTINGS_MODULE=config.settings.prod, a random DJANGO_SECRET_KEY (>=32 chars), real DB credentials in DATABASE_URL, and terminate HTTPS at the reverse proxy.

See PROJECT_STATUS.md, DECISIONS.md, CHANGELOG.md, TODO.md.

## Audit log hardening (optional, needs the TRIGGER privilege)
    python manage.py install_audit_triggers     # makes the audit table append-only at DB level

## First steps after login
1. Create the first system administrator: `python manage.py createsuperuser` (or `docker compose exec backend python manage.py createsuperuser`).
2. As that user: create companies and users, then create a project (optionally naming its first Project Administrator).
3. Project Administrators manage companies, members and roles of their own project.

## Files and backups
Attachments live in `FILE_STORAGE_ROOT` (Docker: the `filedata` volume at `/data/files`). Back it up together with the database; restoring only one of them leaves documents without their files. To use a network file server, mount it as a path and point `FILE_STORAGE_ROOT` at it.

## Existing projects (created before Phase 2)
    python manage.py seed_engineering_defaults            # all projects (idempotent), or --project CODE
Projects created before Phase 3 receive the transmittal purposes and the transmittal numbering rule (TR-001 ...) automatically by migration `transmittals.0002`.

## Transmittals and comments (Phase 3)
- Project → "Transmittals & distribution" tab: purposes, distribution matrix, rules (response days, PDF title, footer website) and PDF branding (left/right logo by a project administrator; each sender uploads their own signature).
- Transmittal numbers are allocated when a transmittal is sent (drafts have no number), using the numbering rule with entity type `transmittal` (default `TR-{SEQUENCE}`, 3 digits, one counter per project). Incoming transmittals keep the sender's number.
- Comment sheets live on the document page (Comments tab) and in the project-wide comment register (menu → Comments).

### Sample branding (Phase 3)
`docs/samples/branding/` holds the sample employer logo (`logo-company.png`, left), contractor logo (`logo-contractor.png`, right) and a sample signature. Upload them under Project → Transmittal settings → Branding (signature is per sender user). `docs/samples/TR-001-branded.pdf` shows the result.

## Workflow, notifications and procurement (Phase 4/5)
- **Users / personnel:** system administrators open menu → "Users" to create people (username, name, e-mail, company, password) and "Add to project" (company + role). Project administrators add existing users in Project → Members. Django admin (`/admin/accounts/user/`) still works.
- **Workflows:** Project → "Workflows" tab. The templates "Document review" and "MR approval" are created as **drafts**; review/edit them and press "Activate". From then on submitting a revision (or an MR) starts the workflow and the assignees see it in "My tasks" (menu) and in the notification bell.
- **Background jobs** (SLA reminders, escalation, overdue alerts, e-mail retry, outbox safety net) must run:
  - Docker: the `celery-worker` and `celery-beat` services in `docker-compose.yml`.
  - Linux without Docker: `celery -A config worker -l info` and `celery -A config beat -l info` (systemd units).
  - Windows without Redis (`config.settings.local_windows`): keep `python manage.py run_periodic --loop` running (second console or a scheduled task).
- **E-mail (optional):** `NOTIFICATION_EMAIL_ENABLED=true`, `EMAIL_URL=smtp+tls://user:password@mail.example.com:587`, `DEFAULT_FROM_EMAIL`, `APP_BASE_URL=https://pmis.example.com` (links in e-mails).
- **Procurement:** menu → Procurement (dashboard, materials & MTO with Excel import, packages, MR, PO & expediting, VDRL). Uses the `material.view/create/edit` permissions.

## TQ, reports and operations (Phase 6-8)
- **Technical queries:** menu → TQ. Due dates by priority (Project settings → TQ). Optional `tq_approval` workflow (activate in Project → Workflows).
- **Dashboard / Reports:** menu → Dashboard (progress, S-curve) and Reports (21 reports, Excel / CSV / PDF, Final Book).
- **Operations:** `python manage.py pmis_doctor` (health check, also menu → System status for superusers), `backup_data [--keep 14]`, `verify_attachments`, `benchmark_mdr`.
