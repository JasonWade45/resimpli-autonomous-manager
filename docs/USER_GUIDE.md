# User Guide

## First look

Open <http://127.0.0.1:8765>. If a dashboard token is configured in `.env`, paste it into the top-right field. The top bar shows the active source and permission level.

If the banner reads **ISOLATED TEST DATA**, you are looking at deterministic local test records — not a live REsimpli account. This is intentional until a verified connection exists.

## Sections

| Section | What it shows / does |
|---|---|
| Overview | Record counts, lead statuses, verified findings, recent syncs, health, pending approvals |
| Leads, Buyers, Transactions, Marketing, Financials | Searchable/filterable tables; **Sync now** pulls local copies; **Run analysis** refreshes findings; click a row for the full preserved payload |
| Automations | Discovered automations plus a second tab for proposed configurations |
| Reports | Generate and view daily, weekly, monthly, and per-domain reports from local data |
| AI Assistant | Ask a question; answers are labelled as AI-generated or deterministic local analysis |
| Approval Center | Request, approve, and reject level-3 operations; decisions are audited |
| Activity Logs | Tamper-evident audit trail with chain verification |
| System Health | Background job status and verified-endpoint registry |
| Settings | Public configuration and permission-level changes (requires level 3 + approval) |

## Recommended workflow

1. Start at **READ ONLY (level 1)**. Use module pages to sync and analyze; review findings on Overview.
2. Check **System Health** for failed jobs and unverified endpoints.
3. For any sensitive operation, create a request in **Approval Center**. Approve it only after inspecting the payload in **Activity Logs**.
4. Raise the permission level to 3 in **Settings** with the approval ID. Lower it again after the operation.
5. For automations: inspect findings, create a proposal through the API, run the dry-run test, then request apply. Publication still requires a verified write endpoint.

## Safety rules enforced by the system

- No SMS or email is ever sent automatically. `message.send` requires level 3 plus an explicit approval plus a verified endpoint.
- No automation is activated, edited, paused, or deleted without level 3, approval, and a verified write endpoint.
- No real CRM record is modified by the initial development build.
- Sensitive values are redacted from logs, audit records, and API responses.
- The audit chain detects tampering; re-run verification in Activity Logs after any manual database edit.
- Every outbound request respects a configurable rate limit and retry ceiling; no aggressive polling.

## Understanding findings

- **fact** (blue) — derived deterministically from synchronized local data.
- **recommendation** (amber) — a suggested action, from deterministic rules or labelled `ollama` when the local model produced it.

AI text is never presented as verified fact. When Ollama is down, recommendations from rules still work and AI-generated ones simply disappear.

## Reports

Reports are stored under `data/reports/` and in the local database. They contain only data that was synchronized and verified locally. A report generated while the source is `test` says so explicitly.
