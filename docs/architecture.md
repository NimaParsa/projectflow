# Architecture
Diagram: `docs/architecture/architecture.png` (also `.pdf`, `.html`, Mermaid source `architecture.mmd`).

- **Modular monolith** (Django 5.2 + DRF): apps `accounts`, `organizations`, `projects` (membership, roles, policy), `engineering` (MDR, revisions, attachments, numbering), `transmittals`, `workflow`, `procurement`, `tq`, `reports`; shared `smartcore` (transactional outbox, consumers, periodic jobs), `notifications`, `audit` (append-only), `core` (health, system status, SPA).
- **Layers:** API views/serializers → services (business rules, permission checks via `projects.policy`) → models → infrastructure (MariaDB, file storage, cache, Celery or cron).
- **Front end:** React 19 + TypeScript + Ant Design 6 + React Query, built once and served by Django/WhiteNoise (cPanel) or nginx (Docker).
- **Events:** every change writes an outbox event in the same transaction; consumers (notifications, workflow start, VDRL sync, ...) run after commit with receipts and retries.
- **Isolation:** every query goes through project membership and company visibility (vendor/supplier/subcontractor see only their own data).
See DECISIONS.md for the reasons behind each choice.
