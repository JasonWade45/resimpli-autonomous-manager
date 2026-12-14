-- Phase 1 automation: incremental sync state, in-app alerts and report delivery log.
-- No external messages are sent from these tables (the verified API has no send endpoint).

CREATE TABLE IF NOT EXISTS sync_state (
    entity TEXT PRIMARY KEY,
    fingerprint TEXT,
    last_success_at TEXT,
    last_change_at TEXT,
    unchanged_runs INTEGER NOT NULL DEFAULT 0,
    last_fetched INTEGER NOT NULL DEFAULT 0,
    last_written INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS automation_notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL DEFAULT (datetime('now')),
    level TEXT NOT NULL,
    category TEXT NOT NULL,
    title TEXT NOT NULL,
    detail TEXT,
    status TEXT NOT NULL DEFAULT 'new',
    dedupe_key TEXT,
    details_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_notifications_ts ON automation_notifications(ts);
CREATE INDEX IF NOT EXISTS idx_notifications_status ON automation_notifications(status);

CREATE TABLE IF NOT EXISTS report_deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_name TEXT NOT NULL,
    delivered_at TEXT NOT NULL DEFAULT (datetime('now')),
    destination TEXT NOT NULL DEFAULT 'local',
    status TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_report_deliveries_name ON report_deliveries(report_name, delivered_at);
