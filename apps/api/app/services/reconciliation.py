def run_rules(employees, externals):
    ex = []
    by = {}
    for e in externals:
        by.setdefault(e.employee_id, {})[e.system] = e
    for emp in employees:
        recs = by.get(emp.employee_id, {})
        ident = recs.get("identity")
        pay = recs.get("payroll")
        direc = recs.get("enterprise_db")
        internal = recs.get("internal_hr_app")
        if emp.status == "terminated" and ident and ident.active:
            ex.append((emp.employee_id, "terminated_active_access", "critical", "Terminated employee has active identity access", "Deactivate identity account"))
        if emp.status == "active" and (not ident or not ident.present):
            ex.append((emp.employee_id, "missing_identity", "high", "No identity account", "Create identity account"))
        if ident and ident.present and ident.department != emp.department:
            ex.append((emp.employee_id, "department_mismatch", "medium", f"Identity dept {ident.department} != Workday {emp.department}", "Update identity department"))
        if internal and internal.present and internal.department != emp.department:
            ex.append((emp.employee_id, "department_mismatch", "medium", f"Internal app dept {internal.department} != Workday {emp.department}", "Update internal app department"))
        if direc and direc.present and direc.manager != emp.manager:
            ex.append((emp.employee_id, "manager_mismatch", "medium", f"Enterprise DB manager {direc.manager} != Workday {emp.manager}", "Update enterprise DB manager"))
        if emp.status == "active" and (not pay or not pay.present):
            ex.append((emp.employee_id, "payroll_missing", "high", "No payroll record", "Create payroll record"))
    return ex
