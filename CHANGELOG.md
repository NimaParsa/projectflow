# Changelog

## 1.0.0 deployment fixes (2026-12-10, after the first real cPanel installation)
- `backend/cpanel_setup.sh`: one-command install/update/repair on cPanel (checks virtualenv, Python, safe location outside public_html and domain document roots; creates data folders; rewrites passenger_wsgi.py that cPanel overwrites; installs packages; writes .env with a random secret and URL-encoded DB password via a hidden prompt; migrate, collectstatic, restart, pmis_doctor; prints the cron lines).
- Release zip: `manage.py` defaults to `config.settings.cpanel`.
- cPanel guide rewritten (second edition) with the lessons of the first installation and a troubleshooting list of the errors met.

## 1.0.0 - Phases 6, 7, 8 (2026-12-10)
### Added (Phase 6 - Technical Queries)
- `tq` app: technical queries with numbering (`TQ-{SEQUENCE}`, 4 digits, editable rule), discipline / package / purchase package, raised-by and assigned-to company/user, priority, cost and schedule impact, related documents, attachments.
- Lifecycle: draft → submitted → assigned → under review → answered → closed, clarification rounds, reopen, cancel (reasons required); append-only response history (official answer / clarification request / note).
- Response due date from priority (settings per project: critical 1, high 3, normal 7, low 14 days); overdue job notifies once.
- Optional workflow `tq_approval` (engineering manager checks the TQ before it is issued), seeded as draft.
- Notifications `tq.*`; Excel export; TQ page (register, filters, drawer with actions, history timeline, attachments, workflow panel).
- `vendor_document_controller` gets `tq.respond`.
### Added (Phase 7 - Dashboard & reports)
- Dashboard rewritten: weighted engineering progress, by discipline / package / company, S-curve (planned / forecast / actual), status distribution, TQ, procurement and recent activity cards; discipline / package filters.
- Report catalog (21 reports: MDR and breakdowns, status, revision history, overdue, progress, S-curve, transmittal / incoming / outgoing registers, comment and outstanding comments, TQ register and overdue, materials, MR, PO, VDRL, audit) with preview and Excel / CSV / PDF export (A4 landscape, Persian font), exports audited.
- Final Book: handover zip (`<DISC>/<DOC>_Rev<REV>/files`, `00-INDEX/MDR-index.xlsx`, `manifest-sha256.txt`, README), current or all revisions, built in background (Celery or cron) with notification.
### Added (Phase 8 - Production readiness)
- cPanel deployment: `config/settings/cpanel.py`, `passenger_wsgi.py`, `requirements/cpanel.txt` (PyMySQL), `deploy/cpanel/` (env example, cron lines, release build script), Persian guide `docs/guides/راهنمای-نصب-روی-cPanel.txt`.
- WhiteNoise serves `/static/` and the built React app (SPA fallback with CSP header) - no separate web server needed.
- Commands `pmis_doctor`, `backup_data`, `verify_attachments`, `benchmark_mdr`; System status page (`/api/v1/system/status/`, superusers); cron heartbeat.
- Security headers: CSP on the app page, X-Frame-Options DENY, Referrer-Policy, HSTS (configurable).
- Architecture diagram: `docs/architecture/` (PNG, PDF, HTML, Mermaid).
### Changed
- PDF generation returns `PDF_UNAVAILABLE` (503) instead of a server error when WeasyPrint/Pango is missing.
- All pages are lazy-loaded; vendor chunks split (antd, echarts, vendor).
- `config/settings/test_pymysql.py` renamed `ci_pymysql.py` (pytest collected it as a test module).

