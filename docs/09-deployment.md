# 09 Deployment

## Local (Docker)
`docker compose up --build` starts PostgreSQL, Redis, FastAPI (port 8000), and the web UI (port 5173). The API uses `postgresql+psycopg://` via the psycopg driver. Redis supports caching/coordination in the production design; the prototype runs without it.

## Local (no Docker)
Backend: `cd apps/api && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/uvicorn app.main:app --port 8000` (SQLite fallback). Frontend: `cd apps/web && npm install && npm run dev`.

## Vercel (sharable demo deployment)
- Import the GitHub repository in Vercel. `vercel.json` builds `apps/web` and routes `/api/*`, `/health`, `/ready` to the FastAPI function in `api/index.py`.
- No environment variables are required for the demo. Optional: set `DATABASE_URL` to a PostgreSQL URL for persistent production data.
- Demo limits on Vercel: without `DATABASE_URL`, data lives in ephemeral `/tmp` SQLite and re-seeds on cold start (login auto-seeds synthetic data). The SSE live feed is per-instance and reconnects at the function time limit. Production deployment (Docker + PostgreSQL) has none of these limits.
- For a public link, turn off Deployment Protection (Vercel Authentication) in project settings.

## Production path (designed, not applied)
- Kubernetes: API and web as separate deployments behind an ingress; horizontal pod autoscaling; workflow workers as a separate deployment; managed PostgreSQL and Redis.
- Terraform: infrastructure as code for clusters, databases, networking, and secrets references.
- CI/CD: GitHub Actions (lint, pytest, frontend build, image build) with environment promotion gates.
- Observability: structured logs centralized; Prometheus metrics (API latency/errors, workflow outcomes, adapter health) with Grafana dashboards and alerts on failed workflows and delayed approvals.
- Security: enterprise SSO (OIDC) replaces demo JWT; secrets in a secrets manager; TLS everywhere; PII encryption at rest; least-privilege service accounts per integration.
None of the production path above is applied to a live environment by this prototype.
