# Complete Windows Installation Guide (10/11)

Target directory: `C:\REsimpli-Agent`
All commands run in **PowerShell** unless a `.bat` file is named.

The system is free to operate: Python, FastAPI, SQLite, React/TypeScript, Vite, APScheduler, httpx, PyYAML, pytest, Ollama (optional) — all open source. REsimpli's existing subscription is the only assumed paid service.

## Option A — one-click install (recommended)

1. Copy the project folder to `C:\REsimpli-Agent`.
2. Open PowerShell in that folder and run:

```powershell
cd C:\REsimpli-Agent
powershell -ExecutionPolicy Bypass -File scripts\one_click_install.ps1
```

This runs, in order:
1. `setup_windows.ps1` — creates `.venv`, installs all `requirements.txt` dependencies (now including `cryptography`), builds the frontend with pnpm (or npm), copies `.env.example`/YAML templates if missing, initializes the database and runs all tests.
2. `init_db.py` — applies migrations `001_initial_schema` and `002_settings_center` (19 tables).
3. `install_windows.ps1` — registers a Windows Task Scheduler task named `REsimpli-Agent` triggered **AtLogOn**, with restart-on-failure and no execution time limit, and starts it.
4. `health_check.ps1` — verifies the API and reports source/permission/connection status.

Open **http://127.0.0.1:8765**. The dashboard token is in `.env` (`RESIMPLI_AGENT_DASHBOARD_TOKEN`); paste it in the top bar.

## Option B — step by step

```powershell
cd C:\REsimpli-Agent

# 1. Dependencies, config templates, frontend build, DB init, tests
powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1

# 2. Database only (optional; setup already ran it)
.venv\Scripts\python.exe scripts\init_db.py

# 3. Install background startup task and start the agent
powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1

# 4. Health check
powershell -ExecutionPolicy Bypass -File scripts\health_check.ps1
```

## Daily operation

| Action | Command |
|---|---|
| Start now | `scripts\start_agent.bat` (double-click) — or reboot/logon (task auto-starts) |
| Stop now | `scripts\stop_agent.bat` (double-click) |
| Health check | `powershell -ExecutionPolicy Bypass -File scripts\health_check.ps1` |
| View logs | `logs\agent.log` (rotating, 5 MB × 5) |
| Backup secret key | `powershell -File scripts\backup_secrets.ps1 "C:\SecureBackup\resimpli.key"` |

`install_windows.ps1` is idempotent (`Register-ScheduledTask -Force`) and can be re-run safely. `start_agent.bat` uses `.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8765`.

## Configuration before any live use

1. `.env` — set `RESIMPLI_AGENT_DASHBOARD_TOKEN` to a long random value (never commit it).
2. Keep `RESIMPLI_AGENT_RESIMPLI_USE_MOCK=true` until step 5.
3. Obtain REsimpli credentials through authorized means; enter them in the Settings Center UI (no `.env` editing needed for normal changes) or set env variables.
4. Independently verify real endpoints and response shapes; fill `config\resimpli_endpoints.yaml` with verified paths and `verified: true`.
5. Set `RESIMPLI_AGENT_RESIMPLI_USE_MOCK=false`, then confirm `/api/v1/status` reports `status: OK` and `source: resimpli_api`.

## Ollama (optional, free)

Install Ollama for Windows from its official site, run `ollama pull llama3.2`, and ensure `RESIMPLI_AGENT_OLLAMA_ENABLED=true`. The app works fully without it (deterministic fallback).

## Backup & recovery

- Database backup runs daily at 03:30 UTC via APScheduler (`backups\resimpli-agent-YYYYMMDD.db`) with `backup_retention_days` cleanup. Use online `sqlite3.Connection.backup`, safe while running.
- Secret key backup: `scripts\backup_secrets.ps1` copies `data\secrets.key` and applies a restrictive ACL. **Store the key separately from database backups** — both are needed to decrypt secrets.
- To restore: stop the agent, restore the `.db` and the matching `secrets.key`, then start again.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `ModuleNotFoundError: cryptography` | Re-run `pip install -r requirements.txt` in `.venv` (audit fix). |
| Health check cannot connect | Agent not running; run `start_agent.bat` or check Task Scheduler. |
| 401 on API | Wrong dashboard token; paste the `.env` token in the UI or pass `-Token`. |
| Dashboard shows test-data banner | Expected until a verified live connection is configured. |
| Port 8765 in use | Change `RESIMPLI_AGENT_PORT` and update `start_agent.bat` port argument. |
| `ExecutionPolicy` blocked | Use `-ExecutionPolicy Bypass` as shown (per-script, no system change). |

## Verification performed on the equivalent Linux flow

A clean temporary root created both migrations and 19 tables, generated a fresh secret key on demand, and passed all 54 tests. Windows-specific scripts were reviewed line by line but could not be executed on this Linux host.
