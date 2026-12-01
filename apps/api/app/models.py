from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, JSON
from datetime import datetime, timezone
from .database import Base


def now():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    email = Column(String, unique=True)
    password = Column(String)
    role = Column(String)
    name = Column(String)
    employee_id = Column(String, nullable=True)


class Employee(Base):
    __tablename__ = "employees"
    id = Column(Integer, primary_key=True)
    employee_id = Column(String, unique=True)
    first_name = Column(String)
    last_name = Column(String)
    email = Column(String)
    department = Column(String)
    manager = Column(String)
    status = Column(String, default="active")
    title = Column(String)
    location = Column(String, default="NYC")
    effective_date = Column(String)
    source = Column(String, default="workday_simulated")
    created_at = Column(DateTime, default=now)
    updated_at = Column(DateTime, default=now, onupdate=now)


class LifecycleEvent(Base):
    __tablename__ = "lifecycle_events"
    id = Column(Integer, primary_key=True)
    employee_id = Column(String)
    event_type = Column(String)
    status = Column(String, default="pending_approval")
    payload = Column(JSON)
    effective_date = Column(String)
    sla_hours = Column(Integer, default=48)
    approver_role = Column(String, default="Hiring Manager")
    delegated_to = Column(String, nullable=True)
    escalated = Column(Boolean, default=False)
    created_at = Column(DateTime, default=now)
    created_by = Column(String)


class Task(Base):
    __tablename__ = "tasks"
    id = Column(Integer, primary_key=True)
    event_id = Column(Integer, ForeignKey("lifecycle_events.id"))
    title = Column(String)
    owner_role = Column(String)
    status = Column(String, default="open")
    sla_hours = Column(Integer, default=24)


class ExternalRecord(Base):
    __tablename__ = "external_records"
    id = Column(Integer, primary_key=True)
    system = Column(String)
    employee_id = Column(String)
    department = Column(String)
    manager = Column(String)
    email = Column(String, nullable=True)
    active = Column(Boolean, default=True)
    present = Column(Boolean, default=True)
    updated_at = Column(DateTime, default=now, onupdate=now)


class AdapterState(Base):
    __tablename__ = "adapter_states"
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True)
    outage = Column(Boolean, default=False)
    latency_ms = Column(Integer, default=12)
    last_checked = Column(DateTime, default=now)


class IntegrationEvent(Base):
    __tablename__ = "integration_events"
    id = Column(Integer, primary_key=True)
    system = Column(String)
    event_type = Column(String)
    payload = Column(JSON)
    status = Column(String, default="pending")
    attempts = Column(Integer, default=0)
    idempotency_key = Column(String, unique=True)
    last_error = Column(String, nullable=True)
    latency_ms = Column(Integer, nullable=True)
    next_retry_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=now)


class WebhookReceipt(Base):
    __tablename__ = "webhook_receipts"
    id = Column(Integer, primary_key=True)
    source = Column(String)
    idempotency_key = Column(String, unique=True)
    payload = Column(JSON)


class Mapping(Base):
    __tablename__ = "mappings"
    id = Column(Integer, primary_key=True)
    source = Column(String)
    target = Column(String)
    source_field = Column(String)
    target_field = Column(String)
    version = Column(Integer, default=1)
    active = Column(Boolean, default=True)


class SyncWatermark(Base):
    __tablename__ = "sync_watermarks"
    id = Column(Integer, primary_key=True)
    system = Column(String, unique=True)
    watermark = Column(DateTime, nullable=True)
    last_run = Column(DateTime, nullable=True)
    last_count = Column(Integer, default=0)


class Lineage(Base):
    __tablename__ = "lineage"
    id = Column(Integer, primary_key=True)
    employee_id = Column(String)
    source = Column(String)
    target = Column(String)
    fields_changed = Column(JSON)
    mapping_version = Column(Integer, default=1)
    synced_at = Column(DateTime, default=now)


class EventLog(Base):
    __tablename__ = "event_logs"
    id = Column(Integer, primary_key=True)
    event_type = Column(String)
    entity = Column(String)
    payload = Column(JSON)
    actor = Column(String)
    created_at = Column(DateTime, default=now)


class ApiMetric(Base):
    __tablename__ = "api_metrics"
    id = Column(Integer, primary_key=True)
    endpoint = Column(String)
    status = Column(Integer)
    latency_ms = Column(Integer)
    created_at = Column(DateTime, default=now)


class ReconRun(Base):
    __tablename__ = "reconciliation_runs"
    id = Column(Integer, primary_key=True)
    counts = Column(JSON)
    scope = Column(String, nullable=True)
    created_at = Column(DateTime, default=now)


class ReconException(Base):
    __tablename__ = "reconciliation_exceptions"
    id = Column(Integer, primary_key=True)
    run_id = Column(Integer)
    employee_id = Column(String)
    rule = Column(String)
    severity = Column(String)
    detail = Column(String)
    proposed_fix = Column(String)
    status = Column(String, default="open")


class WorkflowDef(Base):
    __tablename__ = "workflow_definitions"
    id = Column(Integer, primary_key=True)
    name = Column(String)
    schedule = Column(String)
    description = Column(String)
    sla_hours = Column(Integer, default=24)
    trigger = Column(String, default="manual")
    event_type = Column(String, nullable=True)
    steps = Column(JSON, default=list)


class WorkflowRun(Base):
    __tablename__ = "workflow_runs"
    id = Column(Integer, primary_key=True)
    workflow_id = Column(Integer)
    employee_id = Column(String, nullable=True)
    status = Column(String)
    detail = Column(String)
    context = Column(JSON, default=dict)
    escalated = Column(Boolean, default=False)
    created_at = Column(DateTime, default=now)
    finished_at = Column(DateTime, nullable=True)


class WorkflowStepRun(Base):
    __tablename__ = "workflow_step_runs"
    id = Column(Integer, primary_key=True)
    run_id = Column(Integer, ForeignKey("workflow_runs.id"))
    step_key = Column(String)
    step_type = Column(String)
    title = Column(String)
    status = Column(String, default="pending")
    parallel_group = Column(String, nullable=True)
    attempts = Column(Integer, default=0)
    detail = Column(String, nullable=True)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)


class Audit(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    actor = Column(String)
    action = Column(String)
    entity = Column(String)
    detail = Column(String)
    created_at = Column(DateTime, default=now)


class ImportBatch(Base):
    __tablename__ = "import_batches"
    id = Column(Integer, primary_key=True)
    loaded = Column(Integer)
    quarantined = Column(Integer)
    summary = Column(JSON)


class Quarantine(Base):
    __tablename__ = "import_quarantine"
    id = Column(Integer, primary_key=True)
    batch_id = Column(Integer)
    row_data = Column(JSON)
    reason = Column(String)
