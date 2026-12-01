import os, json, sys
os.environ["DATABASE_URL"] = "sqlite:///./test.db"
os.environ["WEBHOOK_SECRET"] = "change-me"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
if os.path.exists("test.db"):
    os.remove("test.db")
from fastapi.testclient import TestClient
from app.main import app
from app.services.integrations import sign

c = TestClient(app)


def login(email="admin@demo.local"):
    c.post("/api/seed")
    r = c.post("/api/auth/login", json={"email": email, "password": "demo1234"})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def sim(h, event_type, employee):
    return c.post("/api/sim/workday/events", json={"event_type": event_type, "employee": employee}, headers=h)


def hire(h, eid, dept="Engineering"):
    return sim(h, "EmployeeCreated", {"employee_id": eid, "first_name": "Test", "last_name": "User" + eid, "email": eid.lower() + "@synthetic.local", "department": dept, "manager": "M. Rao", "title": "Engineer"})


def approve_step(rid, step="manager_approval"):
    hm = login("manager@demo.local")
    return c.post(f"/api/workflows/runs/{rid}/steps/{step}/approve", headers=hm)


def get_run(h, rid):
    return c.get(f"/api/workflows/runs/{rid}", headers=h).json()


def test_health():
    assert c.get("/health").json()["status"] == "ok"


def test_lifecycle_and_invalid():
    h = login()
    r = c.post("/api/lifecycle", json={"employee_id": "E1001", "event_type": "manager_change", "payload": {"manager": "New Mgr"}}, headers=h)
    assert r.status_code == 200
    eid = r.json()["id"]
    assert c.post(f"/api/lifecycle/{eid}/approve", headers=h).status_code == 200
    assert c.post(f"/api/lifecycle/{eid}/approve", headers=h).status_code == 400


def test_reconciliation_critical():
    h = login()
    r = c.post("/api/reconciliation/run", headers=h)
    assert r.status_code == 200
    ex = c.get("/api/reconciliation/exceptions", headers=h).json()
    assert any(e["severity"] == "critical" for e in ex)
    crit = [e for e in ex if e["severity"] == "critical"][0]
    assert c.post(f"/api/reconciliation/exceptions/{crit['id']}/approve", headers=h).json()["status"] == "applied"


def test_rbac_auditor_denied():
    h = login("auditor@demo.local")
    assert c.post("/api/reconciliation/run", headers=h).status_code == 403
    assert c.get("/api/monitoring", headers=h).status_code == 200


def test_rbac_employee_own_record_only():
    h = login("employee@demo.local")
    emps = c.get("/api/employees", headers=h).json()
    assert len(emps) == 1 and emps[0]["employee_id"] == "E1001"
    assert c.get("/api/employees/E1002", headers=h).status_code == 403
    assert c.post("/api/lifecycle", json={"employee_id": "E1001", "event_type": "transfer", "payload": {}}, headers=h).status_code == 403
    assert c.get("/api/monitoring", headers=h).status_code == 403


def test_webhook_signature_and_idempotency():
    body = json.dumps({"event_type": "hire", "idempotency_key": "k1"}).encode()
    assert c.post("/api/webhooks/workday", content=body, headers={"X-Signature": "bad"}).status_code == 401
    sig = sign(body)
    r = c.post("/api/webhooks/workday", content=body, headers={"X-Signature": sig, "X-Idempotency-Key": "k1"})
    assert r.json().get("accepted")
    r2 = c.post("/api/webhooks/workday", content=body, headers={"X-Signature": sig, "X-Idempotency-Key": "k1"})
    assert r2.json().get("duplicate")


def test_import_quarantine_and_duplicate():
    h = login()
    csv_data = b"employee_id,first_name,last_name,email,department,manager\nE2001,Test,User,test@x.local,Engineering,M\n,Bad,Row,notemail,,\nE2001,Dup,Row,dup@x.local,Engineering,M\n"
    r = c.post("/api/import/employees", files={"file": ("e.csv", csv_data, "text/csv")}, headers=h)
    assert r.json()["loaded"] == 1 and r.json()["quarantined"] == 2


