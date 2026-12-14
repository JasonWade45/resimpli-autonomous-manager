# REsimpli Integration Readiness Report

**Audit date:** 2026-12-15
**Mode:** READ-ONLY. No live connection attempted. No endpoints invented. No authentication bypass attempted.

## 1. Purpose and principle

The integration is designed so it **cannot** claim a connection or call an endpoint that has not been independently verified. The endpoint registry template (`config/resimpli_endpoints.example.yaml`) has every `path: null` and `verified: false` by design. `EndpointRegistry.get()` raises `EndpointNotVerified` for any missing or unverified endpoint; both the API client and the connection tester honor that.

## 2. Authentication requirements

- The client reads `RESIMPLI_AGENT_RESIMPLI_API_TOKEN` (or the Settings Center credential) and sends `Authorization: Bearer <token>` with `Accept: application/json`.
- A base URL must be configured (`RESIMPLI_AGENT_RESIMPLI_API_BASE_URL`).
- `auth_check()` calls the registry entry `auth_check` (intended to be a verified profile/me endpoint). With the shipped template it returns `BLOCKED` with "UNVERIFIED" — never a fabricated success.
- No credential is logged; `describe()` reports only whether a token is configured, never its value.

## 3. Supported operations (implementation level)

| Operation | Method in code | Registry entry | Current state |
|---|---|---|---|
| Authenticate / health | `ResimpliAPIClient.auth_check()` | `auth_check` | Implemented; BLOCKED until verified |
| List records (all 6 entities) | `list_records()` with pagination | `leads`, `buyers`, `transactions`, `automations`, `marketing_campaigns`, `financial_records` | Implemented; refuses unverified |
| Automation write / publish | `AutomationsModule.apply_proposal()` | `automation_write` | Gated + disabled; endpoint unverified |
| Message send | `MarketingModule.send_message()` | `message_send` | Gated + disabled; endpoint unverified |
| Delete / bulk update / financial change | — | — | Not implemented by design |

## 4. Missing credentials

- `RESIMPLI_AGENT_RESIMPLI_API_TOKEN` — empty.
- `RESIMPLI_AGENT_RESIMPLI_API_BASE_URL` — empty.
- Settings Center overview reports `missing_api_keys: ["resimpli"]`.
- Integration stays on `MockResimpliClient` (`resimpli_use_mock: true`), `source: test`.

## 5. Verified endpoints

**None.** The registry reports 9 entries, all `callable: false`. Live check via `/api/v1/status` confirmed no callable endpoints.

## 6. Unverified endpoints

`auth_check`, `leads`, `buyers`, `transactions`, `automations`, `marketing_campaigns`, `financial_records`, `automation_write`, `message_send` — all `path: null`, `verified: false`.

## 7. Data mapping

`normalizer.py` maps six entity types defensively:
- Alternative key names are accepted (e.g., `full_name`/`name`/`display_name`; `email`/`email_address`; `phone`/`mobile`; `zip`/`postal_code`).
- Lists (`tags`, `parties`, `actions`, `conditions`, `expenses`, `missing_documents`) are parsed from JSON strings when needed.
- Floats/ints are coerced safely with fallbacks.
- The **untouched source payload is always preserved** in `payload_json`; normalization never destroys verified data.
- Records without a stable external ID are skipped with a warning and counted as an error.
- Remaining limitation: exact REsimpli response shapes are unknown; the mapping tolerates common variants but must be re-checked after real endpoint verification.

## 8. Pagination

`list_records()` uses registry-provided `page_param`, `size_param`, `size` (defaults `page`, `limit`, 100), and optional `since_param`. It accepts list payloads, `records_key` payloads, or any dict list value. A **hard cap of 10 pages** prevents aggressive polling. Termination occurs when a batch is smaller than the page size.

## 9. Rate limits

Conservative sliding window (`rate_limit_per_minute`, default 60) plus retry/backoff with 429 handling and a cap of `max_retries` (default 3). Verified live: at 2/min the third call waited ~60 s. REsimpli's real documented limits are unknown; the conservative default must be reconciled after verification.

## 10. Error handling

- `EndpointNotVerified` fails fast before any network call.
- HTTP 429 → retry with backoff; 4xx (except 429) → no retry; 5xx/network → bounded retry.
- `auth_check()` returns structured status `OK`/`FAILED`/`BLOCKED` with a reason type, never a success without a real response.
- Sync failures are recorded in `sync_history` and `system_events`; the health monitor surfaces them.

## 11. Readiness conclusion

| Criterion | Status |
|---|---|
| Code capable of verified read-only API operation | IMPLEMENTED BUT UNVERIFIED |
| Credentials present | NO |
| Verified endpoints configured | NO |
| Data mapping validated against real responses | NO |
| Live connection | NOT ESTABLISHED |
| Bypass of auth/restrictions | NONE ATTEMPTED, NONE POSSIBLE without config |

**Overall: BLOCKED BY EXTERNAL DEPENDENCY.** To proceed, an operator must obtain credentials through authorized means, independently verify real endpoints and response shapes, populate `config/resimpli_endpoints.yaml` with verified paths, set `verified: true`, and set `RESIMPLI_AGENT_RESIMPLI_USE_MOCK=false`. Until `/api/v1/status` reports `status: OK` and `source: resimpli_api`, all displayed data remains isolated test data.
