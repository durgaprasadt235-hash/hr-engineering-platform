import os, json, uuid, hashlib, hmac, base64, csv, io, asyncio, logging, time
from datetime import datetime, timezone, timedelta
from fastapi import FastAPI, Depends, Request, HTTPException, UploadFile, File, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel
from .database import Base, engine, get_db, SessionLocal, ensure_schema
from .models import *
from .services.lifecycle import TASKS, validate_transition
from .services.reconciliation import run_rules
from .services.integrations import ADAPTERS, ADAPTER_NAMES, SYNC_SYSTEMS, verify_signature
from .services.workflows import DEFS

Base.metadata.create_all(bind=engine)
ensure_schema()
app = FastAPI(title="Enterprise HR Automation and Orchestration Platform", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
logging.basicConfig(level=logging.INFO)
SECRET = os.getenv("JWT_SECRET", "change-me")
subscribers = []
_rate = {}

ROLES = ["HR Administrator", "HR Operations Specialist", "Hiring Manager", "IT Administrator", "Employee", "Integration Engineer", "Compliance Auditor", "System Administrator"]
PERMS = {
    "System Administrator": {"*"},
    "HR Administrator": {"lifecycle_write", "approvals", "recon_write", "import", "employees_write", "workflows_run", "sim", "monitoring", "data_write", "tasks"},
    "HR Operations Specialist": {"lifecycle_write", "recon_write", "import", "employees_write", "workflows_run", "sim", "monitoring", "tasks"},
    "Hiring Manager": {"approvals", "monitoring", "tasks"},
    "IT Administrator": {"tasks", "monitoring", "workflows_run"},
    "Integration Engineer": {"integrations", "workflows_run", "sim", "monitoring", "recon_write"},
    "Compliance Auditor": {"monitoring"},
    "Employee": set(),
}
READ_ONLY = {"Compliance Auditor", "Employee"}
UNMASKED = {"HR Administrator", "HR Operations Specialist", "System Administrator"}
MANDATORY = ["employee_id", "first_name", "last_name", "email", "department", "manager"]


def has_perm(user, perm):
    perms = PERMS.get(user["role"], set())
    return "*" in perms or perm in perms


def require_perm(perm):
    def dep(user=Depends(current)):
        if not has_perm(user, perm):
            raise HTTPException(403, "Forbidden for role " + user["role"])
        return user
    return dep


def audit(db, actor, action, entity, detail=""):
    db.add(Audit(actor=actor, action=action, entity=entity, detail=str(detail)[:500]))


def emit(db, event_type, entity, payload=None, actor="system"):
    db.add(EventLog(event_type=event_type, entity=str(entity), payload=payload or {}, actor=actor))


async def broadcast(msg):
    for q in list(subscribers):
        q.put_nowait(msg)


def rate_limit(req: Request, limit: int):
    key = (req.client.host if req.client else "local", req.url.path)
    now_ts = time.time()
    hits = [t for t in _rate.get(key, []) if now_ts - t < 60]
    if len(hits) >= limit:
        raise HTTPException(429, "Rate limit exceeded")
    hits.append(now_ts)
    _rate[key] = hits


@app.middleware("http")
async def rid_and_metrics(req, call):
    req.state.rid = str(uuid.uuid4())
    start = time.time()
    r = await call(req)
    r.headers["X-Request-ID"] = req.state.rid
    if not req.url.path.endswith("/events/stream"):
        try:
            db = SessionLocal()
            db.add(ApiMetric(endpoint=req.url.path, status=r.status_code, latency_ms=int((time.time() - start) * 1000)))
            db.commit()
            db.close()
        except Exception:
            pass
    return r


@app.exception_handler(HTTPException)
async def http_err(req, exc):
    detail = exc.detail
    content = {"error": {"code": str(exc.status_code), "message": str(detail), "request_id": getattr(req.state, "rid", "")}}
    if isinstance(detail, dict):
        content["error"].update(detail)
        content["error"]["message"] = detail.get("message", str(exc.status_code))
    return JSONResponse(status_code=exc.status_code, content=content)


@app.exception_handler(Exception)
async def err(req, exc):
    code = getattr(exc, "status_code", 500)
    detail = getattr(exc, "detail", exc)
    content = {"error": {"code": str(code), "message": str(detail), "request_id": getattr(req.state, "rid", "")}}
    if isinstance(detail, dict):
        content["error"].update(detail)
        content["error"]["message"] = detail.get("message", str(code))
    return JSONResponse(status_code=code, content=content)


def make_token(user):
    payload = base64.urlsafe_b64encode(json.dumps({"email": user.email, "role": user.role, "name": user.name, "employee_id": user.employee_id}).encode()).decode()
    sig = hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return payload + "." + sig


def current(req: Request):
    h = req.headers.get("Authorization", "")
    if not h.startswith("Bearer "):
        raise HTTPException(401, "Missing token")
    tok = h[7:]
    try:
        payload, sig = tok.rsplit(".", 1)
        if not hmac.compare_digest(hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest(), sig):
            raise Exception()
        return json.loads(base64.urlsafe_b64decode(payload))
    except Exception:
        raise HTTPException(401, "Invalid token")


def require_write(user=Depends(current)):
    if user["role"] in READ_ONLY:
        raise HTTPException(403, "Read-only role")
    return user


def mask(emp, role, viewer_employee_id=None):
    email, eid = emp.email, emp.employee_id
    own = viewer_employee_id and viewer_employee_id == emp.employee_id
    if role not in UNMASKED and not own:
        if email and "@" in email:
            email = email[0] + "***@" + email.split("@")[1]
        eid = (eid[:3] + "***") if eid else eid
    return {"id": emp.id, "employee_id": eid, "first_name": emp.first_name, "last_name": emp.last_name, "email": email, "department": emp.department, "manager": emp.manager, "status": emp.status, "title": emp.title, "location": emp.location, "effective_date": emp.effective_date, "source": emp.source, "updated_at": str(emp.updated_at)}


def validate_employee(data: dict):
    errors = []
    for f in MANDATORY:
        if not data.get(f):
            errors.append({"field": f, "error": "Mandatory field missing"})
    if data.get("email") and "@" not in str(data["email"]):
        errors.append({"field": "email", "error": "Invalid email"})
    return errors


def adapter_state(db, name):
    st = db.query(AdapterState).filter_by(name=name).first()
    if not st:
        st = AdapterState(name=name, outage=False, latency_ms=12)
        db.add(st)
        db.flush()
    return st


def adapter_down(db, name):
    return adapter_state(db, name).outage


def mapping_version(db, target):
    m = db.query(Mapping).filter_by(target=target).order_by(Mapping.version.desc()).first()
    return m.version if m else 1


def sync_employee(db, emp, system, actor, action=None):
    """Upsert one external record with lineage. Raises RuntimeError when the simulated adapter is down."""
    if adapter_down(db, system):
        raise RuntimeError(f"Adapter {system} unavailable (simulated outage)")
    start = time.time()
    rec = db.query(ExternalRecord).filter_by(system=system, employee_id=emp.employee_id).first()
    desired_active = emp.status == "active"
    if action == "deactivate":
        desired_active = False
    if action == "return_equipment":
        desired_active = False
    changed = []
    if not rec:
        rec = ExternalRecord(system=system, employee_id=emp.employee_id, department=emp.department, manager=emp.manager, email=emp.email, active=desired_active, present=True)
        db.add(rec)
        changed = ["created"]
    else:
        for field, val in [("department", emp.department), ("manager", emp.manager), ("email", emp.email), ("active", desired_active), ("present", True)]:
            if getattr(rec, field) != val:
                changed.append(field)
                setattr(rec, field, val)
        rec.updated_at = datetime.now(timezone.utc)
    db.flush()
    db.add(Lineage(employee_id=emp.employee_id, source="workday", target=system, fields_changed=changed or ["no_change"], mapping_version=mapping_version(db, system)))
    st = adapter_state(db, system)
    st.latency_ms = max(1, int((time.time() - start) * 1000))
    st.last_checked = datetime.now(timezone.utc)
    return rec


def get_employee(db, eid):
    emp = db.query(Employee).filter_by(employee_id=eid).first()
    if not emp:
        raise HTTPException(404, "Employee not found")
    return emp


def scoped_recon(db, actor, employee_id=None):
    emps = db.query(Employee).filter_by(employee_id=employee_id).all() if employee_id else db.query(Employee).all()
    ext = db.query(ExternalRecord).all()
    results = run_rules(emps, ext)
    run = ReconRun(counts={}, scope=employee_id or "all")
    db.add(run)
    db.flush()
    counts = {}
    for eid, rule, sev, detail, fix in results:
        db.add(ReconException(run_id=run.id, employee_id=eid, rule=rule, severity=sev, detail=detail, proposed_fix=fix))
        counts[sev] = counts.get(sev, 0) + 1
    run.counts = counts
    audit(db, actor, "reconciliation.run", str(run.id), str(counts))
    return run, counts, len(results)


def create_workflow_run(db, wf, employee_id, actor, context=None):
    run = WorkflowRun(workflow_id=wf.id, employee_id=employee_id, status="running", detail="", context=context or {})
    db.add(run)
    db.flush()
    for s in (wf.steps or []):
        db.add(WorkflowStepRun(run_id=run.id, step_key=s["key"], step_type=s["type"], title=s["title"], parallel_group=s.get("parallel_group")))
    db.flush()
    audit(db, actor, "workflow.start", wf.name, employee_id or "")
    return run


def execute_workflow(db, run, actor):
    wf = db.query(WorkflowDef).get(run.workflow_id)
    steps_def = {s["key"]: s for s in (wf.steps or [])}
    emp = db.query(Employee).filter_by(employee_id=run.employee_id).first() if run.employee_id else None
    if run.status == "cancelled":
        return run
    run.status = "running"
    while True:
        step_runs = {s.step_key: s for s in db.query(WorkflowStepRun).filter_by(run_id=run.id).all()}
        progressed = False
        for key, sdef in steps_def.items():
            sr = step_runs[key]
            if sr.status != "pending":
                continue
            deps = sdef.get("depends_on", [])
            if not all(step_runs[d].status in ("completed", "skipped") for d in deps):
                continue
            cond = sdef.get("condition")
            if cond and emp is not None and str(getattr(emp, cond["field"], "")) != str(cond["equals"]):
                sr.status = "skipped"
                sr.detail = f"Condition {cond['field']}={cond['equals']} not met"
                sr.finished_at = datetime.now(timezone.utc)
                progressed = True
                continue
            if sdef["type"] == "approval":
                sr.status = "waiting_approval"
                sr.started_at = datetime.now(timezone.utc)
                run.status = "waiting_approval"
                emit(db, "ApprovalRequested", run.id, {"step": key, "employee_id": run.employee_id, "approver_role": sdef.get("approver_role")}, actor)
                audit(db, actor, "workflow.approval_requested", str(run.id), key)
                db.flush()
                return run
            sr.status = "running"
            sr.started_at = datetime.now(timezone.utc)
            sr.attempts += 1
            try:
                detail = run_step(db, run, sdef, emp, actor)
                sr.status = "completed"
                sr.detail = detail
                sr.finished_at = datetime.now(timezone.utc)
            except Exception as ex:
                sr.status = "failed"
                sr.detail = str(ex)
                sr.finished_at = datetime.now(timezone.utc)
                run.status = "failed"
                run.detail = f"Step {key} failed: {ex}"
                emit(db, "WorkflowFailed", run.id, {"step": key, "error": str(ex), "employee_id": run.employee_id}, actor)
                audit(db, actor, "workflow.failed", str(run.id), key)
                db.flush()
                return run
            progressed = True
        if not progressed:
            break
    step_runs = db.query(WorkflowStepRun).filter_by(run_id=run.id).all()
    if all(s.status in ("completed", "skipped") for s in step_runs):
        run.status = "completed"
        run.finished_at = datetime.now(timezone.utc)
        run.detail = "All steps completed"
        emit(db, "WorkflowCompleted", run.id, {"employee_id": run.employee_id, "workflow": wf.name}, actor)
        audit(db, actor, "workflow.completed", str(run.id), wf.name)
    db.flush()
    return run


def run_step(db, run, sdef, emp, actor):
    t = sdef["type"]
    if t == "validation":
        if emp is None:
            return "No employee context; validation skipped"
        errors = validate_employee({"employee_id": emp.employee_id, "first_name": emp.first_name, "last_name": emp.last_name, "email": emp.email, "department": emp.department, "manager": emp.manager})
        if errors:
            raise RuntimeError("Validation failed: " + ", ".join(e["field"] for e in errors))
        return "Mandatory attributes valid"
    if t == "integration":
        system = sdef["system"]
        if emp is None:
            raise RuntimeError("Integration step needs an employee")
        sync_employee(db, emp, system, actor, action=sdef.get("action"))
        key = f"wf-{run.id}-{sdef['key']}-{uuid.uuid4()}"
        db.add(IntegrationEvent(system=system, event_type=sdef["key"], payload={"employee_id": emp.employee_id, "run_id": run.id}, status="sent", attempts=1, idempotency_key=key, latency_ms=adapter_state(db, system).latency_ms))
        return f"Synced to {system} (SIMULATED)"
    if t == "notification":
        if adapter_down(db, "notifications"):
            raise RuntimeError("Adapter notifications unavailable (simulated outage)")
        key = f"wf-{run.id}-{sdef['key']}-{uuid.uuid4()}"
        db.add(IntegrationEvent(system="notifications", event_type="notification", payload={"employee_id": run.employee_id, "run_id": run.id, "title": sdef["title"]}, status="sent", attempts=1, idempotency_key=key))
        return "Notification sent (SIMULATED)"
    if t == "task":
        if sdef.get("action") == "reconcile":
            run_r, counts, total = scoped_recon(db, actor, run.employee_id)
            return f"Scoped reconciliation run {run_r.id}: {total} exceptions {counts}"
        return sdef["title"] + " completed"
    if t == "condition":
        return "Condition evaluated"
    return "Completed"


def run_view(db, run):
    wf = db.query(WorkflowDef).get(run.workflow_id)
    steps = db.query(WorkflowStepRun).filter_by(run_id=run.id).order_by(WorkflowStepRun.id).all()
    escalated = run.escalated or (run.status in ("running", "waiting_approval") and wf is not None and run.created_at is not None and run.created_at.replace(tzinfo=timezone.utc) + timedelta(hours=wf.sla_hours or 24) < datetime.now(timezone.utc))
    return {"id": run.id, "workflow_id": run.workflow_id, "workflow_name": wf.name if wf else "", "employee_id": run.employee_id, "status": run.status, "detail": run.detail, "escalated": bool(escalated), "created_at": str(run.created_at), "steps": [{"step_key": s.step_key, "type": s.step_type, "title": s.title, "status": s.status, "parallel_group": s.parallel_group, "attempts": s.attempts, "detail": s.detail} for s in steps]}


def trigger_workflow(db, event_type, employee_id, actor):
    wf = db.query(WorkflowDef).filter_by(event_type=event_type).first()
    if not wf:
        return None
    run = create_workflow_run(db, wf, employee_id, actor, {"event_type": event_type})
    return execute_workflow(db, run, actor)


SEED_USERS = [
    ("admin@demo.local", "HR Administrator", "HR Administrator", None),
    ("hrops@demo.local", "HR Operations Specialist", "HR Operations Specialist", None),
    ("manager@demo.local", "Hiring Manager", "Hiring Manager", None),
    ("itadmin@demo.local", "IT Administrator", "IT Administrator", None),
    ("employee@demo.local", "Employee", "Employee", "E1001"),
    ("integrations@demo.local", "Integration Engineer", "Integration Engineer", None),
    ("auditor@demo.local", "Compliance Auditor", "Compliance Auditor", None),
    ("sysadmin@demo.local", "System Administrator", "System Administrator", None),
]


def ensure_defaults(db):
    created = False
    for email, role, name, eid in SEED_USERS:
        if not db.query(User).filter_by(email=email).first():
            db.add(User(email=email, password="demo1234", role=role, name=name, employee_id=eid))
            created = True
    for name in ADAPTER_NAMES:
        if not db.query(AdapterState).filter_by(name=name).first():
            db.add(AdapterState(name=name, outage=False, latency_ms=12))
            created = True
    for target in SYNC_SYSTEMS:
        for f in ["department", "manager", "email"]:
            if not db.query(Mapping).filter_by(source="workday", target=target, source_field=f).first():
                db.add(Mapping(source="workday", target=target, source_field=f, target_field=f, version=1))
                created = True
        if not db.query(SyncWatermark).filter_by(system=target).first():
            db.add(SyncWatermark(system=target, watermark=datetime(2026, 1, 1, tzinfo=timezone.utc), last_count=0))
            created = True
    for d in DEFS:
        if not db.query(WorkflowDef).filter_by(name=d["name"]).first():
            db.add(WorkflowDef(name=d["name"], schedule=d["schedule"], description=d["description"], sla_hours=d["sla_hours"], trigger=d["trigger"], event_type=d["event_type"], steps=d["steps"]))
            created = True
    return created


@app.post("/api/seed")
def seed(db: Session = Depends(get_db)):
    created = ensure_defaults(db)
    if not db.query(Employee).first():
        created = True
        emps = [("E1001", "Ava", "Chen", "ava@synthetic.local", "Engineering", "M. Rao", "active", "Engineer"), ("E1002", "Ben", "Ortiz", "ben@synthetic.local", "Finance", "S. Lee", "active", "Analyst"), ("E1003", "Cara", "Ng", "cara@synthetic.local", "HR", "M. Rao", "terminated", "Specialist"), ("E1004", "Dev", "Patel", "dev@synthetic.local", "Engineering", "S. Lee", "active", "Engineer")]
        for eid, fn, ln, em, dept, mgr, st, title in emps:
            db.add(Employee(employee_id=eid, first_name=fn, last_name=ln, email=em, department=dept, manager=mgr, status=st, title=title, effective_date="2026-01-01"))
        ext = [
            ("identity", "E1001", "Engineering", "M. Rao", True), ("payroll", "E1001", "Engineering", "M. Rao", True), ("enterprise_db", "E1001", "Engineering", "M. Rao", True), ("internal_hr_app", "E1001", "Engineering", "M. Rao", True),
            ("identity", "E1002", "Finance", "S. Lee", True), ("payroll", "E1002", "Finance", "S. Lee", True), ("enterprise_db", "E1002", "Finance", "Wrong Mgr", True),
            ("identity", "E1003", "HR", "M. Rao", True),
            ("identity", "E1004", "Operations", "S. Lee", True),
        ]
        for system, eid, dept, mgr, active in ext:
            db.add(ExternalRecord(system=system, employee_id=eid, department=dept, manager=mgr, active=active, present=True))
    db.commit()
    return {"seeded": created}


class Login(BaseModel):
    email: str
    password: str


@app.post("/api/auth/login")
def login(b: Login, db: Session = Depends(get_db)):
    u = db.query(User).filter_by(email=b.email).first()
    if not u or u.password != b.password:
        raise HTTPException(401, "Invalid credentials")
    perms = sorted(PERMS.get(u.role, set()))
    return {"token": make_token(u), "user": {"email": u.email, "role": u.role, "name": u.name, "employee_id": u.employee_id, "permissions": perms}}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready(db: Session = Depends(get_db)):
    db.execute(__import__("sqlalchemy").text("SELECT 1"))
    return {"status": "ready"}


@app.get("/api/dashboard")
def dash(user=Depends(current), db: Session = Depends(get_db)):
    today = datetime.now(timezone.utc).date().isoformat()
    ev = db.query(LifecycleEvent).all()
    exc = db.query(ReconException).filter_by(status="open").all()
    sev = {}
    for e in exc:
        sev[e.severity] = sev.get(e.severity, 0) + 1
    dept_activity = {}
    for e in db.query(Employee).all():
        dept_activity[e.department] = dept_activity.get(e.department, 0) + 1
    metrics = db.query(ApiMetric).all()
    avg_latency = int(sum(m.latency_ms or 0 for m in metrics) / len(metrics)) if metrics else 0
    runs = db.query(WorkflowRun).all()
    onboarding = sum(1 for r in runs if (db.query(WorkflowDef).get(r.workflow_id) or WorkflowDef(name="")).name == "Employee Onboarding")
    offboarding = sum(1 for r in runs if (db.query(WorkflowDef).get(r.workflow_id) or WorkflowDef(name="")).name == "Employee Offboarding")
    sync_status = {w.system: {"watermark": str(w.watermark), "last_count": w.last_count} for w in db.query(SyncWatermark).all()}
    adapters = {a.name: ("down" if a.outage else "healthy") for a in db.query(AdapterState).all()}
    return {
        "employees": db.query(Employee).count(),
        "events_today": sum(1 for e in ev if str(e.created_at)[:10] == today),
        "pending_approvals": sum(1 for e in ev if e.status == "pending_approval") + db.query(WorkflowStepRun).filter_by(status="waiting_approval").count(),
        "open_exceptions": sev,
        "integrations": adapters,
        "failed_integrations": db.query(IntegrationEvent).filter_by(status="dlq").count() + sum(1 for v in adapters.values() if v == "down"),
        "sync_status": sync_status,
        "department_activity": dept_activity,
        "workflow_runs": len(runs),
        "active_workflows": sum(1 for r in runs if r.status in ("running", "waiting_approval")),
        "onboarding": onboarding,
        "offboarding": offboarding,
        "metrics": {"avg_latency_ms": avg_latency, "failed_api_requests": sum(1 for m in metrics if m.status >= 400)},
    }


@app.get("/api/employees")
def emps(user=Depends(current), db: Session = Depends(get_db)):
    q = db.query(Employee).order_by(Employee.last_name)
    if user["role"] == "Employee":
        q = q.filter_by(employee_id=user.get("employee_id"))
    return [mask(e, user["role"], user.get("employee_id")) for e in q.all()]


def sync_status_for(db, eid):
    out = {}
    for system in SYNC_SYSTEMS:
        rec = db.query(ExternalRecord).filter_by(system=system, employee_id=eid).first()
        out[system] = {"present": bool(rec and rec.present), "active": bool(rec and rec.active), "department": rec.department if rec else None, "manager": rec.manager if rec else None}
    return out


@app.get("/api/employees/{eid}")
def emp360(eid: str, user=Depends(current), db: Session = Depends(get_db)):
    if user["role"] == "Employee" and user.get("employee_id") != eid:
        raise HTTPException(403, "Employees can view only their own record")
    e = get_employee(db, eid)
    ev = db.query(LifecycleEvent).filter_by(employee_id=eid).all()
    au = db.query(Audit).filter(Audit.entity.contains(eid)).all()
    lineage = db.query(Lineage).filter_by(employee_id=eid).order_by(Lineage.id.desc()).limit(50).all()
    runs = db.query(WorkflowRun).filter_by(employee_id=eid).order_by(WorkflowRun.id.desc()).all()
    return {
        "employee": mask(e, user["role"], user.get("employee_id")),
        "timeline": [{"type": x.event_type, "status": x.status, "effective_date": x.effective_date} for x in ev],
        "sync_status": sync_status_for(db, eid),
        "lineage": [{"source": l.source, "target": l.target, "fields_changed": l.fields_changed, "mapping_version": l.mapping_version, "synced_at": str(l.synced_at)} for l in lineage],
        "workflow_runs": [run_view(db, r) for r in runs],
        "audit": [{"action": a.action, "actor": a.actor, "detail": a.detail} for a in au],
    }


@app.get("/api/employees/{eid}/offboarding-report")
def offboarding_report(eid: str, user=Depends(current), db: Session = Depends(get_db)):
    if user["role"] == "Employee" and user.get("employee_id") != eid:
        raise HTTPException(403, "Forbidden")
    e = get_employee(db, eid)
    sync = sync_status_for(db, eid)
    runs = [run_view(db, r) for r in db.query(WorkflowRun).filter_by(employee_id=eid).order_by(WorkflowRun.id.desc()).all()]
    au = db.query(Audit).filter(Audit.entity.contains(eid)).all()
    return {
        "employee_id": eid,
        "status": e.status,
        "identity_active": sync["identity"]["active"],
        "equipment_returned": sync["itsm"]["present"] and not sync["itsm"]["active"],
        "sync_status": sync,
        "workflow_runs": runs,
        "audit": [{"action": a.action, "actor": a.actor, "detail": a.detail, "created_at": str(a.created_at)} for a in au],
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "evidence_note": "Simulated systems; synthetic data",
    }


class EmpIn(BaseModel):
    employee_id: str
    first_name: str
    last_name: str
    email: str
    department: str
    manager: str
    title: str = ""


@app.post("/api/employees")
def create_emp(b: EmpIn, user=Depends(require_perm("employees_write")), db: Session = Depends(get_db)):
    errors = validate_employee(b.model_dump())
    if errors:
        raise HTTPException(422, {"message": "Validation failed", "errors": errors})
    if db.query(Employee).filter_by(employee_id=b.employee_id).first() or db.query(Employee).filter_by(email=b.email).first():
        raise HTTPException(409, {"message": "Duplicate employee", "errors": [{"field": "employee_id", "error": "Duplicate employee_id or email"}]})
    e = Employee(**b.model_dump(), effective_date="2026-01-01")
    db.add(e)
    audit(db, user["email"], "employee.create", b.employee_id)
    emit(db, "EmployeeCreated", b.employee_id, {}, user["email"])
    db.commit()
    return mask(e, user["role"])


class LCIn(BaseModel):
    employee_id: str
    event_type: str
    effective_date: str = "2026-12-15"
    payload: dict = {}


@app.post("/api/lifecycle")
async def create_lc(b: LCIn, user=Depends(require_perm("lifecycle_write")), db: Session = Depends(get_db)):
    if b.event_type not in TASKS:
        raise HTTPException(400, "Unknown event_type")
    get_employee(db, b.employee_id)
    ev = LifecycleEvent(employee_id=b.employee_id, event_type=b.event_type, payload=b.payload, effective_date=b.effective_date, created_by=user["email"])
    db.add(ev)
    db.flush()
    for title, role in TASKS[b.event_type]:
        db.add(Task(event_id=ev.id, title=title, owner_role=role))
    key = f"lc-{ev.id}-{uuid.uuid4()}"
    db.add(IntegrationEvent(system="identity", event_type=b.event_type, payload={"employee_id": b.employee_id}, idempotency_key=key))
    audit(db, user["email"], "lifecycle.create", b.employee_id, b.event_type)
    emit(db, "ApprovalRequested", b.employee_id, {"lifecycle_id": ev.id, "event_type": b.event_type}, user["email"])
    db.commit()
    await broadcast({"type": "lifecycle", "event_type": b.event_type, "employee_id": b.employee_id})
    return {"id": ev.id, "status": ev.status}


def lc_escalated(e):
    if e.status != "pending_approval" or not e.created_at:
        return False
    return e.created_at.replace(tzinfo=timezone.utc) + timedelta(hours=e.sla_hours or 48) < datetime.now(timezone.utc)


@app.get("/api/lifecycle")
def list_lc(user=Depends(current), db: Session = Depends(get_db)):
    q = db.query(LifecycleEvent).order_by(LifecycleEvent.id.desc())
    if user["role"] == "Employee":
        q = q.filter_by(employee_id=user.get("employee_id"))
    out = []
    for e in q.all():
        tasks = db.query(Task).filter_by(event_id=e.id).all()
        out.append({"id": e.id, "employee_id": e.employee_id, "event_type": e.event_type, "status": e.status, "effective_date": e.effective_date, "approver_role": e.approver_role, "delegated_to": e.delegated_to, "escalated": lc_escalated(e), "tasks": [{"id": t.id, "title": t.title, "owner_role": t.owner_role, "status": t.status} for t in tasks]})
    return out


def can_approve(user, ev):
    if user["role"] in ("System Administrator", "HR Administrator"):
        return True
    if ev.delegated_to and ev.delegated_to == user["email"]:
        return True
    return user["role"] == ev.approver_role


@app.post("/api/lifecycle/{eid}/approve")
def approve(eid: int, user=Depends(current), db: Session = Depends(get_db)):
    e = db.query(LifecycleEvent).get(eid)
    if not e:
        raise HTTPException(404, "Not found")
    if not can_approve(user, e):
        raise HTTPException(403, "Forbidden for role " + user["role"])
    try:
        validate_transition(e.status, "approved")
    except ValueError as ex:
        raise HTTPException(400, str(ex))
    e.status = "approved"
    emp = db.query(Employee).filter_by(employee_id=e.employee_id).first()
    if emp:
        if e.event_type == "termination":
            emp.status = "terminated"
        if e.event_type in ("hire", "rehire"):
            emp.status = "active"
        if e.event_type in ("transfer", "department_change") and (e.payload or {}).get("department"):
            emp.department = e.payload["department"]
        if e.event_type == "manager_change" and (e.payload or {}).get("manager"):
            emp.manager = e.payload["manager"]
        emp.effective_date = e.effective_date
        emp.updated_at = datetime.now(timezone.utc)
    audit(db, user["email"], "lifecycle.approve", e.employee_id, e.event_type)
    emit(db, "ApprovalCompleted", e.employee_id, {"lifecycle_id": e.id}, user["email"])
    db.commit()
    return {"status": e.status}


@app.post("/api/lifecycle/{eid}/reject")
def reject(eid: int, user=Depends(current), db: Session = Depends(get_db)):
    e = db.query(LifecycleEvent).get(eid)
    if not e:
        raise HTTPException(404, "Not found")
    if not can_approve(user, e):
        raise HTTPException(403, "Forbidden for role " + user["role"])
    try:
        validate_transition(e.status, "rejected")
    except ValueError as ex:
        raise HTTPException(400, str(ex))
    e.status = "rejected"
    audit(db, user["email"], "lifecycle.reject", e.employee_id)
    db.commit()
    return {"status": e.status}


class DelegateIn(BaseModel):
    to: str


@app.post("/api/lifecycle/{eid}/delegate")
def delegate(eid: int, b: DelegateIn, user=Depends(current), db: Session = Depends(get_db)):
    e = db.query(LifecycleEvent).get(eid)
    if not e:
        raise HTTPException(404, "Not found")
    if not (can_approve(user, e) or has_perm(user, "lifecycle_write")):
        raise HTTPException(403, "Forbidden for role " + user["role"])
    if e.status != "pending_approval":
        raise HTTPException(400, "Only pending approvals can be delegated")
    e.delegated_to = b.to
    audit(db, user["email"], "lifecycle.delegate", e.employee_id, b.to)
    db.commit()
    return {"status": e.status, "delegated_to": e.delegated_to}


@app.post("/api/lifecycle/tasks/{tid}/complete")
def complete_task(tid: int, user=Depends(current), db: Session = Depends(get_db)):
    t = db.query(Task).get(tid)
    if not t:
        raise HTTPException(404, "Not found")
    if user["role"] not in (t.owner_role, "System Administrator", "HR Administrator"):
        raise HTTPException(403, "Forbidden for role " + user["role"])
    t.status = "done"
    audit(db, user["email"], "task.complete", str(tid), t.title)
    db.commit()
    return {"status": t.status}


@app.post("/api/reconciliation/run")
def recon(payload: dict | None = Body(default=None), user=Depends(require_perm("recon_write")), db: Session = Depends(get_db)):
    employee_id = (payload or {}).get("employee_id")
    run, counts, total = scoped_recon(db, user["email"], employee_id)
    db.commit()
    return {"run_id": run.id, "counts": counts, "total": total, "scope": employee_id or "all"}


@app.get("/api/reconciliation/exceptions")
def excs(user=Depends(current), db: Session = Depends(get_db)):
    if user["role"] == "Employee":
        raise HTTPException(403, "Forbidden")
    return [{"id": e.id, "run_id": e.run_id, "employee_id": e.employee_id, "rule": e.rule, "severity": e.severity, "detail": e.detail, "proposed_fix": e.proposed_fix, "status": e.status} for e in db.query(ReconException).order_by(ReconException.id.desc()).all()]


@app.get("/api/reconciliation/runs")
def runs(user=Depends(current), db: Session = Depends(get_db)):
    return [{"id": r.id, "counts": r.counts, "scope": r.scope, "created_at": str(r.created_at)} for r in db.query(ReconRun).order_by(ReconRun.id.desc()).all()]


@app.post("/api/reconciliation/exceptions/{eid}/approve")
def exc_approve(eid: int, user=Depends(require_perm("recon_write")), db: Session = Depends(get_db)):
    e = db.query(ReconException).get(eid)
    if not e or e.status != "open":
        raise HTTPException(400, "Not open")
    emp = db.query(Employee).filter_by(employee_id=e.employee_id).first()
    if e.rule == "terminated_active_access":
        rec = db.query(ExternalRecord).filter_by(employee_id=e.employee_id, system="identity").first()
        if rec:
            rec.active = False
    elif e.rule == "missing_identity" and emp:
        sync_employee(db, emp, "identity", user["email"])
    elif e.rule == "payroll_missing" and emp:
        sync_employee(db, emp, "payroll", user["email"])
    elif e.rule == "department_mismatch" and emp:
        for system in ("identity", "internal_hr_app"):
            rec = db.query(ExternalRecord).filter_by(employee_id=e.employee_id, system=system).first()
            if rec and rec.department != emp.department:
                sync_employee(db, emp, system, user["email"])
    elif e.rule == "manager_mismatch" and emp:
        sync_employee(db, emp, "enterprise_db", user["email"])
    e.status = "applied"
    audit(db, user["email"], "exception.approve", e.employee_id, e.rule)
    db.commit()
    return {"status": e.status}


@app.post("/api/reconciliation/exceptions/{eid}/reject")
def exc_reject(eid: int, user=Depends(require_perm("recon_write")), db: Session = Depends(get_db)):
    e = db.query(ReconException).get(eid)
    e.status = "rejected"
    audit(db, user["email"], "exception.reject", e.employee_id, e.rule)
    db.commit()
    return {"status": e.status}


@app.get("/api/integrations")
def integrations(user=Depends(current), db: Session = Depends(get_db)):
    if user["role"] == "Employee":
        raise HTTPException(403, "Forbidden")
    ev = db.query(IntegrationEvent).order_by(IntegrationEvent.id.desc()).all()
    adapters = []
    for name in ADAPTER_NAMES:
        st = adapter_state(db, name)
        adapters.append({"name": name, "mode": "SIMULATED", "health": "down" if st.outage else "healthy", "outage": st.outage, "latency_ms": st.latency_ms})
    return {"adapters": adapters, "events": [{"id": e.id, "system": e.system, "event_type": e.event_type, "status": e.status, "attempts": e.attempts, "latency_ms": e.latency_ms, "last_error": e.last_error} for e in ev], "dlq": [{"id": e.id, "system": e.system} for e in ev if e.status == "dlq"], "sync_status": {w.system: {"watermark": str(w.watermark), "last_count": w.last_count} for w in db.query(SyncWatermark).all()}}


class OutageIn(BaseModel):
    down: bool


@app.post("/api/integrations/adapters/{name}/outage")
def outage(name: str, b: OutageIn, user=Depends(require_perm("integrations")), db: Session = Depends(get_db)):
    if name not in ADAPTER_NAMES:
        raise HTTPException(404, "Unknown adapter")
    st = adapter_state(db, name)
    st.outage = b.down
    st.last_checked = datetime.now(timezone.utc)
    audit(db, user["email"], "adapter.outage", name, str(b.down))
    emit(db, "IntegrationOutage" if b.down else "IntegrationRecovered", name, {"down": b.down}, user["email"])
    db.commit()
    return {"name": name, "health": "down" if b.down else "healthy"}


@app.post("/api/integrations/sync/{system}")
def incremental_sync(system: str, user=Depends(require_perm("integrations")), db: Session = Depends(get_db)):
    if system not in SYNC_SYSTEMS:
        raise HTTPException(404, "Unknown sync system")
    wm = db.query(SyncWatermark).filter_by(system=system).first()
    if not wm:
        wm = SyncWatermark(system=system, watermark=datetime(2026, 1, 1, tzinfo=timezone.utc))
        db.add(wm)
        db.flush()
    since = wm.watermark.replace(tzinfo=timezone.utc) if wm.watermark else datetime(2026, 1, 1, tzinfo=timezone.utc)
    emps = [e for e in db.query(Employee).all() if e.updated_at and e.updated_at.replace(tzinfo=timezone.utc) > since]
    synced = 0
    max_seen = since
    for emp in emps:
        sync_employee(db, emp, system, user["email"])
        synced += 1
        if emp.updated_at.replace(tzinfo=timezone.utc) > max_seen:
            max_seen = emp.updated_at.replace(tzinfo=timezone.utc)
    wm.watermark = max_seen
    wm.last_run = datetime.now(timezone.utc)
    wm.last_count = synced
    audit(db, user["email"], "integration.sync", system, str(synced))
    db.commit()
    return {"system": system, "synced": synced, "watermark": str(wm.watermark)}


def deliver_event(db, e):
    start = time.time()
    e.attempts += 1
    if adapter_down(db, e.system):
        e.last_error = "Adapter unavailable (simulated outage)"
        e.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=2 ** e.attempts)
        e.status = "dlq" if e.attempts >= 3 else "pending"
        return False
    e.status = "sent"
    e.last_error = None
    e.latency_ms = max(1, int((time.time() - start) * 1000))
    return True


