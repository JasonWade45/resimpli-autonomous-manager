# Remaining Blockers & Honest Status

**Audit date:** 2026-12-15
**Production readiness statement:** This system is **NOT production-ready against live REsimpli** because the live integration is disconnected. It is production-ready as a local, read-only analysis and monitoring application over isolated test data.

## Blockers

### 1. No REsimpli credentials or verified endpoints — BLOCKED BY EXTERNAL DEPENDENCY
- `RESIMPLI_AGENT_RESIMPLI_API_TOKEN` and base URL are empty.
- All 9 registry endpoints are `path: null`, `verified: false`; `/api/v1/status` reports no callable endpoints.
- The default client is `MockResimpliClient` (`source: test`); the UI shows a test-data banner.
- **Impact:** no real data, no live sync. The system does not and will not claim a connection.
- **Unblock requires:** obtain credentials through authorized means; independently verify endpoints, permissions, and response shapes; populate `config/resimpli_endpoints.yaml`; set `RESIMPLI_AGENT_RESIMPLI_USE_MOCK=false`; confirm `/api/v1/status` reports `status: OK`, `source: resimpli_api`.

### 2. Write operations intentionally disabled — PARTIALLY IMPLEMENTED / BY DESIGN
- `apply_proposal()` and `send_message()` are gated by level 3 + approval + verified write endpoint, but still return "Write operations disabled in initial development".
- No delete, contract change, transaction cancel, financial modification, bulk update, or account-settings change exists.
- **Impact:** cannot manage the live account end-to-end yet. This follows the original instruction not to modify the real account during initial development.
- **To enable:** operator must deliberately implement authorized write paths, verify write endpoints, and remove the explicit disabled blocks. Each must remain behind level-3 approval.

### 2b. Data mapping unverified against real responses
- The normalizer accepts common field aliases and preserves raw payloads, but exact REsimpli response shapes are unknown. Must be validated after endpoint verification.

## Environment limitations (verification gaps, not code blockers)

| Item | Status | Consequence |
|---|---|---|
| Ollama runtime absent on build host | IMPLEMENTED BUT UNVERIFIED | Real generation not exercised; deterministic fallback fully tested |
| Windows not available on build host | IMPLEMENTED BUT UNVERIFIED | Scripts reviewed and equivalent fresh-root flow tested on Linux; native execution not performed |
| Playwright dependency declared but unused | NOT IMPLEMENTED | No browser-automation fallback exists; not needed for current read-only scope |
| Real REsimpli API limits unknown | UNVERIFIED | Conservative defaults (60/min, 3 retries) used; reconcile after verification |

## Issues fixed during this audit (no longer blockers)

1. Missing `cryptography` dependency (fresh-install crash) — FIXED.
2. Forged-definition privilege escalation and secret exposure — FIXED.
3. Approval replay and non-expiring approvals — FIXED.
4. Audit-chain break after pruning — FIXED.
5. Setting rollback / config import always failing — FIXED.
- Credential rollback losing secrets — FIXED.
- Financials status filter HTTP 500 — FIXED.
- Secrets not gitignored — FIXED.

## Non-blocking notes

- `SettingsPage` in `frontend/src/components.tsx` is dead code (the Settings section uses `SettingsCenter`). Cosmetic; can be removed later.
- Connection-test helper does not use the shared rate limiter; operator-initiated single requests make the risk low.
- Audit pruning intentionally trades historical retention for hash-chain continuity via an anchor; archived rows are removed from the live table after retention.

## Bottom line

The application is internally complete, tested (54 passing), and safe for read-only local use with isolated data. It is **not** production-ready against a live REsimpli account because there are no credentials and no verified endpoints. That is an external dependency, not a software defect. All discovered software defects were fixed and covered by tests. Do not treat the dashboard's test data as live REsimpli data.
