# Settings Center

A complete, UI-driven configuration and secrets manager. No `.env` editing or source changes are needed for normal configuration.

## Access

Open the dashboard → **Settings**. The page opens with a configuration-health overview and tabs for all 12 categories:

1. General Settings
2. API Keys & Secrets
3. REsimpli Configuration
4. AI Providers
5. Database Configuration
6. Integrations
7. Automation Settings
8. Background Jobs
9. Notifications
10. Security Settings
11. Advanced Environment Variables
12. System Configuration

An extra **Configuration History** tab provides version history and rollback.

## Health overview

The top of the page shows configured integrations, missing API keys, invalid credentials, disabled integrations, connection status, pending restart, configuration errors, and the current config version.

## Credentials

Each credential stores: provider, credential name, encrypted secret, optional base URL, optional organization ID, optional additional configuration (stored encrypted), enabled/disabled status, connection status, and last test timestamp.

Supported providers: REsimpli, Ollama, OpenAI, Anthropic, Google Gemini, Groq, DeepSeek, and Custom API. They are optional integrations — the system works with none of them configured, and no paid provider is required.

Actions: add, edit, rotate (edit with a new value), delete, enable/disable, test connection, and reveal.

## Security design

| Control | Implementation |
|---|---|
| Encryption at rest | AES-256-GCM authenticated encryption via `cryptography`. Nonce is random per value. |
| Key separation | 256-bit key stored in `data/secrets.key`, never in SQLite. Mode 0600 on POSIX; restricted ACL on Windows. |
| Masking | API responses return `sk-********************`; plaintext is never listed. |
| Reveal | Requires level 3 and an approved, unexpired, unconsumed approval. The reveal itself is audited without logging the value. |
| Logs/errors | Secret patterns are scrubbed from log output, audit records, and error messages. |
| Authorization | All endpoints require dashboard authentication. Writes require level 2; protected/security-critical changes, reveal, delete, import, rollback and restart require level 3 and approval. |
| Browser state | Only masked values are kept in frontend state. Revealed values are shown once and not persisted. |
| Backup | `scripts/backup_secrets.sh` / `scripts/backup_secrets.ps1` copy the key with restricted permissions. |

**Important:** losing `data/secrets.key` makes encrypted credentials unrecoverable. Back it up separately from the database.

## Test Connection

Every credential has a Test Connection button. It validates configuration, performs a **real** authenticated HTTP request, reports the actual HTTP status and a sanitized response excerpt, records the timestamp, and updates the credential status. A connection is never reported successful without a 2xx response.

REsimpli is special: only endpoints independently marked `verified: true` in `config/resimpli_endpoints.yaml` are used. If none is verified, the test returns `BLOCKED` and makes no request. No endpoint is guessed.

Custom providers require an explicit `test_path` in the additional configuration; nothing is assumed.

## Environment variables

The Advanced Environment Variables tab supports adding, editing and deleting supported custom variables. Each entry shows description, category, secret/non-secret classification, required status, whether a restart is required, and current (masked when secret) value. Values are encrypted at rest even when non-secret. Protected system variables, security-critical settings and database paths require level 3 plus approval and are flagged as protected in the UI.

## Validation, versioning and rollback

- Values are validated by type: string, integer with bounds, boolean, URL, email, and enumerated options.
- Every change increments a configuration version, writes a before/after record (masked for secrets) to `config_history`, and emits an audit entry.
- Each history row carries an encrypted rollback snapshot. Rollback requires level 3 and approval and marks the system restart-required.
- Runtime-safe settings apply immediately; others set the pending-restart flag and are applied at the next start.
- `Export Non-secret Configuration` omits all secret values. `Import Configuration` skips secrets and unsupported keys.

## API

Base path: `/api/v1/settings-center`

| Method | Path | Purpose |
|---|---|---|
| GET | `/categories`, `/overview`, `/catalog`, `/providers` | Read configuration metadata |
| GET/PUT | `/credentials`, `/credentials/{id}` | List, create, update |
| DELETE | `/credentials/{id}` | Delete (approval required) |
| POST | `/credentials/{id}/test`, `/credentials/{id}/reveal` | Real connection test / authorized reveal |
| GET/PUT/DELETE | `/env[/…]` | Environment variables |
| PUT/POST | `/settings/{key}`, `/settings/{key}/reset` | Change or reset a setting |
| GET/POST | `/history`, `/rollback/{version}` | Version history and rollback |
| GET/POST | `/export`, `/import` | Non-secret transfer |
| POST | `/restart` | Controlled restart request |

## Acceptance map

1. Open Settings from dashboard → yes (top-level nav).
2. Add an API key without a code editor → yes (Add credential form).
3. Save securely → AES-GCM ciphertext, separate key file.
4. Test the connection → real HTTP test with status reporting.
5. Change configuration values → catalog Save buttons.
6. Add supported environment variables → Advanced Environment Variables tab.
7. Enable/disable integrations → per-credential enabled flag.
8. See missing configurations → health overview and status badges.
9. Know when restart is required → per-setting badge and pending-restart card.
10. Manage the whole configuration from one place → 12 categories plus history tools.
