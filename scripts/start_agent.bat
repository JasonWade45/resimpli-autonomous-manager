@echo off
setlocal
cd /d "%~dp0.."
set PYTHONUTF8=1
if exist ".venv\Scripts\python.exe" (
  set "PY=.venv\Scripts\python.exe"
) else (
  set "PY=python"
)
echo Starting REsimpli Autonomous System Manager at http://127.0.0.1:8765
"%PY%" -m uvicorn app.main:app --host 127.0.0.1 --port 8765
endlocal
