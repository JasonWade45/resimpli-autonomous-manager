import React, { useEffect, useState } from 'react';
import { api } from './api';

export function Panel({ title, actions, children }: { title: string; actions?: React.ReactNode; children: React.ReactNode }) {
  return <div className="panel"><div className="panel-head"><h2>{title}</h2>{actions}</div>{children}</div>;
}

export function Badge({ kind = '', children }: { kind?: string; children: React.ReactNode }) {
  return <span className={`badge ${kind}`}>{children}</span>;
}

function ErrorBox({ error }: { error: string }) {
  return error ? <div className="error">{error}</div> : null;
}

export function OverviewPage() {
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState('');
  const load = () => api.overview().then(setData).catch((e) => setError(String(e)));
  useEffect(() => { load(); }, []);
  if (!data) return <ErrorBox error={error} />;
  const counts = data.counts || {};
  return <>
    <div className="banner">
      {data.source === 'test'
        ? 'ISOLATED TEST DATA — not a live REsimpli connection. Configure verified endpoints and credentials to sync real records.'
        : `Source: ${data.source}. Connection: ${data.connection.status}.`}
    </div>
    <div className="grid">
      {Object.entries(counts).map(([key, value]) => (
        <div className="panel" key={key}>
          <div className="stat-label">{key.replace(/_/g, ' ')}</div>
          <div className="stat">{String(value)}</div>
        </div>
      ))}
    </div>
    <div className="grid" style={{ gridTemplateColumns: '1fr 1fr' }}>
      <Panel title="Lead status distribution">
        <table><thead><tr><th>Status</th><th>Count</th></tr></thead><tbody>
          {data.leads_by_status.map((r: any) => <tr key={r.status}><td>{r.status || 'UNKNOWN'}</td><td>{r.n}</td></tr>)}
        </tbody></table>
      </Panel>
      <Panel title="System health" actions={<Badge kind={data.health.healthy ? 'ok' : 'danger'}>{data.health.healthy ? 'HEALTHY' : 'DEGRADED'}</Badge>}>
        <p className="muted small">Database: {data.health.database.ok ? 'OK' : 'ERROR'} · Audit chain: {data.health.audit_chain.ok ? 'OK' : 'BROKEN'} · Pending approvals: {data.health.pending_approvals}</p>
        {data.health.issues.length > 0 && <ul className="small">{data.health.issues.map((i: string, n: number) => <li key={n}>{i}</li>)}</ul>}
      </Panel>
    </div>
    <Panel title="Recent verified findings" actions={<Badge>LIVE LOCAL DATA</Badge>}>
      {data.recent_findings.length === 0 && <p className="muted">No findings yet. Run a sync and analysis from a module page.</p>}
      {data.recent_findings.map((f: any, i: number) => <div className={`finding ${f.kind}`} key={i}>
        <div className="finding-title"><Badge kind={f.kind}>{f.kind}</Badge> {f.title} <span className="muted small">· {f.category} · {f.ts}</span></div>
        <div className="small">{String(f.detail)}</div>
      </div>)}
    </Panel>
    <div className="grid" style={{ gridTemplateColumns: '1fr 1fr' }}>
      <Panel title="Recent synchronization">
        <table><thead><tr><th>Entity</th><th>Status</th><th>Written</th></tr></thead><tbody>
          {data.recent_syncs.map((s: any, i: number) => <tr key={i}><td>{s.entity}</td><td><Badge kind={s.status === 'SUCCESS' ? 'ok' : 'danger'}>{s.status}</Badge></td><td>{s.records_written}</td></tr>)}
        </tbody></table>
      </Panel>
      <Panel title="Pending approvals">
        {data.pending_approvals.length === 0 ? <p className="muted">No pending approvals.</p> :
          data.pending_approvals.map((a: any) => <p key={a.id} className="small"><Badge kind="warn">#{a.id}</Badge> {a.action} · {a.resource_type}</p>)}
      </Panel>
    </div>
  </>;
}

const ENTITY_LABELS: Record<string, string> = {
  leads: 'Leads', buyers: 'Buyers', transactions: 'Transactions', automations: 'Automations',
  marketing: 'Marketing', financial: 'Financials',
};

export function EntityPage({ entity }: { entity: string }) {
  const [rows, setRows] = useState<any[]>([]);
  const [total, setTotal] = useState(0);
  const [source, setSource] = useState('');
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('');
  const [selected, setSelected] = useState<any>(null);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const load = () => api.list(entity, q, status)
    .then((r) => { setRows(r.items); setTotal(r.total); setSource(r.source); setError(''); })
    .catch((e) => setError(String(e)));

  useEffect(() => { const t = setTimeout(load, 200); return () => clearTimeout(t); }, [q, status]);

  const act = (promise: Promise<any>, done: string) => {
    setMessage('Working...'); setError('');
    promise.then((r) => { setMessage(done + (r.status ? ` — ${r.status}` : '')); load(); })
      .catch((e) => { setError(String(e)); setMessage(''); });
  };

  return <>
    <Panel title={ENTITY_LABELS[entity] || entity} actions={<Badge>{total} records · source: {source || '—'}</Badge>}>
      <div className="toolbar">
        <input placeholder="Search records..." value={q} onChange={(e) => setQ(e.target.value)} />
        <input placeholder="Filter by status" value={status} onChange={(e) => setStatus(e.target.value)} />
        <button className="btn" onClick={() => act(api.sync(entity), 'Sync complete')}>Sync now</button>
        <button className="btn ghost" onClick={() => act(api.analyze(entity), 'Analysis complete')}>Run analysis</button>
        <button className="btn ghost" onClick={load}>Refresh</button>
      </div>
      {message && <p className="success">{message}</p>}
      <ErrorBox error={error} />
      <div className="scroll">
        <table><thead><tr><th>External ID</th><th>Name</th><th>Status</th><th>City / Address</th><th>Updated</th></tr></thead><tbody>
          {rows.map((r, i) => <tr key={i} onClick={() => setSelected(r)}>
            <td>{String(r.external_id || '')}</td>
            <td>{String(r.full_name || r.name || '')}</td>
            <td>{String(r.status || '')}</td>
            <td>{String(r.city || r.property_address || '')}</td>
            <td>{String(r.updated_at || r.synced_at || '')}</td>
          </tr>)}
        </tbody></table>
      </div>
      {selected && <div className="drawer">
        <div className="panel-head"><h2>Record detail — {String(selected.external_id)}</h2><button className="btn ghost" onClick={() => setSelected(null)}>Close</button></div>
        <pre>{JSON.stringify(selected, null, 2)}</pre>
      </div>}
    </Panel>
  </>;
}

export function AutomationsPage() {
  const [tab, setTab] = useState<'records' | 'proposals'>('records');
  const [proposals, setProposals] = useState<any[]>([]);
  const [error, setError] = useState('');
  const load = () => api.proposals().then((r) => setProposals(r.items)).catch((e) => setError(String(e)));
  useEffect(() => { if (tab === 'proposals') load(); }, [tab]);
  return <>
    <div className="tabs">
      <button className={`tab ${tab === 'records' ? 'active' : ''}`} onClick={() => setTab('records')}>Discovered automations</button>
      <button className={`tab ${tab === 'proposals' ? 'active' : ''}`} onClick={() => setTab('proposals')}>Proposed configurations</button>
    </div>
    {tab === 'records'
      ? <EntityPage entity="automations" />
      : <Panel title="Proposed automation configurations">
          <div className="banner">Proposals are drafts only. Validation and dry-run testing must pass; activation additionally requires level 3 and explicit approval.</div>
          <ErrorBox error={error} />
          {proposals.length === 0 && <p className="muted">No proposals yet. Create one through the API.</p>}
          {proposals.map((p) => <div className="panel" key={p.id}>
            <div className="panel-head"><h2>#{p.id} — {p.title}</h2><Badge kind={p.status === 'tested' ? 'ok' : 'warn'}>{p.status}</Badge></div>
            <pre>{JSON.stringify(p, null, 2)}</pre>
            <div className="toolbar">
              <button className="btn ghost" onClick={() => api.testProposal(p.id).then(load).catch((e) => setError(String(e)))}>Run dry-run test</button>
              <button className="btn" onClick={() => api.applyProposal(p.id, null).then((r) => alert(JSON.stringify(r, null, 2))).catch((e) => setError(String(e)))}>Request apply</button>
            </div>
          </div>)}
        </Panel>}
  </>;
}

const REPORT_NAMES = ['daily', 'weekly', 'monthly', 'leads', 'buyers', 'automations', 'transactions', 'financial', 'system_health'];

export function ReportsPage() {
  const [selected, setSelected] = useState('daily');
  const [report, setReport] = useState<any>(null);
  const [message, setMessage] = useState('');
  const load = (name: string) => api.report(name).then((r) => { setReport(r.report); setMessage(''); }).catch((e) => setMessage(String(e)));
  return <Panel title="Reports">
    <p className="muted small">Reports are generated from synchronized local records and verified findings.</p>
    <div className="toolbar">
      <select value={selected} onChange={(e) => setSelected(e.target.value)}>
        {REPORT_NAMES.map((n) => <option key={n} value={n}>{n}</option>)}
      </select>
      <button className="btn" onClick={() => api.generateReport(selected).then(() => load(selected)).catch((e) => setMessage(String(e)))}>Generate</button>
      <button className="btn ghost" onClick={() => load(selected)}>Load latest</button>
    </div>
    {message && <p className="error">{message}</p>}
    {report ? <pre>{JSON.stringify(report, null, 2)}</pre> : <p className="muted">No report loaded.</p>}
  </Panel>;
}

export function AIAssistantPage() {
  const [question, setQuestion] = useState('What needs attention right now?');
  const [answer, setAnswer] = useState<any>(null);
  const [availability, setAvailability] = useState<any>(null);
  const [error, setError] = useState('');
  useEffect(() => { api.aiStatus().then(setAvailability).catch((e) => setError(String(e))); }, []);
  return <Panel title="AI Assistant" actions={<Badge kind={availability?.available ? 'ok' : 'warn'}>{availability?.available ? 'OLLAMA READY' : 'DETERMINISTIC FALLBACK'}</Badge>}>
    <div className="banner">AI-generated text is clearly separated from verified local facts. The system remains fully operational without Ollama.</div>
    <div className="toolbar">
      <input style={{ flex: 1 }} value={question} onChange={(e) => setQuestion(e.target.value)} />
      <button className="btn" onClick={() => api.ask(question).then(setAnswer).catch((e) => setError(String(e)))}>Ask</button>
    </div>
    <ErrorBox error={error} />
    {answer && <><p><Badge>{answer.label}</Badge></p><pre>{answer.answer}</pre></>}
  </Panel>;
}

export function ApprovalsPage() {
  const [items, setItems] = useState<any[]>([]);
  const [error, setError] = useState('');
  const [form, setForm] = useState({ action: 'record.delete', resource_type: 'lead', resource_id: '', note: '' });
  const load = () => api.approvals().then((r) => setItems(r.items)).catch((e) => setError(String(e)));
  useEffect(() => { load(); }, []);
  return <Panel title="Approval Center">
    <p className="muted small">Level-3 operations require an approved, unexpired and unconsumed request. Approval decisions are audited.</p>
    <div className="toolbar">
      <input placeholder="action" value={form.action} onChange={(e) => setForm({ ...form, action: e.target.value })} />
      <input placeholder="resource type" value={form.resource_type} onChange={(e) => setForm({ ...form, resource_type: e.target.value })} />
      <input placeholder="resource id" value={form.resource_id} onChange={(e) => setForm({ ...form, resource_id: e.target.value })} />
      <button className="btn ghost" onClick={() => api.createApproval({ ...form, payload: { note: form.note }, requested_by: 'dashboard' }).then(load).catch((e) => setError(String(e)))}>Request</button>
    </div>
    <ErrorBox error={error} />
    <div className="scroll"><table><thead><tr><th>ID</th><th>Action</th><th>Resource</th><th>Status</th><th>Expires</th><th>Decision</th></tr></thead><tbody>
      {items.map((a) => <tr key={a.id}>
        <td>#{a.id}</td><td>{a.action}</td><td>{a.resource_type}/{String(a.resource_id || '')}</td>
        <td><Badge kind={a.status === 'APPROVED' ? 'ok' : a.status === 'PENDING' ? 'warn' : ''}>{a.status}{a.expired ? ' (expired)' : ''}</Badge></td>
        <td className="small">{a.expires_at}</td>
        <td>{a.status === 'PENDING' ? <span>
          <button className="btn" onClick={() => api.decideApproval(a.id, 'approve', '').then(load).catch((e) => setError(String(e)))}>Approve</button>{' '}
          <button className="btn danger" onClick={() => api.decideApproval(a.id, 'reject', '').then(load).catch((e) => setError(String(e)))}>Reject</button>
        </span> : <span className="muted small">{a.decided_by || '—'}</span>}</td>
      </tr>)}
    </tbody></table></div>
  </Panel>;
}

export function LogsPage() {
  const [logs, setLogs] = useState<any[]>([]);
  const [chain, setChain] = useState<any>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    api.audit().then((r) => setLogs(r.items)).catch((e) => setError(String(e)));
    api.auditVerify().then(setChain).catch((e) => setError(String(e)));
  }, []);
  return <Panel title="Activity Logs" actions={<Badge kind={chain?.valid ? 'ok' : 'danger'}>AUDIT CHAIN {chain?.valid ? 'VALID' : 'INVALID'}</Badge>}>
    <ErrorBox error={error} />
    <div className="scroll"><table><thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Resource</th><th>Result</th><th>Level</th></tr></thead><tbody>
      {logs.map((l) => <tr key={l.id}><td className="small">{l.ts}</td><td>{l.actor}</td><td>{l.action}</td><td>{String(l.resource_type || '')}/{String(l.resource_id || '')}</td><td>{l.result}</td><td>{l.permission_level ?? '—'}</td></tr>)}
    </tbody></table></div>
  </Panel>;
}