def test_sim_validation_structured():
    h = login()
    r = sim(h, "EmployeeCreated", {"employee_id": "E3000", "first_name": "A", "last_name": "B", "email": "a@b.local", "manager": "M"})
    assert r.status_code == 422
    assert any(e["field"] == "department" for e in r.json()["error"]["errors"])


def test_onboarding_scenario_e2e():
    h = login()
    r = hire(h, "E3001")
    assert r.status_code == 200, r.text
    rid = r.json()["workflow_run_id"]
    run = get_run(h, rid)
    assert run["status"] == "waiting_approval"
    r2 = approve_step(rid)
    assert r2.status_code == 200, r2.text
    run = r2.json()
    assert run["status"] == "completed"
    steps = {s["step_key"]: s for s in run["steps"]}
    assert steps["provision_identity"]["status"] == "completed"
    assert steps["equipment_request"]["status"] == "completed"
    assert steps["provision_identity"]["parallel_group"] == "provision"
    assert steps["equipment_request"]["parallel_group"] == "provision"
    assert steps["payroll_setup"]["status"] == "completed"
    emp = c.get("/api/employees/E3001", headers=h).json()
    assert emp["sync_status"]["identity"]["active"] is True
    assert emp["sync_status"]["itsm"]["present"] is True
    assert len(emp["lineage"]) >= 3
    ev = c.get("/api/events", headers=h).json()
    types = [e["event_type"] for e in ev]
    assert "EmployeeCreated" in types and "ApprovalCompleted" in types and "WorkflowCompleted" in types


def test_duplicate_detection_sim():
    h = login()
    r = hire(h, "E3001")
    assert r.status_code == 409


def test_offboarding_scenario_e2e():
    h = login()
    r = hire(h, "E3002")
    rid = r.json()["workflow_run_id"]
    assert approve_step(rid).json()["status"] == "completed"
    r2 = sim(h, "EmployeeTerminated", {"employee_id": "E3002", "effective_date": "2026-12-20"})
    assert r2.status_code == 200, r2.text
    orid = r2.json()["workflow_run_id"]
    run = get_run(h, orid)
    assert run["status"] == "waiting_approval"
    r3 = approve_step(orid, "approval")
    assert r3.json()["status"] == "completed", r3.text
    report = c.get("/api/employees/E3002/offboarding-report", headers=h).json()
    assert report["status"] == "terminated"
    assert report["identity_active"] is False
    assert report["equipment_returned"] is True


def test_transfer_sync_and_recon():
    h = login()
    r = sim(h, "EmployeeUpdated", {"employee_id": "E1001", "department": "Operations"})
    assert r.status_code == 200, r.text
    rid = r.json()["workflow_run_id"]
    run = get_run(h, rid)
    assert run["status"] == "completed"
    emp = c.get("/api/employees/E1001", headers=h).json()
    assert emp["employee"]["department"] == "Operations"
    assert emp["sync_status"]["identity"]["department"] == "Operations"
    assert emp["sync_status"]["enterprise_db"]["department"] == "Operations"
    rr = c.post("/api/reconciliation/run", json={"employee_id": "E1001"}, headers=h)
    assert rr.status_code == 200
    ex = [e for e in c.get("/api/reconciliation/exceptions", headers=h).json() if e["employee_id"] == "E1001" and e["status"] == "open" and e["run_id"] == rr.json()["run_id"]]
    assert not any(e["rule"] == "department_mismatch" for e in ex)


def test_outage_retry_resume_no_duplicate():
    hi = login("integrations@demo.local")
    assert c.post("/api/integrations/adapters/identity/outage", json={"down": True}, headers=hi).status_code == 200
    h = login()
    r = hire(h, "E3003")
    rid = r.json()["workflow_run_id"]
    r2 = approve_step(rid)
    run = r2.json()
    assert run["status"] == "failed"
    steps = {s["step_key"]: s for s in run["steps"]}
    assert steps["provision_identity"]["status"] == "failed"
    assert c.post("/api/integrations/adapters/identity/outage", json={"down": False}, headers=hi).status_code == 200
    r3 = c.post(f"/api/workflows/runs/{rid}/steps/provision_identity/retry", headers=hi)
    assert r3.status_code == 200, r3.text
    run = r3.json()
    assert run["status"] == "completed"
    emp = c.get("/api/employees/E3003", headers=h).json()
    assert emp["sync_status"]["identity"]["active"] is True
    lin = [l for l in emp["lineage"] if l["target"] == "identity"]
    assert len(lin) == 1


