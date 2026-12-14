# Connecting the Real REsimpli Account

All facts below were verified from REsimpli's **official** sources on 2026-12-14:
- `https://developer.resimpli.com` (Open API tester)
- Help center articles "Open API and Integrations" and "What's New in the Open API"

## Verified API facts

| Item | Verified value |
|---|---|
| Base URL | `https://api.resimpli.com/api/v6/openapi` |
| Authentication | Raw API key in `Authorization` header — **no `Bearer` prefix** (Bearer returns 401) |
| HTTP method | **Every endpoint is POST** |
| Rate limit | 500 requests/minute per key, across the whole API (429 when exceeded) |
| API key location | REsimpli → **Settings → API & Webhooks** (one key per account) |
| Endpoint count | 58 |
| Exact endpoint paths | Only in the auth-gated spec served at the base URL above — never guessed |

### What the API can and cannot do

**Can read:** leads, buyers, vendors, agents, contacts, call logs, transcripts, activity history, appointments, files/folders, accounting (Chart of Accounts, General Ledger), and reference data (pipelines, markets, campaigns, tags, users, companies).

**Can write (limited):** update status, add/remove tags, write activity notes, update custom-question answers, manage contacts on a lead. A status change **fires your automations** — check automations before bulk changes.

**Cannot do via API (verified):** automations (create/edit/list), send SMS or email, full record edits (address, target cities, assignment, tasks), dashboard KPIs, webhook management, file upload.

**Gotchas:** status IDs come from the pipelines response (no standalone status endpoint). The create-record campaign field is spelled `marketingCampignId` (missing the "a") in the real API.

## What I need from you (one item)

**Your REsimpli Open API key.** Get it from **Settings → API & Webhooks** in your REsimpli account. The system never guesses endpoints — once I have the key I can fetch the real OpenAPI spec and wire each verified endpoint into the registry.

Two ways to provide it:

1. **Recommended — Settings Center (encrypted, masked):** open the dashboard → **Settings → API Keys & Secrets** → add a credential for provider `REsimpli` with your key. It is encrypted at rest (AES-256-GCM), never shown in full, and never committed.
2. **Quick — `.env` (local only):** set
   ```
   RESIMPLI_AGENT_RESIMPLI_USE_MOCK=false
   RESIMPLI_AGENT_RESIMPLI_API_TOKEN=<your-key>
   ```
   `.env` is gitignored. Restart the backend after editing.

I will never print, log, or commit the key.

## What happens after the key is supplied

1. Fetch the authenticated OpenAPI spec from `https://api.resimpli.com/api/v6/openapi`.
2. Map each real endpoint (exact path + POST + request shape) into `config/resimpli_endpoints.yaml` and mark it `verified: true` only after a successful authenticated read test.
3. Keep default permission at **Level 1 / read-only**. All write operations stay gated behind Level 3 + explicit approval.
4. Since the API cannot send SMS/email or manage automations, those dashboard modules will keep showing their documented "not available via API" status rather than pretending to work.

## Safety guarantees (unchanged)

- No endpoint is called until independently verified and recorded.
- No live connection is claimed without a real successful authenticated call.
- No write, automation change, message send, or record deletion without explicit approval.
- Secrets stay masked, encrypted at rest, and out of logs and git.