@app.post("/api/integrations/events/{eid}/replay")
def replay(eid: int, user=Depends(require_perm("integrations")), db: Session = Depends(get_db)):
    e = db.query(IntegrationEvent).get(eid)
    if not e:
        raise HTTPException(404, "Not found")
    e.status = "pending"
    deliver_event(db, e)
    audit(db, user["email"], "integration.replay", str(eid), e.status)
    db.commit()
    return {"status": e.status, "attempts": e.attempts}


@app.post("/api/integrations/dispatch")
def dispatch(user=Depends(require_perm("integrations")), db: Session = Depends(get_db)):
    sent = failed = 0
    for e in db.query(IntegrationEvent).filter_by(status="pending").all():
        if deliver_event(db, e):
            sent += 1
        else:
            failed += 1
    db.commit()
    return {"sent": sent, "failed": failed}


@app.post("/api/webhooks/{source}")
async def webhook(source: str, req: Request, db: Session = Depends(get_db)):
    rate_limit(req, 60)
    body = await req.body()
    sig = req.headers.get("X-Signature", "")
    if not verify_signature(body, sig):
        raise HTTPException(401, "Bad signature")
    data = json.loads(body or b"{}")
    key = req.headers.get("X-Idempotency-Key") or data.get("idempotency_key") or str(uuid.uuid4())
    if db.query(WebhookReceipt).filter_by(idempotency_key=key).first():
        return {"duplicate": True}
    db.add(WebhookReceipt(source=source, idempotency_key=key, payload=data))
    db.add(IntegrationEvent(system=source, event_type=data.get("event_type", "webhook"), payload=data, idempotency_key="wh-" + key))
    db.commit()
    await broadcast({"type": "webhook", "source": source})
    return {"accepted": True}


