TASKS = {
    "hire": [("IT provisioning", "IT Administrator"), ("Payroll setup", "HR Operations Specialist"), ("Badge issue", "HR Administrator"), ("Manager onboarding", "Hiring Manager")],
    "termination": [("Access removal", "IT Administrator"), ("Payroll final pay", "HR Operations Specialist"), ("Badge revoke", "HR Administrator")],
    "transfer": [("Department access update", "IT Administrator"), ("Payroll cost center", "HR Operations Specialist")],
    "department_change": [("Access update", "IT Administrator")],
    "manager_change": [("Approval chain update", "HR Operations Specialist")],
    "rehire": [("IT provisioning", "IT Administrator"), ("Payroll setup", "HR Operations Specialist")],
    "promotion": [("Title and access update", "IT Administrator"), ("Payroll adjustment", "HR Operations Specialist")],
    "status_change": [("Status sync", "Integration Engineer")],
}
TRANSITIONS = {"pending_approval": ["approved", "rejected"], "approved": ["completed"], "rejected": [], "completed": []}


def validate_transition(cur, nxt):
    if nxt not in TRANSITIONS.get(cur, []):
        raise ValueError(f"Invalid transition {cur} -> {nxt}")
