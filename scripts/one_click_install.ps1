# Complete one-click installation on Windows 10/11.
# From C:\REsimpli-Agent run:
#   powershell -ExecutionPolicy Bypass -File scripts\one_click_install.ps1
# This performs setup (venv, dependencies, frontend build, config templates,
# database migrations and tests) and then registers the background task.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host '=== Step 1/3: setup (dependencies, frontend, config, DB, tests) ==='
& powershell -ExecutionPolicy Bypass -File (Join-Path $root 'scripts\setup_windows.ps1')
if ($LASTEXITCODE -ne 0) { throw 'setup_windows.ps1 failed' }

Write-Host '=== Step 2/3: initialize database ==='
$py = Join-Path $root '.venv\Scripts\python.exe'
& $py (Join-Path $root 'scripts\init_db.py')
if ($LASTEXITCODE -ne 0) { throw 'init_db.py failed' }

Write-Host '=== Step 3/3: register Windows startup task ==='
& powershell -ExecutionPolicy Bypass -File (Join-Path $root 'scripts\install_windows.ps1')
if ($LASTEXITCODE -ne 0) { throw 'install_windows.ps1 failed' }

Write-Host '=== Health check ==='
& powershell -ExecutionPolicy Bypass -File (Join-Path $root 'scripts\health_check.ps1')
Write-Host 'INSTALL COMPLETE. Dashboard: http://127.0.0.1:8765'