class SimIn(BaseModel):
    event_type: str
    employee: dict = {}


@app.post("/api/sim/workday/events")
async def workday_sim(b: SimIn, req: Request, user=Depends(require_perm("sim")), db: Session = Depends(get_db)):
    rate_limit(req, 30)
    data = b.employee or {}
    if b.event_type == "EmployeeCreated":
        errors = validate_employee(data)
        if errors:
            raise HTTPException(422, {"message": "Validation failed", "errors": errors})
        if db.query(Employee).filter_by(employee_id=data["employee_id"]).first() or db.query(Employee).filter_by(email=data["email"]).first():
            raise HTTPException(409, {"message": "Duplicate employee", "errors": [{"field": "employee_id", "error": "Duplicate employee_id or email"}]})
        emp = Employee(employee_id=data["employee_id"], first_name=data["first_name"], last_name=data["last_name"], email=data["email"], department=data["department"], manager=data["manager"], title=data.get("title", ""), location=data.get("location", "NYC"), status="active", effective_date=data.get("effective_date", "2026-12-15"), source="workday_simulated")
        db.add(emp)
        db.flush()
        emit(db, "EmployeeCreated", emp.employee_id, {"source": "workday_simulated"}, user["email"])
        audit(db, user["email"], "workday.sim.create", emp.employee_id)
        run = trigger_workflow(db, "EmployeeCreated", emp.employee_id, user["email"])
        db.commit()
        await broadcast({"type": "EmployeeCreated", "employee_id": emp.employee_id})
        return {"employee_id": emp.employee_id, "workflow_run_id": run.id if run else None, "workflow_status": run.status if run else None}
    if b.event_type == "EmployeeUpdated":
        eid = data.get("employee_id")
        if not eid:
            raise HTTPException(422, {"message": "Validation failed", "errors": [{"field": "employee_id", "error": "Mandatory field missing"}]})
        emp = get_employee(db, eid)
        merged = {"employee_id": emp.employee_id, "first_name": data.get("first_name", emp.first_name), "last_name": data.get("last_name", emp.last_name), "email": data.get("email", emp.email), "department": data.get("department", emp.department), "manager": data.get("manager", emp.manager)}
        errors = validate_employee(merged)
        if errors:
            raise HTTPException(422, {"message": "Validation failed", "errors": errors})
        dept_changed = merged["department"] != emp.department
        for f in ["first_name", "last_name", "email", "department", "manager"]:
            setattr(emp, f, merged[f])
        if data.get("title"):
            emp.title = data["title"]
        emp.updated_at = datetime.now(timezone.utc)
        db.flush()
        emit(db, "EmployeeUpdated", emp.employee_id, {"department_changed": dept_changed}, user["email"])
        audit(db, user["email"], "workday.sim.update", emp.employee_id)
        run = trigger_workflow(db, "EmployeeUpdated", emp.employee_id, user["email"]) if dept_changed else None
        db.commit()
        await broadcast({"type": "EmployeeUpdated", "employee_id": emp.employee_id})
        return {"employee_id": emp.employee_id, "workflow_run_id": run.id if run else None, "workflow_status": run.status if run else None}
    if b.event_type == "EmployeeTerminated":
        eid = data.get("employee_id")
        if not eid:
            raise HTTPException(422, {"message": "Validation failed", "errors": [{"field": "employee_id", "error": "Mandatory field missing"}]})
        emp = get_employee(db, eid)
        emp.status = "terminated"
        emp.effective_date = data.get("effective_date", emp.effective_date)
        emp.updated_at = datetime.now(timezone.utc)
        db.flush()
        emit(db, "EmployeeTerminated", emp.employee_id, {"source": "workday_simulated"}, user["email"])
        audit(db, user["email"], "workday.sim.terminate", emp.employee_id)
        run = trigger_workflow(db, "EmployeeTerminated", emp.employee_id, user["email"])
        db.commit()
        await broadcast({"type": "EmployeeTerminated", "employee_id": emp.employee_id})
        return {"employee_id": emp.employee_id, "workflow_run_id": run.id if run else None, "workflow_status": run.status if run else None}
    raise HTTPException(400, "Unknown event_type")


