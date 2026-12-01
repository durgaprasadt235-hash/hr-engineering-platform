def step(key, type_, title, depends=None, group=None, system=None, condition=None, approver=None, action=None):
    s = {"key": key, "type": type_, "title": title, "depends_on": depends or []}
    if group:
        s["parallel_group"] = group
    if system:
        s["system"] = system
    if condition:
        s["condition"] = condition
    if approver:
        s["approver_role"] = approver
    if action:
        s["action"] = action
    return s


DEFS = [
    {
        "name": "Employee Onboarding", "schedule": "Event: EmployeeCreated", "sla_hours": 48,
        "trigger": "event", "event_type": "EmployeeCreated",
        "description": "Workday hire to provisioned employee",
        "steps": [
            step("validate", "validation", "Validate mandatory attributes"),
            step("manager_approval", "approval", "Manager approval", ["validate"], approver="Hiring Manager"),
            step("provision_identity", "integration", "IT account provisioning", ["manager_approval"], group="provision", system="identity"),
            step("equipment_request", "integration", "Equipment request", ["manager_approval"], group="provision", system="itsm"),
            step("sync_internal", "integration", "Sync internal applications", ["manager_approval"], group="provision", system="internal_hr_app"),
            step("payroll_setup", "integration", "Payroll setup", ["manager_approval"], group="provision", system="payroll", condition={"field": "status", "equals": "active"}),
            step("notify", "notification", "Onboarding notifications", ["provision_identity", "equipment_request", "sync_internal", "payroll_setup"]),
        ],
    },
    {
        "name": "Employee Offboarding", "schedule": "Event: EmployeeTerminated", "sla_hours": 24,
        "trigger": "event", "event_type": "EmployeeTerminated",
        "description": "Termination to revoked access and auditable report",
        "steps": [
            step("notify_departments", "notification", "Notify departments"),
            step("approval", "approval", "Offboarding approval", ["notify_departments"], approver="Hiring Manager"),
            step("schedule_deactivation", "task", "Schedule account deactivation", ["approval"]),
            step("revoke_access", "integration", "Access revocation", ["schedule_deactivation"], group="closeout", system="identity", action="deactivate"),
            step("equipment_return", "integration", "Equipment return", ["approval"], group="closeout", system="itsm", action="return_equipment"),
            step("sync_status", "integration", "Sync employment status", ["revoke_access", "equipment_return"], system="internal_hr_app"),
            step("report", "task", "Offboarding report evidence", ["sync_status"]),
        ],
    },
    {
        "name": "Department Transfer Sync", "schedule": "Event: EmployeeUpdated", "sla_hours": 24,
        "trigger": "event", "event_type": "EmployeeUpdated",
        "description": "Department change sync with reconciliation confirmation",
        "steps": [
            step("validate", "validation", "Validate updated record"),
            step("sync_identity", "integration", "Sync identity", ["validate"], group="sync", system="identity"),
            step("sync_enterprise_db", "integration", "Sync enterprise database", ["validate"], group="sync", system="enterprise_db"),
            step("sync_internal", "integration", "Sync internal applications", ["validate"], group="sync", system="internal_hr_app"),
            step("reconcile", "task", "Reconciliation confirmation", ["sync_identity", "sync_enterprise_db", "sync_internal"], action="reconcile"),
        ],
    },
    {
        "name": "Access Review", "schedule": "Weekly Mon 09:00", "sla_hours": 72,
        "trigger": "schedule", "event_type": None,
        "description": "Recurring access review with manager approval",
        "steps": [
            step("collect", "task", "Collect access data"),
            step("review", "approval", "Manager access review", ["collect"], approver="Hiring Manager"),
            step("notify", "notification", "Review outcome notification", ["review"]),
        ],
    },
]
