export type Overview = {
  connection: { connected: boolean; status: string; reason?: string };
  source: string;
  counts: Record<string, number>;
  leads_by_status: { status: string; n: number }[];
  recent_findings: Record<string, unknown>[];
  recent_syncs: Record<string, unknown>[];
  recent_events: Record<string, unknown>[];
  pending_approvals: Record<string, unknown>[];
  health: Health;
};

export type Health = {
  healthy: boolean;
  database: { ok: boolean; error?: string | null };
  audit_chain: { ok: boolean; broken_at?: number | null };
  connection: { connected: boolean; status: string };
  failed_jobs: Record<string, unknown>[];
  recent_sync_failures: Record<string, unknown>[];
  pending_approvals: number;
  issues: string[];
};

export type Status = {
  connection: { connected: boolean; status: string; reason?: string };
  source: string;
  permission_level: string;
  counts: Record<string, number>;
  pending_approvals: number;
  jobs: Record<string, unknown>[];
  ai: { available: boolean; model: string | null; reason: string };
  endpoints: Record<string, { verified: boolean; callable: boolean; notes: string }>;
  settings: Record<string, unknown>;
};

export type Settings = Record<string, unknown>;