@app.get("/api/workflows")
def wfs(user=Depends(current), db: Session = Depends(get_db)):
    if user["role"] == "Employee":
        raise HTTPException(403, "Forbidden")
    defs = [{"id": w.id, "name": w.name, "schedule": w.schedule, "sla_hours": w.sla_hours, "trigger": w.trigger, "event_type": w.event_type, "steps": w.steps or []} for w in db.query(WorkflowDef).all()]
    runs = [run_view(db, r) for r in db.query(WorkflowRun).order_by(WorkflowRun.id.desc()).limit(50).all()]
    return {"definitions": defs, "runs": runs}


class WfRunIn(BaseModel):
    employee_id: str | None = None


@app.post("/api/workflows/{wid}/run")
def wf_run(wid: int, b: WfRunIn | None = Body(default=None), user=Depends(require_perm("workflows_run")), db: Session = Depends(get_db)):
    w = db.query(WorkflowDef).get(wid)
    if not w:
        raise HTTPException(404, "Not found")
    eid = b.employee_id if b else None
    run = create_workflow_run(db, w, eid, user["email"], {"manual": True})
    run = execute_workflow(db, run, user["email"])
    db.commit()
    return run_view(db, run)


@app.get("/api/workflows/runs/{rid}")
def wf_run_detail(rid: int, user=Depends(current), db: Session = Depends(get_db)):
    run = db.query(WorkflowRun).get(rid)
    if not run:
        raise HTTPException(404, "Not found")
    return run_view(db, run)


