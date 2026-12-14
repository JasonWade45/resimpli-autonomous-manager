import React, { useEffect, useState } from 'react';
import { settingsCenterApi as sc } from './api';
import { Badge, Panel } from './components';

type Message = { text: string; ok: boolean } | null;

export default function SettingsCenter() {
  const [categories, setCategories] = useState<string[]>([]);
  const [active, setActive] = useState('General Settings');
  const [overview, setOverview] = useState<any>(null);
  const [catalog, setCatalog] = useState<any[]>([]);
  const [providers, setProviders] = useState<any>({});
  const [credentials, setCredentials] = useState<any[]>([]);
  const [env, setEnv] = useState<any[]>([]);
  const [history, setHistory] = useState<any[]>([]);
  const [values, setValues] = useState<Record<string, string>>({});
  const [approvalId, setApprovalId] = useState('');
  const [message, setMessage] = useState<Message>(null);
  const [importText, setImportText] = useState('');
  const [newCred, setNewCred] = useState({ provider: 'openai', name: '', value: '', base_url: '', organization_id: '', extra: '{}' });
  const [newEnv, setNewEnv] = useState({ key: '', value: '' });

  const aid = () => (approvalId ? Number(approvalId) : null);
  const report = (ok: boolean, text: string) => setMessage({ ok, text });
  const fail = (e: unknown) => report(false, String(e));

  const loadAll = () => {
    sc.categories().then((r) => { setCategories(r.categories); setActive(r.categories[0]); }).catch(fail);
    sc.overview().then(setOverview).catch(fail);
    sc.catalog().then((r) => {
      setCatalog(r.items);
      const initial: Record<string, string> = {};
      r.items.forEach((i: any) => { initial[i.key] = i.secret ? '' : String(i.value ?? ''); });
      setValues(initial);
    }).catch(fail);
    sc.providers().then((r) => setProviders(r.providers)).catch(fail);
    sc.credentials().then((r) => setCredentials(r.items)).catch(fail);
    sc.env().then((r) => setEnv(r.items)).catch(fail);
    sc.history().then((r) => setHistory(r.items)).catch(fail);
  };

  useEffect(() => { loadAll(); }, []);

  const run = (promise: Promise<any>, success: string) => {
    promise.then((r) => { report(true, success); loadAll(); return r; }).catch(fail);
  };

  const healthCard = (label: string, value: any, kind = '') => (
    <div className="panel"><div className="stat-label">{label}</div><div className={`stat ${kind}`}>{value}</div></div>
  );

  const renderSettingRow = (item: any) => (
    <tr key={item.key}>
      <td><strong>{item.label}</strong><div className="muted small">{item.description}</div>
        <div className="small"><Badge kind={item.status === 'MISSING' ? 'danger' : 'ok'}>{item.status}</Badge>{' '}
          {item.required ? <Badge>REQUIRED</Badge> : <Badge>OPTIONAL</Badge>}{' '}
          {item.secret ? <Badge kind="warn">SECRET</Badge> : null}{' '}
          {item.protected ? <Badge kind="danger">PROTECTED</Badge> : null}{' '}
          {item.restart_required ? <Badge kind="warn">RESTART</Badge> : null}</div></td>
      <td style={{ minWidth: 230 }}>
        <input style={{ width: '100%' }} type={item.secret ? 'password' : 'text'}
          placeholder={item.secret ? (item.value || 'not configured') : String(item.default ?? '')}
          value={values[item.key] ?? ''}
          onChange={(e) => setValues({ ...values, [item.key]: e.target.value })} />
      </td>
      <td>
        <button className="btn" disabled={!values[item.key]} onClick={() => run(
          sc.setSetting(item.key, values[item.key], aid(), `updated via dashboard`), 'Setting saved'
        )}>Save</button>{' '}
        {item.default !== null && item.default !== undefined && <button className="btn ghost"
          onClick={() => run(sc.resetSetting(item.key, aid()), 'Reset to default')}>Reset</button>}
      </td>
    </tr>
  );

  const renderCredentialManager = () => (
    <>
      <Panel title="Add credential" actions={<Badge kind="warn">ENCRYPTED AT REST</Badge>}>
        <div className="toolbar">
          <select value={newCred.provider} onChange={(e) => setNewCred({ ...newCred, provider: e.target.value })}>
            {Object.keys(providers).map((p) => <option key={p} value={p}>{providers[p]?.label || p}</option>)}
          </select>
          <input placeholder="Credential name" value={newCred.name} onChange={(e) => setNewCred({ ...newCred, name: e.target.value })} />
          <input type="password" placeholder="API key / secret" value={newCred.value} onChange={(e) => setNewCred({ ...newCred, value: e.target.value })} />
          <input placeholder="Base URL (optional)" value={newCred.base_url} onChange={(e) => setNewCred({ ...newCred, base_url: e.target.value })} />
          <input placeholder="Organization ID (optional)" value={newCred.organization_id} onChange={(e) => setNewCred({ ...newCred, organization_id: e.target.value })} />
          <input placeholder='Extra JSON, e.g. {"test_path":"/models"}' value={newCred.extra} onChange={(e) => setNewCred({ ...newCred, extra: e.target.value })} />
          <button className="btn" onClick={() => {
            try {
              const extra = JSON.parse(newCred.extra || '{}');
              run(sc.createCredential({ ...newCred, extra, enabled: true }, aid()), 'Credential saved securely');
              setNewCred({ ...newCred, name: '', value: '', extra: '{}' });
            } catch (e) { fail(e); }
          }}>Add credential</button>
        </div>
        {providers[newCred.provider] && <p className="muted small">{providers[newCred.provider].note}</p>}
      </Panel>
      <Panel title="Configured credentials">
        <div className="scroll"><table><thead><tr><th>Provider</th><th>Name</th><th>Secret</th><th>Base URL</th><th>Status</th><th>Last tested</th><th>Actions</th></tr></thead><tbody>
          {credentials.map((c) => <tr key={c.id}>
            <td>{c.provider}</td><td>{c.name}</td><td><code>{c.masked_value || '—'}</code></td>
            <td className="small">{c.base_url || '—'}</td>
            <td><Badge kind={c.status === 'SUCCESS' ? 'ok' : c.status === 'FAILED' ? 'danger' : 'warn'}>{c.status}</Badge></td>
            <td className="small">{c.last_tested_at || 'never'}</td>
            <td>
              <button className="btn ghost" onClick={() => sc.testCredential(c.id).then((r) => {
                report(r.ok, `${c.name}: ${r.status} — ${r.message}`); loadAll();
              }).catch(fail)}>Test Connection</button>{' '}
              <button className="btn ghost" onClick={() => sc.revealCredential(c.id, aid()).then((r) => {
                report(true, `Revealed once: ${r.value}`);
              }).catch(fail)}>Reveal</button>{' '}
              <button className="btn danger" onClick={() => run(sc.deleteCredential(c.id, aid()), 'Credential deleted')}>Delete</button>
            </td>
          </tr>)}
        </tbody></table></div>
      </Panel>
    </>
  );

  const renderEnvManager = () => (
    <Panel title="Environment variables">
      <div className="toolbar">
        <input placeholder="KEY_NAME" value={newEnv.key} onChange={(e) => setNewEnv({ ...newEnv, key: e.target.value.toUpperCase() })} />
        <input type="password" placeholder="Value" value={newEnv.value} onChange={(e) => setNewEnv({ ...newEnv, value: e.target.value })} />
        <button className="btn" onClick={() => run(sc.setEnv(newEnv.key, newEnv.value, aid()), 'Variable saved')}>Add / Update</button>
      </div>
      <div className="scroll"><table><thead><tr><th>Key</th><th>Category</th><th>Value</th><th>Secret</th><th>Required</th><th>Restart</th><th>Actions</th></tr></thead><tbody>
        {env.map((e) => <tr key={e.key}>
          <td><strong>{e.key}</strong><div className="muted small">{e.description}</div></td>
          <td>{e.category}</td><td><code>{e.value || '—'}</code></td>
          <td>{e.is_secret ? 'yes' : 'no'}</td><td>{e.required ? 'yes' : 'no'}</td><td>{e.restart_required ? 'yes' : 'no'}</td>
          <td>{e.editable ? <button className="btn danger" onClick={() => run(sc.deleteEnv(e.key, aid()), 'Variable deleted')}>Delete</button> : <span className="muted">protected</span>}</td>
        </tr>)}
      </tbody></table></div>
    </Panel>
  );

  const special = (() => {
    if (active === 'API Keys & Secrets') return renderCredentialManager();
    if (active === 'Advanced Environment Variables') return renderEnvManager();
    if (active === 'Configuration History') return (
      <Panel title="Configuration version history">
        <p className="muted small">Every change is versioned and audited. Rollback restores the previous verified snapshot.</p>
        <div className="scroll"><table><thead><tr><th>Version</th><th>Scope</th><th>Target</th><th>Action</th><th>New value</th><th>Actor</th><th>Time</th><th></th></tr></thead><tbody>
          {history.map((h) => <tr key={h.id}>
            <td>v{h.version}</td><td>{h.scope}</td><td>{h.target_key}</td><td>{h.action}</td>
            <td className="small">{String(h.new_value ?? '—')}</td><td>{h.actor}</td><td className="small">{h.created_at}</td>
            <td>{h.rollback_data ? <button className="btn ghost" onClick={() => run(sc.rollback(h.version, aid()), 'Rollback requested')}>Rollback</button> : '—'}</td>
          </tr>)}
        </tbody></table></div>
      </Panel>
    );
    const items = catalog.filter((i) => i.category === active);
    return <Panel title={active}>
      {items.length === 0 ? <p className="muted">No fixed settings in this category. Manage credentials or environment variables in their dedicated tabs.</p> :
        <table><thead><tr><th>Setting</th><th>Value</th><th>Actions</th></tr></thead><tbody>{items.map(renderSettingRow)}</tbody></table>}
    </Panel>;
  })();

  return <>
    {message && <div className={message.ok ? 'success banner' : 'error banner'}>{message.text}</div>}
    <div className="banner">Approval ID (required for sensitive, protected, reveal, delete, import and restart operations):{' '}
      <input placeholder="e.g. 12" value={approvalId} onChange={(e) => setApprovalId(e.target.value)} /></div>

    {overview && <div className="grid">
      {healthCard('Configured integrations', overview.configured_integrations, 'ok')}
      {healthCard('Missing API keys', overview.missing_api_keys.length, overview.missing_api_keys.length ? 'error' : '')}
      {healthCard('Invalid credentials', overview.invalid_credentials.length, overview.invalid_credentials.length ? 'error' : '')}
      {healthCard('Disabled integrations', overview.disabled_integrations.length)}
      {healthCard('Pending restart', overview.pending_restart ? 'YES' : 'no', overview.pending_restart ? 'error' : 'ok')}
      {healthCard('Config version', `v${overview.config_version}`)}
    </div>}
    {overview && overview.configuration_errors.length > 0 && <div className="banner">{overview.configuration_errors.join('; ')}</div>}

    <div className="tabs">
      {categories.map((c) => <button key={c} className={`tab ${active === c ? 'active' : ''}`} onClick={() => setActive(c)}>{c}</button>)}
      <button className={`tab ${active === 'Configuration History' ? 'active' : ''}`} onClick={() => setActive('Configuration History')}>Configuration History</button>
    </div>

    {special}

    <Panel title="Configuration tools">
      <div className="toolbar">
        <button className="btn ghost" onClick={() => sc.exportConfig().then((r) => {
          const blob = new Blob([JSON.stringify(r, null, 2)], { type: 'application/json' });
          const a = document.createElement('a'); a.href = URL.createObjectURL(blob);
          a.download = 'resimpli-config-nonsecret.json'; a.click(); URL.revokeObjectURL(a.href);
          report(true, 'Exported non-secret configuration');
        }).catch(fail)}>Export Non-secret Configuration</button>
        <button className="btn ghost" onClick={() => run(sc.requestRestart(aid()), 'Restart requested')}>Request Restart</button>
      </div>
      <textarea style={{ width: '100%', minHeight: 100 }} placeholder="Paste exported configuration JSON to import (secrets are excluded)"
        value={importText} onChange={(e) => setImportText(e.target.value)} />
      <div className="toolbar"><button className="btn" onClick={() => {
        try { run(sc.importConfig(JSON.parse(importText), aid()), 'Configuration imported'); }
        catch (e) { fail(e); }
      }}>Import Configuration</button></div>
    </Panel>
  </>;
}
