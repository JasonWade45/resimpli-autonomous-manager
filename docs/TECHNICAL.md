# Technical Documentation

## Architecture

```
app/
  config.py            defaults -> YAML -> .env -> env overrides; SecretStr for credentials
  runtime.py           composition root (DB, audit, approvals, guard, shared client)
  database/            sqlite3 wrapper (WAL, thread-local connections), versioned SQL migrations
  security/            PermissionGuard, AuditLogger (SHA-256 hash chain), ApprovalQueue
  resimpli/            EndpointRegistry (refuses unverified), API client, test client, normalizer, factory
  ai/                  AIConfig, Finding contract, OllamaClient, AIEngine
  modules/             BaseModule + leads, buyers, transactions, automations, marketing, financials
  automation/          HealthMonitor, AgentScheduler (APScheduler)
  reports/             ReportGenerator
  api/                 FastAPI app, auth dependency, system/entity/operations routers
frontend/              Vite + React + TypeScript dashboard; production build served by FastAPI
```

## Database

14 tables created by `app/database/migrations/001_initial_schema.sql`:

`leads`, `buyers`, `transactions`, `automations`, `marketing_campaigns`, `financial_records`, `sync_history`, `audit_logs`, `approvals`, `background_jobs`, `system_events`, `ai_recommendations`, `application_settings`, `schema_migrations`.

Domain rows keep typed columns for querying plus `payload_json` with the untouched source payload. Migrations are idempotent; historical records are never overwritten by a migration. The scheduler creates a timestamped database backup daily and prunes backups older than the retention window.

## Integration contract

No endpoint, permission, or response shape is assumed. `config/resimpli_endpoints.yaml` starts with every path `null` and `verified: false`. `EndpointRegistry.get()` raises `EndpointNotVerified` unless `verified and path` are both set. `ResimpliAPIClient.auth_check()` returns `BLOCKED` until a real verified auth endpoint is configured — it never returns a false success. Pagination is driven by registry settings, capped at ten pages.

`MockResimpliClient` supplies deterministic isolated data with `source = "test"` for development and testing. The dashboard displays the source prominently.

Normalization tolerates alternative field names and preserves the original payload, so a verified response shape can be mapped without schema rewrites.

## Security model

| Level | Capability |
|---|---|
| 1 READ_ONLY | read, analyze, sync local copies, report, detect errors, recommend |
| 2 CONTROLLED_EXECUTION | explicitly authorized safe updates and drafts |
| 3 SENSITIVE_OPERATIONS | required for automation state changes, record deletion, messages, contracts, financial changes, bulk updates, settings changes |

`PermissionGuard.require()` centrally enforces the level. Sensitive actions additionally require an approval ID that resolves to an `APPROVED`, unexpired, unconsumed entry with matching action/resource. Consumed approvals cannot be replayed.

Audit entries form a SHA-256 chain: `checksum = sha256(previous_checksum || canonical(record))`. Secrets are redacted recursively by key name and value pattern before storage. Logging uses the same redaction filter.

The API requires a bearer token when configured; otherwise it only accepts localhost. Secrets are never returned by `/settings`, `/status`, or logs.

## AI engine

`OllamaClient` calls only a local Ollama runtime over HTTP. Availability is cached for 60 seconds. `AIEngine.enhance()` produces *additional* findings with `kind="recommendation"`, `source="ollama"`, and `category="ai_enhanced"`; verified `fact` findings are untouched. `AIEngine.answer()` falls back to deterministic local analysis with a clear label. Context sent to the model is sanitized (emails, phones, and secret patterns removed).

## Scheduler jobs

| Job | Trigger | Function |
|---|---|---|
| sync_all | configurable interval | sync + analyze all six modules |
| health_check | configurable interval | DB, audit chain, connection, failed jobs |
| approval_expiry | every 5 min | mark stale approvals EXPIRED |
| daily_report | daily at configured hour | generate daily report |
| audit_prune | daily 03:00 | prune audit logs past retention |
| database_backup | daily 03:30 | SQLite online backup + retention prune |

Jobs use `max_instances=1`, `coalesce=true`, and a misfire grace period. Failures update `background_jobs`, emit a system event, and after every third consecutive failure reset only the stateless integration client — no live records are touched.

## API surface

- `/api/v1/health` (public)
- `/api/v1/status`, `/settings`, `/dashboard/overview`
- `/api/v1/{leads,buyers,transactions,automations,marketing,financial}` — list/search, detail, `/sync`, `/analyze`, `/findings`
- `/api/v1/approvals`, `/approvals/{id}/approve|reject`
- `/api/v1/audit`, `/audit/verify`
- `/api/v1/ai/status`, `/ai/ask`
- `/api/v1/reports`, `/reports/{name}`, `/reports/generate/{name}`
- `/api/v1/proposals`, `/proposals/{id}/test|apply`

## Playwright policy

Playwright is installed as an allowed dependency but is not used by any execution path. Browser automation would only be introduced for a specific operation that cannot be performed through a verified API, and would be gated by the same permission and approval rules.

## Testing

`python -m pytest` → 54 tests covering foundation, integration, six modules, AI degradation, API, scheduler/recovery, security, frontend build, and the Settings Center (encryption at rest, masking, authorization, validation, history/rollback, real connection tests, no secret leakage). `pytest.ini` disables an incompatible third-party pytest plugin present in the development image.

## Settings Center

`app/config_service.py` is the single configuration service: a 12-category catalog with typed validation, effective-value resolution, audit + version history, rollback snapshots, non-secret export/import, restart flags, and a configuration-health overview. `app/security/secrets.py` provides AES-256-GCM encryption with a 256-bit key file stored outside SQLite. `app/integrations/providers.py` performs real connection tests; REsimpli tests only independently verified endpoints and returns `BLOCKED` otherwise. See [SETTINGS_CENTER.md](SETTINGS_CENTER.md).

## Known limitations

1. No verified REsimpli credentials or endpoints — no live data and no live writes.
2. Ollama runtime not installed in the build environment — AI features were tested with a simulated runtime and with the real fallback path.
3. Windows startup scripts are structurally complete but untested on Windows in this sandbox.