@app.post("/api/workflows/runs/{rid}/cancel")
def wf_cancel(rid: int, user=Depends(require_perm("workflows_run")), db: Session = Depends(get_db)):
    run = db.query(WorkflowRun).get(rid)
    if not run:
        raise HTTPException(404, "Not found")
    if run.status in ("completed", "cancelled"):
        raise HTTPException(400, "Run already finished")
    for s in db.query(WorkflowStepRun).filter_by(run_id=rid).all():
        if s.status in ("pending", "waiting_approval", "running"):
            s.status = "cancelled"
            s.finished_at = datetime.now(timezone.utc)
    run.status = "cancelled"
    run.finished_at = datetime.now(timezone.utc)
    audit(db, user["email"], "workflow.cancel", str(rid))
    db.commit()
    return run_view(db, run)


@app.post("/api/workflows/runs/{rid}/steps/{step_key}/approve")
def wf_step_approve(rid: int, step_key: str, user=Depends(current), db: Session = Depends(get_db)):
    run = db.query(WorkflowRun).get(rid)
    if not run:
        raise HTTPException(404, "Not found")
    wf = db.query(WorkflowDef).get(run.workflow_id)
    sdef = {s["key"]: s for s in (wf.steps or [])}.get(step_key, {})
    approver = sdef.get("approver_role", "Hiring Manager")
    if user["role"] not in (approver, "HR Administrator", "System Administrator"):
        raise HTTPException(403, "Forbidden for role " + user["role"])
    sr = db.query(WorkflowStepRun).filter_by(run_id=rid, step_key=step_key).first()
    if not sr or sr.status != "waiting_approval":
        raise HTTPException(400, "Step is not waiting for approval")
    sr.status = "completed"
    sr.detail = "Approved by " + user["email"]
    sr.finished_at = datetime.now(timezone.utc)
    emit(db, "ApprovalCompleted", run.id, {"step": step_key, "employee_id": run.employee_id}, user["email"])
    audit(db, user["email"], "workflow.approve", str(rid), step_key)
    db.flush()
    run = execute_workflow(db, run, user["email"])
    db.commit()
    return run_view(db, run)


