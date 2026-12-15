# Phase 2 — Autonomous Operations

This document covers the automation layer added on top of the verified
read-only REsimpli connection. The system remains **read-only by default**
(Level 1); automation only touches the local copy and never writes to REsimpli.

## What runs automatically

| Job | Trigger | Purpose |
|---|---|---|
| `sync_all` | every `sync_interval_minutes` (default 15) | Pull leads/buyers/campaigns/financials into the local DB |
| `health_check` | every 5 min | DB, audit chain, connection, freshness SLA |
| `approval_expiry` | every 5 min | Expire stale approvals |
| `daily_report` | daily at `daily_report_hour` | Persist daily report |
| `weekly_report` | Sundays | Persist weekly report |
| `monthly_report` | 1st of month | Persist monthly report |
| `audit_prune` | 03:00 | Retention pruning |
| `database_backup` | 03:30 | SQLite backup + retention |

## Incremental sync

Each entity stores a SHA-256 **fingerprint** of its normalized dataset in
`sync_state`. When the fingerprint is unchanged, the scheduler skips both the
row upserts and re-analysis. This keeps the 16k+ findings from being rewritten
every cycle. The live API has no server-side `since` filter, so the fetch is
still full; the skip happens locally.

Entities the verified API cannot source (`transactions`, `automations`) are
reported as `UNSUPPORTED` — not `FAILED` — and do not raise alerts.

## Data freshness SLA

`data_freshness_max_minutes` (default 60) marks the system degraded when a
supported dataset has no successful sync within the window. Unsupported
entities are never counted as stale.

## Optional outbound webhook alerts

Off by default. Set both env vars to enable:

```
RESIMPLI_AGENT_ALERT_WEBHOOK_URL=https://hooks.example.com/...
RESIMPLI_AGENT_ALERT_WEBHOOK_KEY=shared-secret   # optional HMAC key
```

Alerts are POSTed as JSON with an `X-REsimpli-Signature` HMAC-SHA256 header.
Delivery is best-effort and fail-safe; failures are logged to
`report_deliveries` and never interrupt the loop. No secret is stored in the
database or source.

## API surface

All under `/api/v1/automation` (auth required):

- `GET /status` — jobs, sync_state, notification counts, policy
- `GET /notifications?status=new` — in-app alerts
- `POST /notifications/{id}/acknowledge`
- `POST /sync` — run one read-only sync cycle now
- `POST /jobs/{name}/toggle` — enable/disable a job (requires Level 2)

## Permanent URL (Cloudflare named tunnel)

A Quick Tunnel (`start_online.bat`) gives a random URL each restart. For a
stable hostname use a named tunnel:

```powershell
cloudflared tunnel login
powershell -ExecutionPolicy Bypass -File scripts\setup_permanent_tunnel.ps1 `
  -TunnelName resimpli-agent -Hostname agent.yourdomain.com
```

Then install autostart (backend + tunnel) with:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_autostart.ps1 -WithTunnel -TunnelName resimpli-agent
```

Keep `RESIMPLI_AGENT_DASHBOARD_TOKEN` set in `.env` so the public hostname
stays protected.