## Phase 4 & 5 - Workflow & smart core, procurement (2026-12-05)
### Added (Phase 4)
- `smartcore` app: transactional outbox (`OutboxEvent`, `ConsumerReceipt`), dispatcher with per-consumer savepoints, retries and dead state; periodic job registry; commands `dispatch_outbox` and `run_periodic [--loop]`; Celery beat schedule; event monitor API/UI with retry.
- `workflow` app: versioned workflow definitions (JSON editor with validation), review/approval/action/condition steps, any/all modes, conditions, skip rules, SLA reminders/overdue/escalation, reassign and cancel, history timeline; configurable review results; templates "Document review" and "MR approval" seeded as drafts (migration `workflow.0002`).
- Document revisions: `review_result`; submit starts the matching workflow; workflow result sets the result/status; statuses with `requires_workflow` are protected.
- `notifications` app: in-app notifications (bell, unread count, mark read/all), optional e-mail, bilingual catalog, per-type e-mail preferences.
- UI: "My tasks" page (badge in the menu, overdue filter, act on tasks), notification bell, document "Workflow" tab, project "Workflows" tab (definitions, review results, event monitor), "Users" page for system administrators.
- Transmittal page: "Files" column; recipients (including vendors) can download the files of transmitted revisions.
- Engineering settings → statuses: "Requires workflow" switch (such a status can then only be set by a workflow result).
### Added (Phase 5)
- `procurement` app: purchase packages, materials, MTO lines (form + Excel/CSV import, all-or-nothing), material requisitions with lines, numbering, lifecycle and optional approval workflow, purchase orders with milestones and follow-up notes (expediting), VDRL with MDR document creation/link and automatic status sync, procurement dashboard, Excel exports for every register.
- UI: Procurement menu (dashboard, materials & MTO, packages, MR, PO & expediting, VDRL).
### Changed
- Removed the "document type belongs to another discipline" check (form/API and MDR import).
- Procurement API accepts `null` for emptied optional text fields.
- Ported from the server working copy: users registered in Django admin, CSRF trusted origins setting, nginx static path fix.

## Phase 3 rev1 (2026-12-05)
### Added
- MDR import: discipline and document type codes that the project does not define yet are listed in the validation result (`summary.missing_codes`, with row counts). A project administrator can confirm once ("Create these N codes and validate again", API `create_missing_codes: true` on `validate/`); execution then creates them (name = code, document types without a discipline, audited as `discipline.created` / `document_type.created`) and imports the rows in the same all-or-nothing transaction. Invalid codes and inactive codes are never created. Needs `project.manage` in addition to `document.import`.
- `config.settings.local_windows`: run on a Windows host without Docker/Redis (in-memory cache, Celery tasks inline).
### Fixed
- Docker Compose: `/static/` (Django admin, API docs) was proxied to the ASGI server, which does not serve static files. collectstatic output now goes to a `staticdata` volume served by the nginx proxy.

## Phase 3 - Transmittals, comment sheets, distribution matrix (2026-12-05)
### Added
- `transmittals` app: transmittals (outgoing, incoming, internal), items, copies, configurable purposes, lifecycle (draft/ready/sent/received/closed/cancelled), numbering on send (`TR-001` like the sample form), frozen snapshot, item response codes, register with search/filters and Excel export.
- Transmittal PDF (WeasyPrint, Vazirmatn font, Persian/RTL text) in the layout of the sample form; project logos and per-user signatures (upload in project settings).
- Distribution matrix (rules per company/user, discipline, document type, package, method, priority) with recipient suggestions in the transmittal wizard.
- `comments` app: comment sheets per revision/reviewer/round, comments with resolution workflow and history, carry-forward to a later revision, sheet close/reopen, project comment register (outstanding filter) and Excel exports.
- UI: Transmittals menu (register, 4-step wizard, detail page with actions and PDF), Comments menu (register), document page tabs "Transmittals" and "Comments", project tab "Transmittals & distribution".
- Migration `transmittals.0002` seeds purposes and the transmittal numbering rule for existing projects.
### Changed
- Numbering rules now have an entity type (`document` or `transmittal`); transmittal rules reject document-only tokens.
- `vendor_document_controller` role: added `comment.reply`.
- Backend Dockerfile installs Pango for PDF generation; `weasyprint` added to requirements.

## Phase 2 rev1
- Revised default statuses (IFC 10 / IFA 40 / AFC 95 / AB 100) and MDR import rules (only number and title required).

## Phase 2 - MDR & engineering core
## Phase 1 - Projects, organizations, access control, audit
## Phase 0 - Technical foundation