@app.post("/api/workflows/runs/{rid}/steps/{step_key}/reject")
def wf_step_reject(rid: int, step_key: str, user=Depends(current), db: Session = Depends(get_db)):
    run = db.query(WorkflowRun).get(rid)
    if not run:
        raise HTTPException(404, "Not found")
    wf = db.query(WorkflowDef).get(run.workflow_id)
    sdef = {s["key"]: s for s in (wf.steps or [])}.get(step_key, {})
    approver = sdef.get("approver_role", "Hiring Manager")
    if user["role"] not in (approver, "HR Administrator", "System Administrator"):
        raise HTTPException(403, "Forbidden for role " + user["role"])
    sr = db.query(WorkflowStepRun).filter_by(run_id=rid, step_key=step_key).first()
    if not sr or sr.status != "waiting_approval":
        raise HTTPException(400, "Step is not waiting for approval")
    sr.status = "rejected"
    sr.finished_at = datetime.now(timezone.utc)
    run.status = "failed"
    run.detail = f"Step {step_key} rejected"
    emit(db, "WorkflowFailed", run.id, {"step": step_key, "error": "rejected"}, user["email"])
    audit(db, user["email"], "workflow.reject", str(rid), step_key)
    db.commit()
    return run_view(db, run)


@app.post("/api/workflows/runs/{rid}/steps/{step_key}/retry")
def wf_step_retry(rid: int, step_key: str, user=Depends(require_perm("workflows_run")), db: Session = Depends(get_db)):
    run = db.query(WorkflowRun).get(rid)
    if not run:
        raise HTTPException(404, "Not found")
    sr = db.query(WorkflowStepRun).filter_by(run_id=rid, step_key=step_key).first()
    if not sr or sr.status != "failed":
        raise HTTPException(400, "Step is not failed")
    sr.status = "pending"
    sr.detail = None
    sr.finished_at = None
    audit(db, user["email"], "workflow.retry", str(rid), step_key)
    db.flush()
    run = execute_workflow(db, run, user["email"])
    db.commit()
    return run_view(db, run)


