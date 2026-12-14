# Verified Feature Matrix

Audit date: 2026-12-15. Statuses reflect the code **after** audit fixes.

**Legend**
- **VERIFIED WORKING** — executed and observed to behave correctly in this environment.
- **IMPLEMENTED BUT UNVERIFIED** — real code exists but cannot be exercised here (no credentials/Ollama/Windows).
- **PARTIALLY IMPLEMENTED** — some paths real, some intentionally gated/disabled.
- **MOCK ONLY** — isolated test-data simulation, clearly labelled.
- **NOT IMPLEMENTED** — no code for the capability.
- **BLOCKED BY EXTERNAL DEPENDENCY** — requires something outside the project.

---

## Architecture & foundation

| Feature | Status | Evidence |
|---|---|---|
| Config management (YAML + .env + env overrides, pydantic SecretStr) | VERIFIED WORKING | `test_public_config_hides_secrets`; live `Settings.load` |
| SQLite + WAL + versioned migrations | VERIFIED WORKING | 19 tables, migrations `001`,`002`, idempotency test |
| Structured logging with secret redaction | VERIFIED WORKING | `test_nested_secrets_are_redacted`, `redact()` |
| Three permission levels | VERIFIED WORKING | `test_permission_levels`, `test_permission_decorator` |
| Approval queue (create/approve/reject/expiry/replay) | VERIFIED WORKING | `test_approval_lifecycle`, `test_approved_approval_expires`, `test_sensitive_approval_is_single_use` |
| Hash-chained audit log + verification | VERIFIED WORKING | `test_audit_tampering_is_detected`, `test_audit_chain_valid_after_prune` |
| AES-256-GCM secret vault, separate key | VERIFIED WORKING | `test_vault_uses_separate_key_and_no_plaintext` |
| Runtime composition root + restart recovery | VERIFIED WORKING | `get_runtime` singleton, scheduler client reset test |

## REsimpli integration

| Feature | Status | Evidence |
|---|---|---|
| Verified-endpoint registry (refuses unverified) | VERIFIED WORKING | `test_registry_refuses_unverified_endpoints` |
| Rate limiting (sliding window) + retries/backoff | VERIFIED WORKING | `RateLimiter` exercised: 3 calls at 2/min took 60 s |
| Real auth test, never claims success without response | VERIFIED WORKING | `client.auth_check()` returns BLOCKED with unverified registry |
| Token never logged | VERIFIED WORKING | `test_api_client_never_logs_token` |
| Defensive normalizer preserving raw payload | VERIFIED WORKING | `test_normalizer_preserves_payload_and_detects_missing_fields` |
| Isolated deterministic test client | MOCK ONLY | `source: test`; UI banner; never claims connection |
| Live REsimpli connection / sync | BLOCKED BY EXTERNAL DEPENDENCY | No credentials; all endpoint `path: null`, `verified: false` |

## Management modules

| Feature | Status | Evidence |
|---|---|---|
| Leads sync, quality score, duplicates, missing fields, follow-ups, status anomalies, drafts | VERIFIED WORKING | `test_lead_analysis`; findings titles asserted |
| Buyers sync, criteria/preferences, inactivity, property matching, offers | VERIFIED WORKING | `test_transaction_and_buyer_analysis` |
| Transactions sync, documents, deadlines, invalid dates, financial linkage | VERIFIED WORKING | `test_transaction_and_buyer_analysis` |
| Automations discovery, duplicates, conflicts, unwanted-message detection | VERIFIED WORKING | `test_automation_analysis_and_proposal_gate` |
| Automation proposals: validate → test → apply gate | PARTIALLY IMPLEMENTED | validation/dry-run real; apply always blocked ("disabled in initial development") |
| Marketing inspection, delivery issues, DNC review, duplicate outreach | VERIFIED WORKING | `test_marketing_and_financial_analysis` |
| Message sending | PARTIALLY IMPLEMENTED | `send_message` gated then returns "disabled" — no send path |
| Financial records, profitability, missing records | VERIFIED WORKING | `test_marketing_and_financial_analysis` |
| Reports (daily/weekly/monthly + 6 domain + health), persisted JSON | VERIFIED WORKING | `test_reports_generated`: 9 reports |