export function HealthPage() {
  const [status, setStatus] = useState<any>(null);
  const [error, setError] = useState('');
  useEffect(() => { api.status().then(setStatus).catch((e) => setError(String(e))); }, []);
  if (!status) return <ErrorBox error={error} />;
  return <>
    <Panel title="Background jobs">
      <div className="scroll"><table><thead><tr><th>Job</th><th>Status</th><th>Last run</th><th>Next run</th><th>Runs</th><th>Failures</th><th>Last error</th></tr></thead><tbody>
        {status.jobs.map((j: any) => <tr key={j.name}>
          <td>{j.name}</td><td><Badge kind={j.status === 'FAILED' ? 'danger' : 'ok'}>{j.status}</Badge></td>
          <td className="small">{String(j.last_run_at || '—')}</td><td className="small">{String(j.next_run_at || '—')}</td>
          <td>{j.run_count}</td><td>{j.failure_count}</td><td className="small">{String(j.last_error || '')}</td>
        </tr>)}
      </tbody></table></div>
    </Panel>
    <Panel title="Verified endpoint registry">
      <p className="muted small">Unverified endpoints are never called. No API response is invented.</p>
      <table><thead><tr><th>Endpoint</th><th>Verified</th><th>Notes</th></tr></thead><tbody>
        {Object.entries(status.endpoints).map(([name, spec]: any) => <tr key={name}><td>{name}</td>
          <td><Badge kind={spec.callable ? 'ok' : 'warn'}>{spec.callable ? 'YES' : 'NO'}</Badge></td><td className="small">{spec.notes}</td></tr>)}
      </tbody></table>
    </Panel>
  </>;
}

