# Verification

## Tested live (2026-12-01 upgrade)
- Backend pytest: 19 passed. Coverage: lifecycle transitions, reconciliation critical path, RBAC (Compliance Auditor and Employee denials, Employee own-record scope), webhook signature + idempotency, import quarantine + duplicate detection, structured validation errors, all four business scenarios end-to-end, outage retry/resume without duplicates, workflow cancel + conditional step skip, incremental sync watermarks, monitoring counts, approval delegation, rule-based AI summary, mappings/lineage endpoints.
- Frontend production build: PASS (Vite, dist built).
- Vercel-mode smoke (`VERCEL=1`, `/tmp` SQLite, via `api/index.py`): `/health` ok, seed true, login as HR Administrator, Workday simulator hire V1001 created workflow run 1 (waiting_approval), manager approval completed the run with all 7 steps completed, monitoring returned 7 adapters.
- Legacy database check: an old-schema SQLite database (pre-upgrade columns) upgraded in place by `ensure_schema()`; health ok, seed ok, pre-existing employee row still readable.
- Scenario evidence (pytest): onboarding run completed with parallel provision group; offboarding report identity_active=false, equipment_returned=true; transfer sync reconciled with no department mismatch; outage run failed on provision_identity, retry after recovery completed with exactly one identity lineage record.

## Read in code only
- SSE stream wiring, Docker Compose service wiring (PostgreSQL + Redis), GitHub Actions workflow (not run on GitHub), PostgreSQL path via psycopg (SQLite used locally), OIDC replacement point (documented, demo JWT implemented), Kubernetes/Terraform/Prometheus/Grafana production path (docs/09, not applied).

## Not available
- Docker: not installed in this environment (`docker: command not found`) — compose file written, not validated by docker CLI; PostgreSQL via compose not run live here.
- Vercel live deployment: not yet verified (pending GitHub push + Vercel import).

## Forbidden terms
Grep across repo (excluding venv/node_modules/dist/pycache) for forbidden employer/client/rate terms: 0 hits. Client referenced only as a global hedge fund. Workday named only as a simulated integration. No browser confirm/alert dialogs; in-page confirmations used.

## Known limits
Simulated adapters only — no live Workday/identity/payroll/ITSM connection. Demo JWT auth — production requires enterprise SSO/OIDC. Synthetic data only. Identity/payroll/ITSM vendors, SSO provider, approval matrix, and production orchestrator choice remain open decisions (docs/01). Vercel demo data is ephemeral without DATABASE_URL; SSE feed is per-instance there.

## UI standard applied
Enterprise screens: labels/actions/data only, role-based navigation. Explanations behind ⓘ tooltips. No filler paragraphs. Honest limits (synthetic data, simulated integrations) in the banner.
