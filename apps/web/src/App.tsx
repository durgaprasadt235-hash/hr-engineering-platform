import { useEffect, useState } from 'react'

function Tip({ t }: { t: string }) {
  const [s, setS] = useState(false)
  return <span className="tip" onClick={() => setS(!s)}>ⓘ{s ? <span> {t}</span> : null}</span>
}

const LOGINS: [string, string][] = [
  ['admin@demo.local', 'HR Administrator'],
  ['hrops@demo.local', 'HR Operations Specialist'],
  ['manager@demo.local', 'Hiring Manager'],
  ['itadmin@demo.local', 'IT Administrator'],
  ['employee@demo.local', 'Employee'],
  ['integrations@demo.local', 'Integration Engineer'],
  ['auditor@demo.local', 'Compliance Auditor'],
  ['sysadmin@demo.local', 'System Administrator'],
]

const ALL_TABS = ['Dashboard', 'Employees', 'Lifecycle', 'Approvals', 'Reconciliation', 'Integrations', 'Workflows', 'Simulator', 'Monitoring', 'Import', 'Audit', 'Live Feed']
const ROLE_TABS: Record<string, string[]> = {
  'Employee': ['Dashboard', 'Employees'],
  'Compliance Auditor': ['Dashboard', 'Employees', 'Reconciliation', 'Integrations', 'Workflows', 'Monitoring', 'Audit', 'Live Feed'],
  'Hiring Manager': ['Dashboard', 'Employees', 'Approvals', 'Workflows', 'Monitoring'],
  'IT Administrator': ['Dashboard', 'Employees', 'Lifecycle', 'Integrations', 'Workflows', 'Monitoring', 'Live Feed'],
  'Integration Engineer': ['Dashboard', 'Integrations', 'Workflows', 'Simulator', 'Monitoring', 'Audit', 'Live Feed'],
}

