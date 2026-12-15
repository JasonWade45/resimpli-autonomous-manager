const BASE = '/api/v1';
const TOKEN_KEY = 'resimpli_token';

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) || '';
}

export function setToken(value: string): void {
  if (value) localStorage.setItem(TOKEN_KEY, value);
  else localStorage.removeItem(TOKEN_KEY);
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  const response = await fetch(BASE + path, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init.headers || {}),
    },
  });
  if (!response.ok) {
    const text = await response.text();
    throw new Error(`${response.status}: ${text.slice(0, 200)}`);
  }
  return response.json() as Promise<T>;
}

export const api = {
  health: () => request<{ status: string }>('/health'),
  status: () => request<any>('/status'),
  overview: () => request<any>('/dashboard/overview'),
  settings: () => request<Record<string, unknown>>('/settings'),
  list: (entity: string, q: string, status: string) =>
    request<{ items: Record<string, unknown>[]; total: number; source: string }>(
      `/${entity}?q=${encodeURIComponent(q)}&status=${encodeURIComponent(status)}&limit=200`,
    ),
  findings: (entity: string) => request<{ items: Record<string, unknown>[] }>(`/${entity}/findings`),
  sync: (entity: string) => request<Record<string, unknown>>(`/${entity}/sync`, { method: 'POST' }),
  analyze: (entity: string) => request<Record<string, unknown>>(`/${entity}/analyze`, { method: 'POST' }),
  approvals: () => request<{ items: Record<string, unknown>[] }>('/approvals'),
  createApproval: (payload: unknown) =>
    request<Record<string, unknown>>('/approvals', { method: 'POST', body: JSON.stringify(payload) }),
  decideApproval: (id: number, decision: 'approve' | 'reject', note: string) =>
    request<Record<string, unknown>>(`/approvals/${id}/${decision}`, {
      method: 'POST',
      body: JSON.stringify({ note, decided_by: 'dashboard' }),
    }),
  audit: () => request<{ items: Record<string, unknown>[] }>('/audit'),
  auditVerify: () => request<{ valid: boolean; checked_entries: number }>('/audit/verify'),
  aiStatus: () => request<Record<string, unknown>>('/ai/status'),
  ask: (question: string) =>
    request<{ source: string; label: string; answer: string }>('/ai/ask', {
      method: 'POST', body: JSON.stringify({ question }),
    }),
  reports: () => request<{ items: Record<string, unknown>[] }>('/reports'),
  report: (name: string) => request<any>(`/reports/${name}`),
  generateReport: (name: string) =>
    request<any>(`/reports/generate/${name}`, { method: 'POST' }),
  proposals: () => request<{ items: any[] }>('/proposals'),
  testProposal: (id: number) => request<any>(`/proposals/${id}/test`, { method: 'POST' }),
  applyProposal: (id: number, approvalId: number | null) =>
    request<any>(`/proposals/${id}/apply`, {
      method: 'POST', body: JSON.stringify({ approval_id: approvalId }),
    }),
  setPermission: (level: number, approvalId: number | null) =>
    request<any>('/settings/permission-level', {
      method: 'POST', body: JSON.stringify({ level, approval_id: approvalId }),
    }),
  automationStatus: () => request<any>('/automation/status'),
  automationNotifications: (limit = 50, status = '') =>
    request<{ items: any[] }>(`/automation/notifications?limit=${limit}${status ? `&status=${status}` : ''}`),
  automationSync: () => request<any>('/automation/sync', { method: 'POST' }),
  toggleJob: (name: string, enabled: boolean) =>
    request<any>(`/automation/jobs/${name}/toggle`, {
      method: 'POST', body: JSON.stringify({ enabled }),
    }),
  acknowledgeNotification: (id: number) =>
    request<any>(`/automation/notifications/${id}/acknowledge`, { method: 'POST' }),
  browserStatus: () => request<any>('/automation/browser/status'),
  browserDiscover: () => request<any>('/automation/browser/discover', { method: 'POST', body: JSON.stringify({}) }),
  browserRefresh: () => request<any>('/automation/browser/refresh', { method: 'POST', body: JSON.stringify({}) }),
};

export const settingsCenterApi = {
  categories: () => request<any>('/settings-center/categories'),
  overview: () => request<any>('/settings-center/overview'),
  catalog: () => request<any>('/settings-center/catalog'),
  providers: () => request<any>('/settings-center/providers'),
  setSetting: (key: string, value: any, approvalId: number | null, reason = '') =>
    request<any>(`/settings-center/settings/${key}`, {
      method: 'PUT', body: JSON.stringify({ value, approval_id: approvalId, reason }),
    }),
  resetSetting: (key: string, approvalId: number | null) =>
    request<any>(`/settings-center/settings/${key}/reset`, {
      method: 'POST', body: JSON.stringify({ approval_id: approvalId }),
    }),
  credentials: () => request<any>('/settings-center/credentials'),
  createCredential: (data: any, approvalId: number | null) =>
    request<any>('/settings-center/credentials', {
      method: 'POST', body: JSON.stringify({ ...data, approval_id: approvalId }),
    }),
  updateCredential: (id: number, data: any, approvalId: number | null) =>
    request<any>(`/settings-center/credentials/${id}`, {
      method: 'PATCH', body: JSON.stringify({ ...data, approval_id: approvalId }),
    }),
  deleteCredential: (id: number, approvalId: number | null) =>
    request<any>(`/settings-center/credentials/${id}`, {
      method: 'DELETE', body: JSON.stringify({ approval_id: approvalId }),
    }),
  testCredential: (id: number) =>
    request<any>(`/settings-center/credentials/${id}/test`, { method: 'POST' }),
  revealCredential: (id: number, approvalId: number | null) =>
    request<any>(`/settings-center/credentials/${id}/reveal`, {
      method: 'POST', body: JSON.stringify({ approval_id: approvalId }),
    }),
  env: () => request<any>('/settings-center/env'),
  setEnv: (key: string, value: string, approvalId: number | null) =>
    request<any>(`/settings-center/env/${key}`, {
      method: 'PUT', body: JSON.stringify({ value, approval_id: approvalId }),
    }),
  deleteEnv: (key: string, approvalId: number | null) =>
    request<any>(`/settings-center/env/${key}`, {
      method: 'DELETE', body: JSON.stringify({ approval_id: approvalId }),
    }),
  history: () => request<any>('/settings-center/history'),
  rollback: (version: number, approvalId: number | null) =>
    request<any>(`/settings-center/rollback/${version}`, {
      method: 'POST', body: JSON.stringify({ approval_id: approvalId }),
    }),
  exportConfig: () => request<any>('/settings-center/export'),
  importConfig: (payload: any, approvalId: number | null) =>
    request<any>('/settings-center/import', {
      method: 'POST', body: JSON.stringify({ ...payload, approval_id: approvalId }),
    }),
  requestRestart: (approvalId: number | null) =>
    request<any>('/settings-center/restart', {
      method: 'POST', body: JSON.stringify({ approval_id: approvalId }),
    }),
};
