@echo off
REM ============================================================
REM  REsimpli Agent - expose the local dashboard to the internet
REM  using a FREE Cloudflare Quick Tunnel (no account required).
REM  WARNING: The URL changes every time this script is restarted.
REM           For a permanent URL use a named Cloudflare tunnel.
REM ============================================================
setlocal
cd /d "%~dp0.."

set PORT=8765

echo [1/3] Starting local dashboard on 127.0.0.1:%PORT% ...
start "REsimpli Backend" cmd /c ""%~dp0start_agent.bat""

echo [2/3] Waiting for the local dashboard to become healthy ...
:waitloop
curl -s http://127.0.0.1:%PORT%/api/v1/health >nul 2>&1
if %errorlevel%==0 goto ready
timeout /t 2 /nobreak >nul
goto waitloop
:ready

echo [3/3] Opening Cloudflare Quick Tunnel ...
echo.
echo   The public URL will be printed below (https://xxxx.trycloudflare.com).
echo   Open it, then paste your dashboard token when prompted.
echo   GET YOUR TOKEN FROM:  .env  ->  RESIMPLI_AGENT_DASHBOARD_TOKEN
echo.
where cloudflared >nul 2>&1
if %errorlevel%==0 (
  cloudflared tunnel --no-autoupdate --url http://127.0.0.1:%PORT%
) else (
  echo cloudflared.exe not found on PATH.
  echo Download it from: https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe
  echo Rename it to cloudflared.exe and place it in this scripts folder, then re-run.
  pause
)
endlocal
