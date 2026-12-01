# 11 Business Scenarios (runnable)

All scenarios use synthetic employees and simulated systems. Sign in as HR Administrator (admin@demo.local / demo1234) unless noted. Each scenario is covered by pytest in apps/api/tests/test_api.py.

## Scenario 1: Employee Onboarding
1. Simulator tab -> Hire (or POST /api/sim/workday/events EmployeeCreated).
2. Platform validates mandatory attributes, creates the onboarding workflow, emits EmployeeCreated + ApprovalRequested.
3. Approvals tab (Hiring Manager) -> Approve the manager_approval step.
4. Parallel provision group runs: identity provisioning, ITSM equipment request, internal app sync, payroll setup (conditional on active status).
5. Notification step completes the run; WorkflowCompleted emitted.
Evidence: run detail shows all steps completed; Employee 360 shows sync status + lineage. Test: test_onboarding_scenario_e2e.

## Scenario 2: Employee Offboarding
1. Simulator tab -> Terminate (or EmployeeTerminated event).
2. Offboarding workflow notifies departments, waits for approval.
3. Approve: deactivation scheduled, identity access revoked, equipment return recorded, status synced.
4. GET /api/employees/{id}/offboarding-report returns evidence (identity_active false, equipment_returned true, runs, audit).
Test: test_offboarding_scenario_e2e.

## Scenario 3: Employee Data Synchronization
1. Simulator tab -> Transfer with a new department (EmployeeUpdated).
2. Transfer Sync workflow syncs identity, enterprise database, and internal apps in parallel.
3. Scoped reconciliation confirms no department mismatch remains for the employee.
Test: test_transfer_sync_and_recon.

## Scenario 4: Integration Failure
1. Integrations tab (Integration Engineer) -> Simulate outage on identity.
2. Run Scenario 1: the provision_identity step fails, state is preserved, WorkflowFailed is emitted, no duplicate records are created.
3. Recover the adapter, then Retry the failed step from the run detail.
4. The run completes; lineage shows exactly one identity sync.
Test: test_outage_retry_resume_no_duplicate.