export function AutomationPage() {
  const [status, setStatus] = useState<any>(null);
  const [notes, setNotes] = useState<any[]>([]);
  const [browser, setBrowser] = useState<any>(null);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const load = () => {
    api.automationStatus().then(setStatus).catch((e) => setError(String(e)));
    api.automationNotifications().then((r) => setNotes(r.items)).catch(() => undefined);
    api.browserStatus().then(setBrowser).catch(() => undefined);
  };
  useEffect(load, []);

  const toggle = (name: string, enabled: boolean) => {
    api.toggleJob(name, enabled)
      .then(() => { setMessage(`${name} ${enabled ? 'enabled' : 'disabled'}`); load(); })
      .catch((e) => setMessage(String(e)));
  };
  const sync = () => {
    setMessage('Running sync...');
    api.automationSync()
      .then((r) => setMessage('Sync complete: ' + Object.values(r.results || {}).map((x: any) => `${x.entity}=${x.status}${x.unchanged ? ' (unchanged)' : ''}`).join(', ')))
      .catch((e) => setMessage(String(e)));
  };
  const ack = (id: number) => {
    api.acknowledgeNotification(id).then(() => load()).catch((e) => setMessage(String(e)));
  };

  if (!status) return <ErrorBox error={error} />;
  return <>
    {message && <div className="banner">{message}</div>}
    <Panel title="Autonomy policy" actions={<button className="btn" onClick={sync}>Run sync now</button>}>
      <p className="muted">Read-only sync is fully automatic. Writes and messages stay behind explicit approval. {status.policy?.incremental_sync}.</p>
      <p className="small">Scheduler: <Badge kind={status.scheduler_running ? 'ok' : 'warn'}>{status.scheduler_running ? 'RUNNING' : 'STOPPED'}</Badge>
        &nbsp; Permission: <Badge>{status.policy?.default_permission_level}</Badge>
        &nbsp; External messaging: <Badge kind="warn">{status.policy?.external_messaging}</Badge></p>
    </Panel>
    <Panel title="Scheduled jobs">
      <div className="scroll"><table><thead><tr><th>Job</th><th>Status</th><th>Enabled</th><th>Next run</th><th>Runs</th><th>Failures</th><th>Action</th></tr></thead><tbody>
        {status.jobs.map((j: any) => <tr key={j.name}>
          <td>{j.name}</td><td><Badge kind={j.status === 'FAILED' ? 'danger' : 'ok'}>{j.status}</Badge></td>
          <td>{j.enabled ? 'yes' : 'no'}</td><td className="small">{String(j.next_run_at || '—')}</td>
          <td>{j.run_count}</td><td>{j.failure_count}</td>
          <td><button className="btn ghost" onClick={() => toggle(j.name, !j.enabled)}>{j.enabled ? 'Disable' : 'Enable'}</button></td>
        </tr>)}
      </tbody></table></div>
      <p className="muted small">Toggling jobs requires CONTROLLED EXECUTION (level 2).</p>
    </Panel>
    <Panel title="Incremental sync state">
      <div className="scroll"><table><thead><tr><th>Entity</th><th>Last success</th><th>Last change</th><th>Unchanged runs</th><th>Fetched</th><th>Written</th></tr></thead><tbody>
        {status.sync_state.map((s: any) => <tr key={s.entity}>
          <td>{s.entity}</td><td className="small">{String(s.last_success_at || '—')}</td>
          <td className="small">{String(s.last_change_at || '—')}</td><td>{s.unchanged_runs}</td>
          <td>{s.last_fetched}</td><td>{s.last_written}</td>
        </tr>)}
      </tbody></table></div>
    </Panel>
    <Panel title="Read-only browser capture (API gaps)">
      {!browser ? <p className="muted">Browser capture status unavailable.</p> : <>
        <p className="muted small">Fills Transactions and Automations by reading what the REsimpli web UI itself fetches. Mutating requests are aborted at the network layer, so this layer cannot write.</p>
        <p className="small">
          Enabled: <Badge kind={browser.enabled ? 'ok' : 'warn'}>{browser.enabled ? 'yes' : 'no'}</Badge>
          &nbsp; Ready: <Badge kind={browser.available ? 'ok' : 'warn'}>{browser.available ? 'yes' : 'no'}</Badge>
          &nbsp; Session state: <Badge kind={browser.session_state ? 'ok' : 'warn'}>{browser.session_state ? 'saved' : 'none'}</Badge>
          &nbsp; Mode: <Badge kind="ok">READ ONLY</Badge>
        </p>
        {!browser.available && <p className="small muted">Reason: {browser.reason}</p>}
        <div className="scroll" style={{ marginTop: 10 }}><table><thead><tr><th>Entity</th><th>Snapshot</th></tr></thead><tbody>
          {(browser.snapshots || []).map((s: any) => <tr key={s.entity}>
            <td>{s.entity}</td>
            <td><Badge kind={s.exists ? 'ok' : 'warn'}>{s.exists ? 'captured' : 'missing'}</Badge></td>
          </tr>)}
        </tbody></table></div>
        <p className="small muted">Last discovery: {String(browser.last_discovery_at || 'never')}</p>
        <div style={{ display: 'flex', gap: 8 }}>
          <button className="btn ghost" onClick={() => {
            setMessage('Discovering UI responses...');
            api.browserDiscover().then((r) => { setMessage('Discovery: ' + (r.status || '') + (r.responses ? ` (${r.responses} responses)` : '') + (r.reason ? ` — ${r.reason}` : '')); load(); })
              .catch((e) => setMessage(String(e)));
          }}>Discover</button>
          <button className="btn ghost" onClick={() => {
            setMessage('Refreshing snapshots...');
            api.browserRefresh().then((r) => { setMessage('Refresh: ' + (r.status || '') + (r.reason ? ` — ${r.reason}` : '')); load(); })
              .catch((e) => setMessage(String(e)));
          }}>Refresh snapshots</button>
        </div>
        <p className="muted small">Capture requires CONTROLLED EXECUTION (level 2). Sign in once with `python -m app.browser.cli login` to save a session.</p>
      </>}
    </Panel>
    <Panel title="Notifications">
      {notes.length === 0 ? <p className="muted">No alerts. System is operating normally.</p> :
        <div className="scroll"><table><thead><tr><th>Time</th><th>Level</th><th>Title</th><th>Detail</th><th>Status</th><th></th></tr></thead><tbody>
          {notes.map((n) => <tr key={n.id}>
            <td className="small">{String(n.ts)}</td>
            <td><Badge kind={n.level === 'ERROR' ? 'danger' : 'warn'}>{n.level}</Badge></td>
            <td>{n.title}</td><td className="small">{String(n.detail || '')}</td><td>{n.status}</td>
            <td>{n.status === 'new' && <button className="btn ghost" onClick={() => ack(n.id)}>Ack</button>}</td>
          </tr>)}
        </tbody></table></div>}
    </Panel>
    <Panel title="Report deliveries">
      {status.report_deliveries.length === 0 ? <p className="muted">No scheduled reports delivered yet.</p> :
        <div className="scroll"><table><thead><tr><th>Report</th><th>Delivered</th><th>Destination</th><th>Status</th></tr></thead><tbody>
          {status.report_deliveries.map((r: any, i: number) => <tr key={i}>
            <td>{r.report_name}</td><td className="small">{String(r.delivered_at)}</td>
            <td>{r.destination}</td><td><Badge kind="ok">{r.status}</Badge></td>
          </tr>)}
        </tbody></table></div>}
    </Panel>
  </>;
}