@app.get("/api/data/mappings")
def mappings(user=Depends(current), db: Session = Depends(get_db)):
    return [{"id": m.id, "source": m.source, "target": m.target, "source_field": m.source_field, "target_field": m.target_field, "version": m.version, "active": m.active} for m in db.query(Mapping).all()]


@app.get("/api/data/lineage")
def lineage(employee_id: str | None = None, user=Depends(current), db: Session = Depends(get_db)):
    q = db.query(Lineage).order_by(Lineage.id.desc())
    if employee_id:
        q = q.filter_by(employee_id=employee_id)
    return [{"id": l.id, "employee_id": l.employee_id, "source": l.source, "target": l.target, "fields_changed": l.fields_changed, "mapping_version": l.mapping_version, "synced_at": str(l.synced_at)} for l in q.limit(200).all()]


@app.post("/api/data/validate")
def validate_data(payload: dict = Body(...), user=Depends(current), db: Session = Depends(get_db)):
    errors = validate_employee(payload)
    dup = []
    if payload.get("employee_id") and db.query(Employee).filter_by(employee_id=payload["employee_id"]).first():
        dup.append({"field": "employee_id", "error": "Duplicate employee_id"})
    if payload.get("email") and db.query(Employee).filter_by(email=payload["email"]).first():
        dup.append({"field": "email", "error": "Duplicate email"})
    return {"valid": not errors and not dup, "errors": errors + dup}


