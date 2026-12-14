import React, { useEffect, useState } from 'react';
import { api, getToken, setToken } from './api';
import {
  OverviewPage, EntityPage, AutomationsPage, ReportsPage, AIAssistantPage,
  ApprovalsPage, LogsPage, HealthPage, AutomationPage, Badge,
} from './components';
import SettingsCenter from './settingsCenter';

const SECTIONS = [
  ['overview', 'Overview'],
  ['leads', 'Leads'],
  ['buyers', 'Buyers'],
  ['transactions', 'Transactions'],
  ['automations', 'Automations'],
  ['marketing', 'Marketing'],
  ['financial', 'Financials'],
  ['reports', 'Reports'],
  ['ai', 'AI Assistant'],
  ['approvals', 'Approval Center'],
  ['logs', 'Activity Logs'],
  ['health', 'System Health'],
  ['automation', 'Automation'],
  ['settings', 'Settings'],
] as const;

type Section = typeof SECTIONS[number][0];

export default function App() {
  const [active, setActive] = useState<Section>('overview');
  const [token, setTokenState] = useState(getToken());
  const [status, setStatus] = useState<any>(null);
  const [error, setError] = useState('');

  const refreshStatus = () => api.status()
    .then((s) => { setStatus(s); setError(''); })
    .catch((e) => { setStatus(null); setError(String(e)); });

  useEffect(() => { refreshStatus(); }, [token]);

  const page = () => {
    switch (active) {
      case 'overview': return <OverviewPage />;
      case 'leads': return <EntityPage entity="leads" />;
      case 'buyers': return <EntityPage entity="buyers" />;
      case 'transactions': return <EntityPage entity="transactions" />;
      case 'automations': return <AutomationsPage />;
      case 'marketing': return <EntityPage entity="marketing" />;
      case 'financial': return <EntityPage entity="financial" />;
      case 'reports': return <ReportsPage />;
      case 'ai': return <AIAssistantPage />;
      case 'approvals': return <ApprovalsPage />;
      case 'logs': return <LogsPage />;
      case 'health': return <HealthPage />;
      case 'automation': return <AutomationPage />;
      case 'settings': return <SettingsCenter />;
    }
  };

  return <div className="app">
    <aside className="sidebar">
      <div className="brand"><span>REsimpli</span>AUTONOMOUS SYSTEM MANAGER</div>
      {SECTIONS.map(([id, label]) => (
        <button key={id} className={`nav-item ${active === id ? 'active' : ''}`} onClick={() => setActive(id)}>{label}</button>
      ))}
    </aside>
    <main className="main">
      <div className="topbar">
        <div>
          <h1>{SECTIONS.find(([id]) => id === active)?.[1]}</h1>
          <p className="subtitle">Locally hosted · read-only by default · free open-source stack</p>
        </div>
        <div className="token-box">
          {status && <Badge kind={status.connection.status === 'OK' ? 'ok' : 'warn'}>{status.source} / {status.permission_level}</Badge>}
          <input type="password" placeholder="Dashboard token" value={token}
            onChange={(e) => { setTokenState(e.target.value); setToken(e.target.value); }} />
          <button className="btn ghost" onClick={refreshStatus}>Refresh</button>
        </div>
      </div>
      {error && <div className="banner">API: {error}</div>}
      {/* Remount pages when the token changes so their data loads use the new credentials. */}
      <div key={token}>{page()}</div>
    </main>
  </div>;
}
