# 01 Requirement Analysis

## Source
Recruiter discussion for a Sr. HR Engineering Software Engineer role at a leading global hedge fund in NYC, hybrid (5 days onsite per calendar month), senior contract. Confirmed ecosystem facts: Workday is in use alongside multiple internally developed applications; several HR processes involve manual execution and cross-application coordination. The engineer designs and implements, not only maintains.

## Candidate Fit (domains only)
Experience domains: telecom, banking, mortgage banking, logistics and supply chains. Background: Python Backend & Full Stack Development, Enterprise Data Engineering, RAG & LLM Integration, Machine Learning.

## AS-IS (confirmed vs simulated)
Confirmed: Workday plus internal applications; manual HR processes exist; systems are established; further integration and automation are being explored.
Simulated in this prototype (not confirmed client problems): repetitive data entry, manual approvals, disconnected workflows, inconsistent employee information, manual cross-department communication, limited centralized visibility, onboarding/offboarding delays.

## TO-BE
A centralized Enterprise HR Automation and Orchestration Platform above Workday and internal applications: unified dashboard, Workday integration (simulated here), internal application integration, workflow orchestration, business-rule automation, approval management, employee data synchronization, exception management, operational monitoring, audit and compliance tracking, optional AI assistance as an independent extension. Workday is not replaced.

## Needed vs Already Arranged
| # | Needed | Already Arranged | Gap / Action |
|---|---|---|---|
|1|Employee lifecycle: onboarding, updates, transfers, manager changes, promotions, status changes, offboarding|Implemented: lifecycle engine + event-triggered workflows|Client approval matrix to confirm|
|2|Workday integration|Simulated Workday adapter + simulator endpoint (labeled SIMULATED)|Real Workday tenant, APIs (REST/SOAP), credentials not arranged|
|3|Internal HR apps, identity, ITSM, payroll, enterprise DB, notifications|Simulated adapters with outage simulation, mapping, sync, lineage|Vendors/endpoints for identity, payroll, ITSM still open|
|4|Workflow engine: sequential, parallel, conditional, approvals, scheduled + event triggers, retry, cancel, escalation, history|Implemented with persistent step states|Production orchestrator choice: Celery+Redis vs Temporal (see docs/02)|
|5|Approvals: delegation, rejection, escalation, reminders, audit|Implemented (delegation + escalation flags + audit)|Reminder channel (email/Teams) to confirm|
|6|Data: ingestion, mapping, validation, duplicates, reconciliation, incremental sync, lineage|Implemented with watermarks + mapping registry|Source-of-truth precedence per field to confirm|
|7|Monitoring: failed APIs/workflows, sync errors, invalid records, delayed approvals, availability, latency, retries|Implemented metrics + monitoring endpoint|Prometheus/Grafana in production path (docs/09)|
|8|Roles: 8 enterprise roles with server-enforced permissions|Implemented demo JWT RBAC|Enterprise SSO/OIDC provider open|
|9|PostgreSQL, Docker, CI, tests|Implemented; SQLite fallback for demo|Production infra not provisioned|
|10|Optional GenAI extension|Rule-based exception summary implemented; RAG path documented|LLM provider/vector store open; guardrails in docs/12|

## Traceability (spec module -> implementation)
| Spec | Module | Evidence |
|---|---|---|
|5.1 Dashboard|Ops Console dashboard|GET /api/dashboard, UI Dashboard tab|
|5.2 Lifecycle|Lifecycle Engine + workflows|POST /api/lifecycle, Workday simulator|
|5.3 Integration Hub|Simulated adapters, outbox, DLQ|GET /api/integrations, outage + sync endpoints|
|5.4 Workflow Engine|Step engine with parallel/conditional/approval|GET /api/workflows, run detail endpoints|
|5.5 Approvals|Lifecycle + workflow approvals, delegation|Approvals tab, delegate endpoint|
|5.6 Data & Reconciliation|Mapping, validation, watermarks, lineage, recon|/api/data/*, /api/reconciliation/*|
|5.7 Monitoring|API metrics, monitoring endpoint, reprocessing|GET /api/monitoring, replay/retry endpoints|
|6 Scenarios 1-4|Runnable end-to-end|docs/11-scenarios.md, pytest scenario tests|
|9 Roles|8-role permission matrix|Seed users, require_perm guards|
|11 Prototype requirements|Full-stack working app|VERIFICATION.md|

## Open Decisions (held open, not invented)
- Identity, payroll, ITSM, ATS vendors and endpoints.
- SSO/OIDC provider; secrets manager; data residency and retention periods.
- Payroll cutoff calendar; approval matrix and SLA hours per process.
- Production orchestrator (Celery+Redis vs Temporal) and event backbone (Kafka) adoption.
- Contract rate and start date are recruiter-side details, not part of this platform.
