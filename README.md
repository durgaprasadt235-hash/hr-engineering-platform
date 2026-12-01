# Enterprise HR Automation and Orchestration Platform

Centralized HR automation above Workday and internal applications for a leading global hedge fund: employee lifecycle orchestration, application integration, approval management, data synchronization and reconciliation, exception management, operational monitoring, and audit tracking. Workday is integrated, not replaced.

**Candidate:** Durga Prasad Thoorpati, Sr. Software Engineer
**Experience domains:** telecom, banking, mortgage banking, logistics and supply chains
**Background:** Python Backend & Full Stack Development, Enterprise Data Engineering, RAG & LLM Integration, Machine Learning

> Demo data is SYNTHETIC. All integrations are SIMULATED (including Workday). No real client system connection is claimed.

## Run locally (3 steps)
1. Backend: `cd apps/api && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/uvicorn app.main:app --port 8000`
2. Seed: `curl -X POST localhost:8000/api/seed` (login also auto-seeds)
3. Frontend: `cd apps/web && npm install && npm run dev` — open http://localhost:5173

Or Docker: `docker compose up --build` (PostgreSQL + Redis + API + web).

Demo logins (password `demo1234`): admin@demo.local (HR Administrator), hrops@demo.local (HR Operations Specialist), manager@demo.local (Hiring Manager), itadmin@demo.local (IT Administrator), employee@demo.local (Employee), integrations@demo.local (Integration Engineer), auditor@demo.local (Compliance Auditor), sysadmin@demo.local (System Administrator)

## Modules
HR Operations Dashboard, Employee Lifecycle Management, Application Integration Hub (simulated Workday + internal systems), Workflow Automation Engine (parallel/conditional/approval steps), Approval Management with delegation, Data Management & Reconciliation (mapping, watermarks, lineage), Monitoring & Exception Management, Workday Simulator, rule-based exception summary. Four business scenarios run end-to-end (docs/11).

## Docs
See `docs/01`–`12` and `VERIFICATION.md`.
