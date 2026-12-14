# Security Audit Report

**Audit date:** 2026-12-15
**Method:** Code review of every security-relevant module plus live reproduction of authorization, expiry, replay, redaction, and backup-recovery behavior.

## 1. Permission model

Three levels are enforced centrally in `PermissionGuard.require()`:
- **Level 1 — READ ONLY:** read, analyze, sync local copies, report.
- **Level 2 — CONTROLLED EXECUTION:** approved safe operations, non-protected settings.
- **Level 3 — SENSITIVE OPERATIONS:** automation changes, deletions, message sends, financial/contract changes, bulk updates, credential reveal/delete, config import/export rollback/restart, protected settings.

`SENSITIVE_ACTIONS` lists 18 gated actions. Every sensitive action requires (a) sufficient level, (b) an approval ID, and (c) that the approval matches action, resource type, and resource ID, is approved, unexpired, and unconsumed.

**Verified:**
- Unauthorized level escalation returns 403 (`test_permission_change_requires_approval`).
- Decorator form denies low-level callers (`test_permission_decorator`).
- Approval for one action cannot authorize another (`test_approval_lifecycle`).
- Approval expires (`test_approval_expiry`) — and now also expires after APPROVED (audit fix 3.4).
- Approval is single-use after authorization (audit fix 3.3) — replay blocked.

## 2. Critical vulnerabilities found and fixed

### 2.1 Client-controlled security flags (CRITICAL)
A caller could submit a fake `definition` to `/settings-center/env/{key}` marking a protected/secret setting as ordinary. Reproduced: level-2 escalation to level 3, and `dashboard_token` value exposed in `/env` and `/export`.
**Fixed:** server now ignores client security flags; known keys use authoritative definitions, custom variables forced non-secret/non-protected. Regression test confirms.

### 2.2 Missing encryption dependency (CRITICAL deployment)
`cryptography` was absent from `requirements.txt`; a clean install would fail when the vault was first used. **Fixed** by declaring `cryptography>=42.0,<50.0`.

### 2.3 Approval replay and non-expiring approvals (HIGH) — fixed (3.3, 3.4).

### 2.4 Audit-chain break on pruning (HIGH) — fixed (3.5).

## 3. Secret handling

| Control | Result |
|---|---|
| AES-256-GCM at rest; 256-bit key in `data/secrets.key`, separate from SQLite | VERIFIED |
| Key file created with owner-only permissions on Linux (`chmod 600`); best-effort ACL on Windows with documented manual hardening | VERIFIED / PARTIAL on Windows |
| No plaintext API key in SQLite | VERIFIED — ciphertext only; regression assertions |
| Masked values in API/UI (`sk-********************`) | VERIFIED |
| Reveal requires level 3 + approved approval; audit records "not logged" | VERIFIED |
| Redaction from logs (`RedactFilter`) and audit (`redact_data` recursive) | VERIFIED — nested secrets removed, safe values retained |
| Secrets excluded from export by default; warning included | VERIFIED |
| Token never logged by REsimpli client | VERIFIED (`test_api_client_never_logs_token`) |
| AI prompt sanitization of emails/phones/secrets | VERIFIED |
| `.gitignore` protecting `.env`, `*.key`, `*.db*` | ADDED during audit |

## 4. API authentication & CORS

- `/api/v1/health` is intentionally public (liveness probe).
- All other endpoints require `verify_auth`: if `dashboard_token` is configured, a Bearer token or `X-Dashboard-Token` must match; otherwise access is restricted to localhost (`127.0.0.1`, `::1`, `testclient`).
- CORS allows only the Vite dev origins `127.0.0.1:5173` / `localhost:5173`; the production dashboard is served from the same origin, so no broad CORS exposure.
- Test verified unauthenticated `/status` returns 401 and authenticated returns 200.

**Residual note:** if a deployer leaves `dashboard_token` empty and binds to a non-loopback interface, auth falls back to host-based restriction. The shipped config binds `127.0.0.1` only. This is documented in the installation guide.

## 5. Rate limiting

`RateLimiter` is a conservative sliding-window limiter used by the REsimpli API client. Verified: at 2 calls/min, the 3rd call waited ~60 seconds. Retry/backoff honors 429 and caps at configured retries. The live REsimpli path never issues calls because the registry refuses unverified endpoints.

**Gap:** the Settings Center connection-test helper uses its own bounded timeout but not the shared rate limiter. Connection tests are operator-initiated single requests, so risk is low; noted as optional hardening.

## 6. Audit integrity & backup

- Hash chain: SHA-256 over canonicalized records with `previous_checksum`; verified tamper detection at the exact altered index.
- Pruning now preserves verifiability via a chain anchor stored outside the audited table (audit fix 3.5).
- Online SQLite backup (`sqlite3.Connection.backup`) verified to preserve rows and produce a valid file with retention cleanup.
- Secret-key backup scripts provided for Linux (`backup_secrets.sh`) and Windows (`backup_secrets.ps1`) with ACL hardening.
- Recovery: database persists across reopen (`test_data_survives_reopen`); scheduler safely resets only stateless client state (never CRM records).

## 7. Confirmation: no real CRM operation without authorization

Traced all write/sensitive methods:
- Automation publish, message send, record delete, contract/transaction/financial changes, bulk updates, account settings, credential reveal/delete, config import/rollback/restart, permission-level change.
- Each calls `PermissionGuard.require()` with the appropriate level and sensitive action.
- Even after full level-3 approval, `apply_proposal` and `send_message` still require a **verified write endpoint** from the registry and then return "disabled in initial development" — so no real REsimpli mutation is possible in the current build.
- The registry has `automation_write` and `message_send` with `path: null`, `verified: false`; the client and connection tester refuse them.

**Conclusion:** the application cannot modify the live REsimpli account. No SMS/email can be sent. No real automation can be activated. This holds even if credentials are later supplied, until endpoints are independently verified and the explicit write-disabled blocks are deliberately removed by the operator.

## 8. Security posture summary

| Domain | Rating after fixes | Notes |
|---|---|---|
| Secrets at rest & in transit to UI | Strong | AES-GCM, masking, redaction, no plaintext export |
| Authorization / approvals | Strong | Central gate, single-use, expiring, resource-bound |
| Audit integrity | Strong | Hash chain + verified pruning |
| Authentication | Adequate for local tool | Token optional; loopback-only default |
| Rate limiting | Adequate for read-only | Shared limiter; connection-test gap noted |
| Live write safety | Strong | Disabled by design + registry gate |
| Deployment secret hygiene | Strong after audit | `.gitignore` + key backup scripts |