export function SettingsPage() {
  const [settings, setSettings] = useState<any>(null);
  const [level, setLevel] = useState(1);
  const [approvalId, setApprovalId] = useState('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  useEffect(() => { api.settings().then(setSettings).catch((e) => setError(String(e))); }, []);
  return <Panel title="Settings">
    <ErrorBox error={error} />
    {settings && <pre>{JSON.stringify(settings, null, 2)}</pre>}
    <div className="panel-head" style={{ marginTop: 18 }}><h2>Permission level</h2><Badge kind="warn">LEVEL 3 REQUIRED</Badge></div>
    <p className="muted small">1 = Read only · 2 = Controlled execution · 3 = Sensitive operations. Changing level is a sensitive action requiring an approved request.</p>
    <div className="toolbar">
      <select value={level} onChange={(e) => setLevel(Number(e.target.value))}><option value={1}>1 — Read only</option><option value={2}>2 — Controlled execution</option><option value={3}>3 — Sensitive operations</option></select>
      <input placeholder="Approval ID" value={approvalId} onChange={(e) => setApprovalId(e.target.value)} />
      <button className="btn" onClick={() => api.setPermission(level, approvalId ? Number(approvalId) : null).then((r) => { setMessage(JSON.stringify(r)); setSettings({ ...settings, permission_level: level }); }).catch((e) => setError(String(e)))}>Apply</button>
    </div>
    {message && <p className="success">{message}</p>}
  </Panel>;
}