def test_workflow_cancel_and_conditional():
    h = login()
    defs = c.get("/api/workflows", headers=h).json()["definitions"]
    access = [d for d in defs if d["name"] == "Access Review"][0]
    r = c.post(f"/api/workflows/{access['id']}/run", json={"employee_id": "E1001"}, headers=h)
    rid = r.json()["id"]
    assert r.json()["status"] == "waiting_approval"
    r2 = c.post(f"/api/workflows/runs/{rid}/cancel", headers=h)
    assert r2.json()["status"] == "cancelled"
    onboarding = [d for d in defs if d["name"] == "Employee Onboarding"][0]
    r3 = c.post(f"/api/workflows/{onboarding['id']}/run", json={"employee_id": "E1003"}, headers=h)
    rid3 = r3.json()["id"]
    r4 = approve_step(rid3)
    steps = {s["step_key"]: s for s in r4.json()["steps"]}
    assert steps["payroll_setup"]["status"] == "skipped"


def test_incremental_watermark():
    hi = login("integrations@demo.local")
    r1 = c.post("/api/integrations/sync/identity", headers=hi)
    assert r1.status_code == 200, r1.text
    assert r1.json()["synced"] >= 1
    r2 = c.post("/api/integrations/sync/identity", headers=hi)
    assert r2.json()["synced"] == 0
    h = login()
    sim(h, "EmployeeUpdated", {"employee_id": "E1002", "manager": "New Manager"})
    r3 = c.post("/api/integrations/sync/identity", headers=hi)
    assert r3.json()["synced"] == 1


def test_monitoring_counts():
    hi = login("integrations@demo.local")
    c.post("/api/integrations/adapters/payroll/outage", json={"down": True}, headers=hi)
    h = login()
    r = hire(h, "E3004")
    approve_step(r.json()["workflow_run_id"])
    m = c.get("/api/monitoring", headers=h).json()
    c.post("/api/integrations/adapters/payroll/outage", json={"down": False}, headers=hi)
    c.post(f"/api/workflows/runs/{r.json()['workflow_run_id']}/steps/payroll_setup/retry", headers=hi)
    assert m["failed_api_requests"] >= 1
    assert len(m["adapters"]) == 7
    assert "avg_latency_ms" in m and "retry_attempts" in m
    assert m["failed_workflows"] >= 1


def test_approval_delegation():
    h = login()
    r = c.post("/api/lifecycle", json={"employee_id": "E1002", "event_type": "manager_change", "payload": {"manager": "Delegated Mgr"}}, headers=h)
    eid = r.json()["id"]
    rd = c.post(f"/api/lifecycle/{eid}/delegate", json={"to": "manager@demo.local"}, headers=h)
    assert rd.status_code == 200 and rd.json()["delegated_to"] == "manager@demo.local"
    hm = login("manager@demo.local")
    assert c.post(f"/api/lifecycle/{eid}/approve", headers=hm).status_code == 200
    au = c.get("/api/audit", headers=h).json()
    assert any(a["action"] == "lifecycle.delegate" for a in au)


def test_ai_exception_summary():
    h = login()
    c.post("/api/reconciliation/run", headers=h)
    r = c.get("/api/ai/exception-summary", headers=h)
    assert r.status_code == 200
    assert r.json()["mode"] == "rule-based"
    assert len(r.json()["groups"]) >= 1


def test_mappings_and_lineage_endpoints():
    h = login()
    maps = c.get("/api/data/mappings", headers=h).json()
    assert any(m["source"] == "workday" and m["target"] == "identity" for m in maps)
    lin = c.get("/api/data/lineage?employee_id=E3001", headers=h).json()
    assert len(lin) >= 1 and lin[0]["mapping_version"] >= 1
