# 02 Architecture

## Shape
React + TypeScript frontend -> FastAPI REST API (versioned under /api, OpenAPI at /docs) -> service layer (lifecycle, workflow engine, integrations, reconciliation, monitoring) -> PostgreSQL (SQLite fallback for local demo). Simulated adapters stand in for Workday and internal systems; every adapter response is labeled SIMULATED.

## Event catalog
| Event | Producer | Consumers |
|---|---|---|
|EmployeeCreated|Workday simulator / employee create|Onboarding workflow, audit, live feed|
|EmployeeUpdated|Workday simulator / lifecycle approve|Transfer Sync workflow (on department change), incremental sync|
|EmployeeTerminated|Workday simulator|Offboarding workflow|
|ApprovalRequested|Workflow engine, lifecycle create|Approvals inbox, monitoring (delayed approvals)|
|ApprovalCompleted|Approval endpoints|Workflow engine resume|
|WorkflowFailed|Workflow engine|Monitoring, notifications, retry|
|WorkflowCompleted|Workflow engine|Dashboard, audit|
|IntegrationOutage / IntegrationRecovered|Adapter outage toggle|Monitoring, dispatch|

Events persist in `event_logs` (GET /api/events) and stream live over SSE (/api/events/stream). Production path: publish the same catalog to Kafka (or equivalent enterprise messaging) with the database outbox guaranteeing at-least-once delivery; consumers must be idempotent (idempotency keys already enforced on webhooks and integration events).

## Workflow orchestration decision
Prototype: in-process engine with persistent step states (survives restarts via database state; retry/cancel/escalation implemented). Production options:
- Celery + Redis: simpler operations, good for task-style steps and scheduled jobs; long human-approval waits need careful state handling.
- Temporal: durable long-running workflows, native timers/retries/signals for approvals; more infrastructure to operate.
Recommendation: Temporal when approval waits span days and audit-grade replay is required; Celery+Redis for shorter automation. Redis is in Docker Compose for caching/coordination; the prototype does not require Redis to run.

## Integration patterns
- Webhooks where supported: HMAC signature verification, idempotency keys, transactional outbox, retry with exponential backoff (next_retry_at recorded), dead-letter queue with controlled replay.
- Scheduled polling where events are unavailable: incremental sync with per-system watermarks on employee updated_at.
- Workday: REST/SOAP depending on tenant services; OAuth 2.0 / service authentication; field mapping registry with versions; lineage recorded per sync.
- API versioning: /api is v1; breaking changes ship as /api/v2 with both served during migration. Rate limiting: webhook and simulator endpoints return 429 over per-client limits.

## Scaling
Stateless API processes behind a load balancer; PostgreSQL as system of record; workflow execution claimed from persistent state so multiple workers can run safely; SSE fan-out via Redis pub/sub in production (in-process subscribers in the prototype). Idempotent processing everywhere a retry can occur.

## Failure handling
Adapter outage preserves workflow state: the failed step records the error, the run is marked failed with WorkflowFailed emitted, and retry resumes from the failed step after recovery without duplicating external records (sync upserts by system + employee_id).
