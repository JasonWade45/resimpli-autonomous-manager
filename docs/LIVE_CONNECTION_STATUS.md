# LIVE Connection Status — Connected ✅

**Status verified 2026-12-14:** the system is connected to the REAL REsimpli account with a genuine authenticated API key. No mock data is used.

## Verified account

| Item | Value |
|---|---|
| Source | `resimpli_live` (not test) |
| Connection | `OK` — real `POST /getUserInfo` returned HTTP 200 |
| Account | William Chaisson |
| Email | will@greenseedtx.com |

## Verified live endpoints (all returned HTTP 200 with real data)

| Endpoint (POST) | Maps to | Records |
|---|---|---|
| `/getUserInfo` | auth check | account identity |
| `/getPipelineList` | status titles | 18 statuses |
| `/lead/list` | Leads | **3,118** |
| `/buyer/list` | Buyers | **2,286** |
| `/marketingCampaignList` | Campaigns | 3 |
| `/accountTagList` | Financial records (Chart of Accounts) | 105 |

Total findings generated from real data: **16,236** (missing contact info, missing follow-ups, duplicates, inactive buyers, DNC gaps). Analysis is idempotent — re-running does not duplicate findings.

## Honest limitations (verified from official docs)

- **Transactions: 0 records.** No transaction/deal/contract endpoint exists in the Open API. The module stays empty rather than showing fabricated deals.
- **Automations: 0 records.** No automation read/write endpoints exist in the API. The module cannot manage automations via this connection.
- **No SMS/email sending, no full record edits, no file upload, no webhook management** — these are not in the API. Write operations remain gated behind Level 3 + explicit approval and are disabled unless a verified write endpoint is added.
- **Permission level defaults to Level 1 (read-only).** The connection only syncs local copies and generates reports/findings.

## Secret handling

- The API key lives only in `.env` (`RESIMPLI_AGENT_RESIMPLI_API_TOKEN`), which is gitignored and excluded from all Git commits.
- It is sent raw in the `Authorization` header per the official API requirement (no `Bearer` prefix).
- It never appears in logs, error messages, API responses, or the frontend.
- Verified: `git diff` staged changes contained no key material.

## How to re-sync

From the dashboard, click **Sync now** on each section, or call the API with your dashboard token:

```
POST /api/v1/leads/sync
POST /api/v1/buyers/sync
POST /api/v1/marketing/sync
POST /api/v1/financial/sync
```

The background scheduler also runs sync jobs automatically (default every 15 minutes).
