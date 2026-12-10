# Project Status

**Current phase:** All phases 0-8 implemented and tested (version 1.0.0, 2026-12-10); awaiting the user's review and the cPanel deployment.
**Database:** MariaDB 10.6+ (server runs 11.4.13; tests executed on 10.11.14, with mysqlclient and with PyMySQL)

## Completed
- [x] Phase 0 foundation, Phase 1 project/organization/isolation/audit, Phase 2 MDR & engineering core (incl. rev1), Phase 3 transmittals/comment sheets/distribution (incl. rev1)
- [x] Phase 4 smart core (outbox), workflow engine, notifications, My tasks, Users page
- [x] Phase 5 procurement: packages, materials, MTO, MR, PO + expediting, VDRL
- [x] Phase 6 Technical Queries (TQ): register, numbering `TQ-0001`, lifecycle (draft/submitted/assigned/under review/answered/clarification/closed/cancelled), official answers and clarification rounds (append-only history), due dates by priority, overdue alerts, attachments, related documents, optional `tq_approval` workflow, Excel export, TQ dashboard figures, vendor isolation
- [x] Phase 7 dashboard & reports: weighted engineering progress (overall / discipline / package / company), S-curve (planned / forecast / actual from the status history), planned vs actual, TQ / procurement / activity cards; report catalog with 21 reports, filters, preview and Excel / CSV / PDF export (audited); Final Book (handover zip with folder per discipline/document/revision, MDR index, SHA-256 manifest)
- [x] Phase 8 production readiness: cPanel/Passenger deployment (`config.settings.cpanel`, `passenger_wsgi.py`, PyMySQL fallback, WhiteNoise serves the React app and static files, file cache, cron-driven jobs), `pmis_doctor` health check + System status page, `backup_data` (mysqldump or dumpdata + files, retention), `verify_attachments`, `benchmark_mdr`, security headers (CSP, X-Frame-Options DENY, referrer policy, HSTS), PDF fallback when Pango is missing, front-end code splitting
- [x] Benchmark with 50,000 documents / 100,000 revisions: MDR page 4 ms, count 15 ms, title search 17 ms, number search 34 ms, overdue 14 ms, progress 0.8 s, S-curve 0.7 s - no FULLTEXT index needed

## In Progress
- None

## Pending
- Deployment on the user's cPanel host (guide: `docs/guides/راهنمای-نصب-روی-cPanel.txt`).

## Known Issues
- Workflow templates (document_review, mr_approval, tq_approval) are drafts: activate them per project (Project → Workflows).
- Background jobs need cron on cPanel (`*/5 run_periodic`), Celery beat on Docker/Linux or `run_periodic --loop` on Windows.
- PDF output needs Pango >= 1.44 on the server; without it the PDF buttons answer `PDF_UNAVAILABLE` (Excel/CSV keep working).
- On shared hosting, large imports (> 20,000 rows) and the Final Book run inside the request/cron (no worker): very large projects may hit the host's CPU/time limits.
- JWT tokens stay in sessionStorage (see DECISIONS #61).
- Docker Compose not executed here.

## Tests (exact)
- Backend (pytest, MariaDB 10.11, mysqlclient): 206 passed (Phase 0-5: 193, Phase 6 TQ: 7, Phase 7/8 reports/system: 6). Same suite with PyMySQL (`--ds=config.settings.ci_pymysql`): 206 passed.
- Frontend (vitest): 54 passed; `tsc --noEmit` strict clean; `vite build` OK (largest chunk antd 441 kB gzip, echarts loaded lazily).
- cPanel simulation: clean venv with `requirements/cpanel.txt` (PyMySQL), migrate, collectstatic, createsuperuser, `pmis_doctor`, `run_periodic`, app served through `passenger_wsgi.application`; browser check of login, dashboard, TQ, reports, system status; Persian PDF report and Final Book built.

## Database Migration Status
- New: tq.0001, tq.0002_seed_tq_workflow (data: draft TQ approval template for existing projects), reports.0001 (FinalBook), workflow.0003 (entity type technical_query). `makemigrations --check`: no pending changes.

## Next Step
Deploy on cPanel following the guide, then run the test checklist (چک-لیست-تست.txt) in a TEST project.
