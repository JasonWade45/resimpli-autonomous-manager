# Installation

## Target platform

Windows 10/11 at `C:\REsimpli-Agent`. The source tree is platform-neutral; copy this directory there. This build was developed in a Linux sandbox, so the Windows scripts are delivered but have not been executed on Windows.

## Windows — one-time setup

1. Copy the project to `C:\REsimpli-Agent`.
2. Open PowerShell in that directory and run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
```

This creates `.venv`, installs `requirements.txt`, builds the frontend, copies the three config templates, and runs the test suite.

3. Edit the created files:
   - `.env` — dashboard token, permission level, and (only when verified) REsimpli base URL/token.
   - `config/settings.yaml` — intervals and AI settings.
   - `config/resimpli_endpoints.yaml` — **leave all paths null** until endpoints are verified.

4. Start as a background service at logon:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1
```

The task restarts up to three times on failure and runs without an execution time limit. Nothing is sent to any external paid service.

Manual start/stop: `scripts\start_agent.bat` / `scripts\stop_agent.bat`.

## Configuration reference

| Setting | Default | Meaning |
|---|---|---|
| `RESIMPLI_AGENT_DEFAULT_PERMISSION_LEVEL` | `1` | 1 read only, 2 controlled execution, 3 sensitive |
| `RESIMPLI_AGENT_DASHBOARD_TOKEN` | empty | When empty, only localhost may access the API |
| `RESIMPLI_AGENT_RESIMPLI_USE_MOCK` | `true` | Use isolated test data; set false only after verification |
| `RESIMPLI_AGENT_RESIMPLI_API_BASE_URL` | empty | Verified REsimpli API base URL |
| `RESIMPLI_AGENT_RESIMPLI_API_TOKEN` | empty | Credential; never logged or returned by the API |
| `RESIMPLI_AGENT_SYNC_INTERVAL_MINUTES` | `15` | Conservative sync interval |
| `RESIMPLI_AGENT_RATE_LIMIT_PER_MINUTE` | `60` | Outbound API request ceiling |

Configuration precedence: built-in defaults → `config/settings.yaml` → `.env` → `RESIMPLI_AGENT_*` environment variables.

## Verification checklist

- `python -m pytest` → all tests pass.
- Open `http://127.0.0.1:8765/api/v1/health` → `{"status":"ok"}`.
- Dashboard Overview shows `source: test` until live sync is enabled.
- `/api/v1/status` shows `endpoints.callable == []` until verification.
- `/api/v1/audit/verify` shows `valid: true`.

## Linux/macOS development

```bash
python3 -m pip install -r requirements.txt
cd frontend && pnpm install && pnpm build && cd ..
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

## Optional: Ollama

Install Ollama from its official free distribution and pull a model, e.g. `ollama pull llama3.2`. The engine detects it automatically at `http://127.0.0.1:11434`. If unavailable, all deterministic features continue to work and the dashboard shows `DETERMINISTIC FALLBACK`.
