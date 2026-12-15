# REsimpli Autonomous System Manager

A locally hosted, free, read-only-by-default management system for an existing REsimpli account.

> **Current status:** Phases 1–9 plus three autonomous-operations phases implemented and audited. **73 automated tests pass.** The REsimpli account is **connected live** through the verified Open API v6 endpoints (3,125 leads · 2,286 buyers · 3 campaigns · 105 financial records). Default permission remains **Level 1 — Read Only**. The API has no endpoints for Transactions or Automations; a strictly read-only browser capture layer (Phase 3, off by default) fills that gap. Ollama is optional and the system runs fully without it. See [Automation Phase 1/2/3](docs/AUTOMATION_PHASE3.md), [Live Connection Status](docs/LIVE_CONNECTION_STATUS.md) and [Remaining Blockers](docs/REMAINING_BLOCKERS.md).

## What is implemented

- **Settings Center**: 12-category UI for all configuration, AES-256-GCM credential vault with a separate key file, masked secrets with authorized reveal, real Test Connection, environment-variable manager, validation, version history, rollback, import/export and restart flags. No `.env` editing needed for normal changes.
- **14 architecture components**: core runtime, REsimpli integration, local AI, automation engine, security layer, six management modules, health monitor, scheduler, audit log, and web dashboard.
- **SQLite database** with versioned migration, 14 tables, WAL journaling, preserved source payloads, and repeatable migrations.
- **Three permission levels** with approval queue, tamper-evident audit chain, before/after records, rate limiting, retry limits, and secret redaction.
- **Six management modules** with sync, deterministic analysis, duplicate detection, follow-up detection, conflict detection, property matching, deadline tracking, profitability calculation, and reports.
- **Automation safety**: proposals are validated and dry-run tested; activation is blocked unless level 3 *and* an approved, unexpired, unconsumed approval *and* a verified write endpoint exist. No real automation is changed.
- **Local AI** via Ollama HTTP API — strictly additive recommendations, labelled `ollama`, never replacing verified facts. Deterministic fallback always available.
- **React + TypeScript dashboard** with 13 sections, live API-backed data, search/filter, record detail views, approvals, audit, and job status.
- **APScheduler** background jobs: sync, health check, approval expiry, daily report, audit prune, and daily database backup with retention.
- **Windows deployment** via built-in Task Scheduler (no paid service manager).

## Zero-cost stack

Python, FastAPI, SQLite, React/TypeScript, Vite, Playwright, APScheduler, Ollama, PyYAML, httpx, pytest — all free/open-source. REsimpli's existing subscription is the only assumed paid service. No paid API, hosting, or subscription is introduced.

## Quick start

Windows (target platform):

```powershell
cd C:\REsimpli-Agent
powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1
```

Then open <http://127.0.0.1:8765> and set the dashboard token from `.env` in the top bar.

Linux/macOS development:

```bash
cd REsimpli-Agent
python3 -m pip install -r requirements.txt
(cd frontend && pnpm install && pnpm build)
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

Run tests: `python3 -m pytest` (52 tests).

## Before a live connection

1. Obtain a REsimpli API token/credentials through authorized means.
2. Verify real endpoints, permissions, and response structures. Do not guess them.
3. Fill `config/resimpli_endpoints.yaml` with the verified paths and set `verified: true`.
4. Set `RESIMPLI_AGENT_RESIMPLI_USE_MOCK=false` and the base URL/token in `.env`.
5. Confirm `/api/v1/status` reports `status: OK` and `source: resimpli_api` before trusting live data.

## Independent audit (2026-12-15)

Eight audit deliverables document verified reality after independent inspection, defect reproduction, and fixes:

1. [Independent Technical Audit](docs/INDEPENDENT_AUDIT.md) — method, 9 defects found/fixed, claim-by-claim verification.
2. [Verified Feature Matrix](docs/VERIFIED_FEATURE_MATRIX.md) — status of every feature.
3. [Test Execution Report](docs/TEST_EXECUTION_REPORT.md) — 54 tests, per-file coverage, mock usage, gaps.
4. [Security Audit Report](docs/SECURITY_AUDIT_REPORT.md) — permissions, approvals, secrets, auth, rate limits.
5. [REsimpli Integration Readiness](docs/RESIMPLI_INTEGRATION_READINESS.md) — read-only, no credentials/endpoints.
6. [Complete Windows Installation Guide](docs/WINDOWS_INSTALL_GUIDE.md).
7. [Windows Startup Commands](docs/WINDOWS_STARTUP_COMMANDS.md).
8. [Remaining Blockers](docs/REMAINING_BLOCKERS.md) — honest production-readiness statement.

Also see [Settings Center](docs/SETTINGS_CENTER.md), [Installation](docs/INSTALLATION.md), [User Guide](docs/USER_GUIDE.md), [Technical Docs](docs/TECHNICAL.md), [Phase Report](docs/PHASE_DELIVERY_REPORT.md), [Gap Report](docs/PHASE1_GAP_REPORT.md), and the autonomous-operations phases: [Phase 2](docs/AUTOMATION_PHASE2.md) and [Phase 3 — read-only browser capture](docs/AUTOMATION_PHASE3.md).