@app.get("/api/events")
def events(user=Depends(current), db: Session = Depends(get_db)):
    if user["role"] == "Employee":
        raise HTTPException(403, "Forbidden")
    return [{"id": e.id, "event_type": e.event_type, "entity": e.entity, "payload": e.payload, "actor": e.actor, "created_at": str(e.created_at)} for e in db.query(EventLog).order_by(EventLog.id.desc()).limit(200).all()]


@app.get("/api/monitoring")
def monitoring(user=Depends(require_perm("monitoring")), db: Session = Depends(get_db)):
    metrics = db.query(ApiMetric).order_by(ApiMetric.id.desc()).all()
    failed_reqs = [m for m in metrics if m.status >= 400]
    runs = db.query(WorkflowRun).all()
    delayed = []
    for e in db.query(LifecycleEvent).filter_by(status="pending_approval").all():
        if lc_escalated(e):
            delayed.append({"type": "lifecycle", "id": e.id, "employee_id": e.employee_id, "approver_role": e.approver_role, "delegated_to": e.delegated_to})
    for r in runs:
        v = run_view(db, r)
        if v["escalated"] and r.status == "waiting_approval":
            delayed.append({"type": "workflow", "id": r.id, "employee_id": r.employee_id})
    adapters = []
    for name in ADAPTER_NAMES:
        st = adapter_state(db, name)
        adapters.append({"name": name, "mode": "SIMULATED", "health": "down" if st.outage else "healthy", "availability": "down" if st.outage else "up", "latency_ms": st.latency_ms})
    return {
        "failed_api_requests": len(failed_reqs),
        "recent_failed_requests": [{"endpoint": m.endpoint, "status": m.status, "latency_ms": m.latency_ms} for m in failed_reqs[:20]],
        "failed_workflows": sum(1 for r in runs if r.status == "failed"),
        "failed_workflow_runs": [r.id for r in runs if r.status == "failed"],
        "sync_errors": db.query(IntegrationEvent).filter(IntegrationEvent.status.in_(["dlq"])).count() + db.query(IntegrationEvent).filter(IntegrationEvent.attempts > 0, IntegrationEvent.status == "pending").count(),
        "invalid_records": db.query(Quarantine).count(),
        "delayed_approvals": delayed,
        "adapters": adapters,
        "avg_latency_ms": int(sum(m.latency_ms or 0 for m in metrics) / len(metrics)) if metrics else 0,
        "retry_attempts": sum(e.attempts or 0 for e in db.query(IntegrationEvent).all()) + sum(s.attempts or 0 for s in db.query(WorkflowStepRun).all()),
        "open_exceptions": db.query(ReconException).filter_by(status="open").count(),
    }


@app.get("/api/ai/exception-summary")
def ai_summary(user=Depends(current), db: Session = Depends(get_db)):
    if user["role"] == "Employee":
        raise HTTPException(403, "Forbidden")
    rules = {
        "terminated_active_access": ("security", "Deactivate identity account immediately, then verify no other active access"),
        "missing_identity": ("access", "Create identity account from Workday record"),
        "department_mismatch": ("data_quality", "Sync department from Workday to target system"),
        "manager_mismatch": ("data_quality", "Sync manager from Workday to enterprise database"),
        "payroll_missing": ("payroll", "Create payroll record and confirm cost center"),
    }
    groups = {}
    for e in db.query(ReconException).filter_by(status="open").all():
        cls, action = rules.get(e.rule, ("data_quality", "Review exception and approve a fix"))
        g = groups.setdefault(e.rule, {"rule": e.rule, "classification": cls, "count": 0, "suggested_action": action, "severity": e.severity})
        g["count"] += 1
    return {"mode": "rule-based", "note": "Deterministic classification. No AI model executes changes; human approval is required.", "groups": list(groups.values())}


@app.post("/api/import/employees")
async def import_csv(file: UploadFile = File(...), user=Depends(require_perm("import")), db: Session = Depends(get_db)):
    text = (await file.read()).decode()
    rows = list(csv.DictReader(io.StringIO(text)))
    loaded = 0
    quar = []
    batch = ImportBatch(loaded=0, quarantined=0, summary={})
    db.add(batch)
    db.flush()
    seen_ids, seen_emails = set(), set()
    for row in rows:
        errors = validate_employee({**row, "first_name": row.get("first_name", "x"), "last_name": row.get("last_name", "x")})
        reason = None
        if not row.get("employee_id"):
            reason = "Missing employee_id"
        elif not row.get("email") or "@" not in row["email"]:
            reason = "Invalid email"
        elif not row.get("department"):
            reason = "Missing department"
        elif not row.get("manager"):
            reason = "Missing manager"
        elif row["employee_id"] in seen_ids or db.query(Employee).filter_by(employee_id=row["employee_id"]).first():
            reason = "Duplicate employee_id"
        elif row["email"] in seen_emails or db.query(Employee).filter_by(email=row["email"]).first():
            reason = "Duplicate email"
        if reason:
            quar.append(reason)
            db.add(Quarantine(batch_id=batch.id, row_data=row, reason=reason))
        else:
            seen_ids.add(row["employee_id"])
            seen_emails.add(row["email"])
            db.add(Employee(employee_id=row["employee_id"], first_name=row.get("first_name", ""), last_name=row.get("last_name", ""), email=row["email"], department=row["department"], manager=row.get("manager", ""), title=row.get("title", ""), status="active", effective_date="2026-01-01"))
            loaded += 1
    batch.loaded = loaded
    batch.quarantined = len(quar)
    batch.summary = {"reasons": quar}
    audit(db, user["email"], "import", str(batch.id), f"loaded {loaded} quarantined {len(quar)}")
    db.commit()
    return {"batch_id": batch.id, "loaded": loaded, "quarantined": len(quar), "reasons": quar}


@app.get("/api/audit")
def audit_list(user=Depends(current), db: Session = Depends(get_db)):
    if user["role"] == "Employee":
        raise HTTPException(403, "Forbidden")
    return [{"id": a.id, "actor": a.actor, "action": a.action, "entity": a.entity, "detail": a.detail, "created_at": str(a.created_at)} for a in db.query(Audit).order_by(Audit.id.desc()).limit(200).all()]


@app.get("/api/events/stream")
async def stream(req: Request):
    q = asyncio.Queue()
    subscribers.append(q)

    async def gen():
        yield "data: {\"type\":\"connected\"}\n\n"
        while True:
            try:
                msg = await asyncio.wait_for(q.get(), timeout=15)
                yield f"data: {json.dumps(msg)}\n\n"
            except asyncio.TimeoutError:
                yield ": keepalive\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")
