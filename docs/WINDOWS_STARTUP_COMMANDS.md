# Windows Startup & Shutdown Commands (quick reference)

All paths assume `C:\REsimpli-Agent`. Run PowerShell commands from that directory.

## One-time install (does everything)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\one_click_install.ps1
```

## Setup only (dependencies + frontend + config + DB + tests)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
```

## Initialize / migrate database

```powershell
.venv\Scripts\python.exe scripts\init_db.py
```

Expected output: `Migration versions applied: 001_initial_schema, 002_settings_center` and `Tables present: 19`.

## Start the agent

```powershell
scripts\start_agent.bat
```

Or double-click `scripts\start_agent.bat` in Explorer. It launches `uvicorn app.main:app` bound to `127.0.0.1:8765`.

## Stop the agent

```powershell
scripts\stop_agent.bat
```

This stops the scheduled task and any process listening on port 8765.

## Configure automatic start on Windows logon

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1
```

Registers/re-registers task `REsimpli-Agent` with an `AtLogOn` trigger, restart-on-failure (3 attempts, 1-minute interval), and no execution time limit. Already-started task is launched immediately.

Inspect the task:

```powershell
Get-ScheduledTask -TaskName REsimpli-Agent | Format-List TaskName,State
Get-ScheduledTaskInfo -TaskName REsimpli-Agent
```

Remove it:

```powershell
Unregister-ScheduledTask -TaskName REsimpli-Agent -Confirm:$false
```

## Health check

```powershell
powershell -ExecutionPolicy Bypass -File scripts\health_check.ps1
# with token when configured:
powershell -ExecutionPolicy Bypass -File scripts\health_check.ps1 -Token "<dashboard-token>"
```

Expected: `Health: ok (v0.1.0)`, `Source: test`, `Connection: TEST_SOURCE`, and a note that test data is active.

## Run tests

```powershell
.venv\Scripts\python.exe -m pytest
```

Expected: `54 passed`.

## Backup the encryption key

```powershell
powershell -ExecutionPolicy Bypass -File scripts\backup_secrets.ps1 "C:\SecureBackup\resimpli.key"
```

## Manual API checks (PowerShell)

```powershell
Invoke-RestMethod http://127.0.0.1:8765/api/v1/health
$h = @{ Authorization = "Bearer <dashboard-token>" }
Invoke-RestMethod http://127.0.0.1:8765/api/v1/status -Headers $h
```

## Port / host override

Set `RESIMPLI_AGENT_PORT` in `.env` and change the `--port` argument in `scripts\start_agent.bat` to match. Keep the bind host at `127.0.0.1` unless you also configure the dashboard token.