## Local AI

| Feature | Status | Evidence |
|---|---|---|
| Ollama client (`/api/tags`, `/api/generate`) | IMPLEMENTED BUT UNVERIFIED | No Ollama runtime on build host |
| Fact/recommendation separation | VERIFIED WORKING | `Finding.kind` enforced; `test_ai_recommendations_are_labelled_and_persisted` |
| Deterministic fallback when Ollama absent | VERIFIED WORKING | `test_graceful_degradation_without_ollama` |
| PII/secret sanitization of AI prompts | VERIFIED WORKING | `test_sanitize_removes_personal_and_secret_data` |

## Settings Center

| Feature | Status | Evidence |
|---|---|---|
| 12 categories + health overview | VERIFIED WORKING | `len(CATEGORIES) == 12`; live `/overview` HTTP 200 |
| Credential CRUD, rotation, enable/disable, masking | VERIFIED WORKING | `test_credential_encrypted_masked_and_audited` |
| Authorized reveal (level 3 + approval) | VERIFIED WORKING | API flow test returns secret once |
| Real Test Connection per provider; REsimpli registry-only | VERIFIED WORKING | `test_connection_test_requires_real_response`, `test_resimpli_connection_blocked_without_verified_endpoint` |
| Env-variable manager + validation + restart flags | VERIFIED WORKING | `test_env_variable_lifecycle_and_history` |
| Config history, rollback, import/export | VERIFIED WORKING | audit fix tests; `test_export_contains_no_secrets` |
| No plaintext secrets in DB/API/logs/export | VERIFIED WORKING | multiple assertions across tests |

## Dashboard (13 sections)

| Section | Status | Backend binding |
|---|---|---|
| Overview | VERIFIED WORKING | `/api/v1/dashboard/overview` |
| Leads / Buyers / Transactions / Marketing / Financials | VERIFIED WORKING | `/api/v1/{entity}` list + sync + analyze + findings + detail |
| Automations | VERIFIED WORKING | entity endpoints + `/proposals` + test/apply |
| Reports | VERIFIED WORKING | `/reports`, `/reports/{name}`, `/reports/generate/{name}` |
| AI Assistant | VERIFIED WORKING | `/ai/status`, `/ai/ask` |
| Approval Center | VERIFIED WORKING | `/approvals`, approve/reject |
| Activity Logs | VERIFIED WORKING | `/audit`, `/audit/verify` |
| System Health | VERIFIED WORKING | `/status` (jobs + endpoint registry) |
| Settings | VERIFIED WORKING | `/settings-center/*` (12 categories) |

Live check: all 13 sections rendered from a production build; each section calls a real endpoint with real DB data. Test data is distinguished by a UI banner and `source: test`.

## Automation & deployment

| Feature | Status | Evidence |
|---|---|---|
| 6 APScheduler jobs with status/failure tracking | VERIFIED WORKING | `test_scheduler_job_registration`, `test_job_bodies` |
| Safe stateless recovery after repeated failures | VERIFIED WORKING | `test_failure_tracking_and_safe_recovery` |
| Approval expiry job / daily report / backup | VERIFIED WORKING | `test_scheduler.py`, `_backup()` verified row survives |
| Windows venv setup + Task Scheduler install | IMPLEMENTED BUT UNVERIFIED | Scripts reviewed; cannot execute Windows here |
| One-click install / start / stop / health check scripts | IMPLEMENTED BUT UNVERIFIED | Added and syntax-reviewed |
| Auto-start on logon, background operation | IMPLEMENTED BUT UNVERIFIED | `install_windows.ps1` registers `AtLogOn` task |

## Not implemented / out of scope

| Feature | Status |
|---|---|
| Real automation publish / activation | NOT IMPLEMENTED (intentionally gated) |
| Real SMS/email sending | NOT IMPLEMENTED (intentionally gated) |
| Real record deletion / contract changes / financial modification | NOT IMPLEMENTED (intentionally gated) |
| Browser/Playwright fallback automation | NOT IMPLEMENTED (dependency declared, no code uses it) |
| Real REsimpli live sync | BLOCKED BY EXTERNAL DEPENDENCY |