export default function App() {
  const [token, setToken] = useState(localStorage.getItem('t') || '')
  const [user, setUser] = useState<any>(JSON.parse(localStorage.getItem('u') || 'null'))
  const [tab, setTab] = useState('Dashboard')
  const [data, setData] = useState<any>({})
  const [msg, setMsg] = useState('')
  const [confirm, setConfirm] = useState<any>(null)
  const [form, setForm] = useState({ employee_id: 'E1001', event_type: 'transfer', department: 'Operations', manager: '' })
  const [sim, setSim] = useState({ employee_id: 'E4001', first_name: 'New', last_name: 'Hire', email: 'e4001@synthetic.local', department: 'Engineering', manager: 'M. Rao', title: 'Engineer' })
  const [delegateTo, setDelegateTo] = useState('manager@demo.local')
  const [wfEmployee, setWfEmployee] = useState('E1001')
  const [selected, setSelected] = useState<any>(null)
  const [selectedRun, setSelectedRun] = useState<any>(null)
  const [feed, setFeed] = useState<any[]>([])

  const perms: string[] = user?.permissions || []
  const can = (p: string) => perms.includes('*') || perms.includes(p)
  const tabs = ROLE_TABS[user?.role] || ALL_TABS

  async function api(p: string, o: any = {}) {
    const r = await fetch(p, { ...o, headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + token, ...(o.headers || {}) } })
    const j = await r.json().catch(() => ({}))
    if (!r.ok) throw new Error(j?.error?.message || r.status)
    return j
  }
  async function safe(p: string) { try { return await api(p) } catch { return null } }
  async function load() {
    if (!token) return
    setData({
      dash: await safe('/api/dashboard'),
      emps: await safe('/api/employees'),
      lc: await safe('/api/lifecycle'),
      exc: await safe('/api/reconciliation/exceptions'),
      runs: await safe('/api/reconciliation/runs'),
      intg: await safe('/api/integrations'),
      wf: await safe('/api/workflows'),
      mon: await safe('/api/monitoring'),
      events: await safe('/api/events'),
      audit: await safe('/api/audit'),
      ai: await safe('/api/ai/exception-summary'),
    })
  }
  useEffect(() => { load() }, [token])
  useEffect(() => {
    if (!token) return
    const es = new EventSource('/api/events/stream')
    es.onmessage = e => { try { setFeed(f => [JSON.parse(e.data), ...f].slice(0, 20)) } catch { } }
    return () => es.close()
  }, [token])

  async function login(email: string) {
    await fetch('/api/seed', { method: 'POST' })
    const r = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email, password: 'demo1234' }) })
    const j = await r.json()
    setToken(j.token); setUser(j.user)
    localStorage.setItem('t', j.token); localStorage.setItem('u', JSON.stringify(j.user))
  }
  async function act(fn: () => Promise<any>) { try { await fn(); await load(); setMsg('Done') } catch (e: any) { setMsg(e.message) } }
  async function importFile(e: any) {
    const f = e.target.files[0]; const fd = new FormData(); fd.append('file', f)
    const r = await fetch('/api/import/employees', { method: 'POST', headers: { Authorization: 'Bearer ' + token }, body: fd })
    setMsg(JSON.stringify(await r.json())); load()
  }
  async function simEvent(event_type: string, employee: any) {
    const r = await api('/api/sim/workday/events', { method: 'POST', body: JSON.stringify({ event_type, employee }) })
    setMsg(`${event_type}: run ${r.workflow_run_id} ${r.workflow_status || ''}`)
    await load()
  }

  if (!token) return <div style={{ padding: 20 }}>
    <h2>Enterprise HR Automation and Orchestration Platform</h2>
    <div className="banner">Synthetic demo data · Simulated integrations (Workday simulated)</div>
    <p>Sign in</p>
    {LOGINS.map(([e, role]) => <button key={e} onClick={() => login(e)}>{role} · {e}</button>)}
  </div>

  const waitingSteps = (data.wf?.runs || []).flatMap((r: any) => (r.steps || []).filter((s: any) => s.status === 'waiting_approval').map((s: any) => ({ run: r, step: s })))

  return <div>
    <div className="top"><b>HR Automation Platform</b><span>{user?.email} · {user?.role}</span><button onClick={() => { localStorage.clear(); setToken('') }}>Sign out</button></div>
    <div className="banner">Synthetic demo data · Simulated integrations (Workday simulated)</div>
    <div className="nav">{tabs.map(t => <button key={t} className={tab === t ? 'active' : ''} onClick={() => setTab(t)}>{t}</button>)}</div>
    {msg && <div className="card">{msg}</div>}
    {confirm && <div className="confirm">Confirm: {confirm.label}? <button onClick={async () => { await confirm.fn(); setConfirm(null) }}>Confirm</button> <button onClick={() => setConfirm(null)}>Cancel</button></div>}

    {tab === 'Dashboard' && data.dash && <div className="grid">
      {[['Employees', data.dash.employees], ['Active workflows', data.dash.active_workflows], ['Pending approvals', data.dash.pending_approvals], ['Failed integrations', data.dash.failed_integrations], ['Onboarding runs', data.dash.onboarding], ['Offboarding runs', data.dash.offboarding], ['Avg latency ms', data.dash.metrics?.avg_latency_ms], ['Failed API requests', data.dash.metrics?.failed_api_requests]].map(([k, v]: any) => <div className="card" key={k}><div>{k}</div><b>{v}</b></div>)}
      <div className="card">Open exceptions {JSON.stringify(data.dash.open_exceptions)} <Tip t="By severity" /></div>
      <div className="card">Sync status {JSON.stringify(data.dash.sync_status)}</div>
      <div className="card">Department activity {JSON.stringify(data.dash.department_activity)}</div>
      <div className="card">Integrations {Object.entries(data.dash.integrations || {}).map(([k, v]: any) => `${k}:${v}`).join(' · ')}</div>
    </div>}

    {tab === 'Employees' && <div className="card">
      <table><thead><tr><th>ID</th><th>Name</th><th>Email</th><th>Dept</th><th>Manager</th><th>Status</th><th></th></tr></thead>
        <tbody>{(data.emps || []).map((e: any) => <tr key={e.id}><td>{e.employee_id}</td><td>{e.first_name} {e.last_name}</td><td>{e.email}</td><td>{e.department}</td><td>{e.manager}</td><td>{e.status}</td>
          <td><button onClick={async () => setSelected(await api('/api/employees/' + e.employee_id.replace('***', '')))}>360</button></td></tr>)}</tbody></table>
      {selected && <div>
        <h3>Sync status</h3><pre>{JSON.stringify(selected.sync_status, null, 2)}</pre>
        <h3>Lineage</h3><pre>{JSON.stringify(selected.lineage, null, 2)}</pre>
        <h3>Timeline</h3><pre>{JSON.stringify(selected.timeline, null, 2)}</pre>
      </div>}
    </div>}

    {tab === 'Lifecycle' && <div className="card">
      <h3>New event <Tip t="Creates tasks + approval" /></h3>
      <input value={form.employee_id} onChange={e => setForm({ ...form, employee_id: e.target.value })} placeholder="Employee ID" />
      <select value={form.event_type} onChange={e => setForm({ ...form, event_type: e.target.value })}>{['hire', 'transfer', 'termination', 'department_change', 'manager_change', 'rehire', 'promotion', 'status_change'].map(x => <option key={x}>{x}</option>)}</select>
      <input value={form.department} onChange={e => setForm({ ...form, department: e.target.value })} placeholder="Department" />
      <input value={form.manager} onChange={e => setForm({ ...form, manager: e.target.value })} placeholder="Manager" />
      {can('lifecycle_write') && <button onClick={() => act(() => api('/api/lifecycle', { method: 'POST', body: JSON.stringify({ employee_id: form.employee_id, event_type: form.event_type, payload: { department: form.department, manager: form.manager } }) }))}>Create</button>}
      <table><tbody>{(data.lc || []).map((e: any) => <tr key={e.id}><td>{e.id}</td><td>{e.employee_id}</td><td>{e.event_type}</td><td>{e.status}{e.escalated ? ' · escalated' : ''}</td>
        <td>{e.tasks.map((t: any) => <span key={t.id}>{t.title}:{t.status} {t.status !== 'done' && <button onClick={() => act(() => api(`/api/lifecycle/tasks/${t.id}/complete`, { method: 'POST' }))}>Done</button>} </span>)}</td></tr>)}</tbody></table>
    </div>}

    {tab === 'Approvals' && <div className="card">
      <h3>Lifecycle approvals</h3>
      {(data.lc || []).filter((e: any) => e.status === 'pending_approval').map((e: any) => <div key={e.id}>{e.employee_id} {e.event_type} · approver {e.approver_role}{e.delegated_to ? ` · delegated ${e.delegated_to}` : ''}{e.escalated ? ' · escalated' : ''}
        <button onClick={() => act(() => api(`/api/lifecycle/${e.id}/approve`, { method: 'POST' }))}>Approve</button>
        <button onClick={() => setConfirm({ label: 'Reject event', fn: () => act(() => api(`/api/lifecycle/${e.id}/reject`, { method: 'POST' })) })}>Reject</button>
        <input value={delegateTo} onChange={ev => setDelegateTo(ev.target.value)} placeholder="Delegate to email" />
        <button onClick={() => act(() => api(`/api/lifecycle/${e.id}/delegate`, { method: 'POST', body: JSON.stringify({ to: delegateTo }) }))}>Delegate</button></div>)}
      <h3>Workflow approvals</h3>
      {waitingSteps.map(({ run, step }: any) => <div key={run.id + step.step_key}>Run {run.id} · {run.workflow_name} · {run.employee_id} · {step.title}
        <button onClick={() => act(() => api(`/api/workflows/runs/${run.id}/steps/${step.step_key}/approve`, { method: 'POST' }))}>Approve</button>
        <button onClick={() => setConfirm({ label: 'Reject step', fn: () => act(() => api(`/api/workflows/runs/${run.id}/steps/${step.step_key}/reject`, { method: 'POST' })) })}>Reject</button></div>)}
    </div>}

    {tab === 'Reconciliation' && <div className="card">
      {can('recon_write') && <button onClick={() => act(() => api('/api/reconciliation/run', { method: 'POST', body: JSON.stringify({}) }))}>Run reconciliation</button>} <Tip t="Workday vs Identity/Payroll/Enterprise DB" />
      {data.ai && <div>Exception summary (rule-based): {(data.ai.groups || []).map((g: any) => `${g.rule} (${g.classification}) x${g.count}`).join(' · ')}</div>}
      <table><tbody>{(data.exc || []).map((e: any) => <tr key={e.id}><td>{e.employee_id}</td><td>{e.rule}</td><td><span className="badge">{e.severity}</span></td><td>{e.detail}</td><td>{e.proposed_fix}</td><td>{e.status}</td>
        <td>{e.status === 'open' && can('recon_write') && <><button onClick={() => act(() => api(`/api/reconciliation/exceptions/${e.id}/approve`, { method: 'POST' }))}>Approve fix</button><button onClick={() => act(() => api(`/api/reconciliation/exceptions/${e.id}/reject`, { method: 'POST' }))}>Reject</button></>}</td></tr>)}</tbody></table>
      <div>Runs: {JSON.stringify(data.runs)}</div>
    </div>}

    {tab === 'Integrations' && <div className="card">
      {can('integrations') && <button onClick={() => act(() => api('/api/integrations/dispatch', { method: 'POST' }))}>Dispatch outbox</button>}
      {(data.intg?.adapters || []).map((a: any) => <div key={a.name}>{a.name} · {a.mode} · {a.health} · {a.latency_ms}ms
        {can('integrations') && <button onClick={() => act(() => api(`/api/integrations/adapters/${a.name}/outage`, { method: 'POST', body: JSON.stringify({ down: !a.outage }) }))}>{a.outage ? 'Recover' : 'Simulate outage'}</button>}
        {can('integrations') && ['identity', 'itsm', 'payroll', 'enterprise_db', 'internal_hr_app'].includes(a.name) && <button onClick={() => act(() => api(`/api/integrations/sync/${a.name}`, { method: 'POST' }))}>Sync now</button>}</div>)}
      <div>Sync watermarks: {JSON.stringify(data.intg?.sync_status)}</div>
      <table><tbody>{(data.intg?.events || []).map((e: any) => <tr key={e.id}><td>{e.system}</td><td>{e.event_type}</td><td>{e.status}</td><td>{e.attempts}</td>
        <td>{can('integrations') && <button onClick={() => act(() => api(`/api/integrations/events/${e.id}/replay`, { method: 'POST' }))}>Replay</button>}</td></tr>)}</tbody></table>
    </div>}

    {tab === 'Workflows' && <div className="card">
      <label>Employee <input value={wfEmployee} onChange={e => setWfEmployee(e.target.value)} /></label>
      {(data.wf?.definitions || []).map((w: any) => <div key={w.id}>
        <b>{w.name}</b> · {w.schedule} · SLA {w.sla_hours}h
        {can('workflows_run') && <button onClick={() => act(async () => setSelectedRun(await api(`/api/workflows/${w.id}/run`, { method: 'POST', body: JSON.stringify({ employee_id: wfEmployee }) })))}>Run now</button>}
        <div>{(w.steps || []).map((s: any) => `${s.key} (${s.type}${s.parallel_group ? ', ' + s.parallel_group : ''})`).join(' → ')}</div>
      </div>)}
      <h3>Runs</h3>
      <table><tbody>{(data.wf?.runs || []).map((r: any) => <tr key={r.id}><td>{r.id}</td><td>{r.workflow_name}</td><td>{r.employee_id}</td><td>{r.status}{r.escalated ? ' · escalated' : ''}</td>
        <td><button onClick={async () => setSelectedRun(await api(`/api/workflows/runs/${r.id}`))}>Detail</button>
          {can('workflows_run') && !['completed', 'cancelled'].includes(r.status) && <button onClick={() => setConfirm({ label: 'Cancel run', fn: () => act(() => api(`/api/workflows/runs/${r.id}/cancel`, { method: 'POST' })) })}>Cancel</button>}</td></tr>)}</tbody></table>
      {selectedRun && <div><h3>Run {selectedRun.id} · {selectedRun.status}</h3>
        {(selectedRun.steps || []).map((s: any) => <div key={s.step_key}>{s.step_key} · {s.type} · {s.status} · attempts {s.attempts}{s.detail ? ` · ${s.detail}` : ''}
          {s.status === 'waiting_approval' && <button onClick={() => act(async () => setSelectedRun(await api(`/api/workflows/runs/${selectedRun.id}/steps/${s.step_key}/approve`, { method: 'POST' })))}>Approve</button>}
          {s.status === 'failed' && can('workflows_run') && <button onClick={() => act(async () => setSelectedRun(await api(`/api/workflows/runs/${selectedRun.id}/steps/${s.step_key}/retry`, { method: 'POST' })))}>Retry</button>}</div>)}
      </div>}
    </div>}

    {tab === 'Simulator' && <div className="card">
      <h3>Workday simulator (SIMULATED)</h3>
      {(['employee_id', 'first_name', 'last_name', 'email', 'department', 'manager', 'title'] as const).map(f => <input key={f} value={(sim as any)[f]} onChange={e => setSim({ ...sim, [f]: e.target.value })} placeholder={f} />)}
      <button onClick={() => act(() => simEvent('EmployeeCreated', sim))}>Hire</button>
      <button onClick={() => act(() => simEvent('EmployeeUpdated', { employee_id: sim.employee_id, department: sim.department, manager: sim.manager }))}>Transfer</button>
      <button onClick={() => setConfirm({ label: 'Terminate employee', fn: () => act(() => simEvent('EmployeeTerminated', { employee_id: sim.employee_id })) })}>Terminate</button>
      <h3>Adapter outages</h3>
      {(data.intg?.adapters || []).map((a: any) => <div key={a.name}>{a.name}: {a.health} <button onClick={() => act(() => api(`/api/integrations/adapters/${a.name}/outage`, { method: 'POST', body: JSON.stringify({ down: !a.outage }) }))}>{a.outage ? 'Recover' : 'Simulate outage'}</button></div>)}
    </div>}

    {tab === 'Monitoring' && data.mon && <div className="grid">
      {[['Failed API requests', data.mon.failed_api_requests], ['Failed workflows', data.mon.failed_workflows], ['Sync errors', data.mon.sync_errors], ['Invalid records', data.mon.invalid_records], ['Avg latency ms', data.mon.avg_latency_ms], ['Retry attempts', data.mon.retry_attempts], ['Open exceptions', data.mon.open_exceptions]].map(([k, v]: any) => <div className="card" key={k}><div>{k}</div><b>{v}</b></div>)}
      <div className="card">Delayed approvals {JSON.stringify(data.mon.delayed_approvals)}</div>
      <div className="card">Adapters {(data.mon.adapters || []).map((a: any) => `${a.name}:${a.health}`).join(' · ')}</div>
      <div className="card">Recent failures {JSON.stringify(data.mon.recent_failed_requests)}</div>
    </div>}

    {tab === 'Import' && <div className="card">CSV import <Tip t="Columns: employee_id,first_name,last_name,email,department,manager" /><input type="file" accept=".csv" onChange={importFile} /></div>}
    {tab === 'Audit' && <div className="card"><table><tbody>{(data.audit || []).map((a: any) => <tr key={a.id}><td>{a.actor}</td><td>{a.action}</td><td>{a.entity}</td><td>{a.detail}</td></tr>)}</tbody></table></div>}
    {tab === 'Live Feed' && <div className="card">{feed.map((f, i) => <div key={i}>{JSON.stringify(f)}</div>)}{(data.events || []).slice(0, 20).map((e: any) => <div key={e.id}>{e.event_type} · {e.entity} · {e.actor}</div>)}</div>}
  </div>
}
