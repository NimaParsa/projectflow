# Project Status

**Current phase:** Phase 4 (Workflow & Smart Core) and Phase 5 (Procurement) - implemented and tested; awaiting the user's review
**Database:** MariaDB (server runs 11.4.13; tests executed on 10.11.14)

## Completed
- [x] Phase 0 foundation, Phase 1 project/organization/isolation/audit, Phase 2 MDR & engineering core (incl. rev1), Phase 3 transmittals/comment sheets/distribution (incl. rev1)
- [x] Smart core: transactional outbox, consumers with receipts, retries/dead events, periodic jobs (Celery beat or `run_periodic --loop`), event monitor with retry
- [x] Workflow engine: versioned definitions, review/approval/action/condition steps, any/all (parallel review, worst result wins), skip rules, transitions, SLA reminders/overdue/escalation, reassign/cancel, history; configurable review results; templates seeded as drafts
- [x] Revision review result + protected "requires workflow" statuses; workflow starts on submit
- [x] Notifications: in-app bell + list, optional e-mail, bilingual, permission-aware, per-type preferences
- [x] My tasks page with badge; document Workflow tab; project Workflows tab
- [x] Users page (system administrators): create/edit users, reset password, add to project
- [x] Vendors (recipients) can download files of transmitted revisions (closes DECISIONS #34)
- [x] Document type ↔ discipline restriction removed (DECISIONS #39)
- [x] Procurement: packages, materials, MTO (form + import), MR (numbering, lifecycle, approval workflow), PO + milestones + expediting notes, VDRL with MDR link and status sync, dashboard, Excel exports, vendor isolation

## In Progress
- None

## Pending
- Phase 6 (TQ), Phase 7 (reports incl. "Final Book"), Phase 8 (hardening) - after the user's review.

## Known Issues
- Workflow templates are drafts: activate them per project (Project → Workflows) before workflows start.
- Without Celery beat (Docker/Linux) or `python manage.py run_periodic --loop` (Windows), SLA reminders/escalations, overdue alerts and e-mail retries do not run.
- E-mail sending is off by default (`NOTIFICATION_EMAIL_ENABLED=false`); in-app notifications always work.
- Docker Compose not executed here (backend and frontend were run directly). Tests ran on MariaDB 10.11, server is 11.4.
- No browser end-to-end run for Phase 4/5 in this delivery (API tests + component tests only).
- Frontend bundle > 900 kB (code-splitting pending).

## Tests (exact)
- Backend (pytest, MariaDB 10.11): 193 passed (Phase 0-3: 171, Phase 4 workflow/notifications/outbox: 16, Phase 5 procurement: 6).
- Frontend (vitest): 50 passed (5 new); `tsc --noEmit` strict clean; `vite build` OK.

## Database Migration Status
- New: smartcore.0001, notifications.0001, workflow.0001, workflow.0002_seed_templates (data: draft templates for existing projects), procurement.0001, engineering.0003_revision_review_result. `makemigrations --check`: no pending changes.

## Next Step
Review Phase 4/5: activate the workflow templates in a test project, submit a revision, act on the task in "My tasks"; try the procurement pages. Then Phase 6 (TQ).
