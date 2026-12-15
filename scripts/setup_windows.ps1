# One-time setup on Windows 10/11. Run from C:\REsimpli-Agent:
#   powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path '.venv\Scripts\python.exe')) {
  Write-Host 'Creating virtual environment...'
  py -3 -m venv .venv
}
$py = '.venv\Scripts\python.exe'
& $py -m pip install --upgrade pip
& $py -m pip install -r requirements.txt

if (-not (Test-Path 'frontend\dist\index.html')) {
  if (Test-Path 'frontend\package.json') {
    Push-Location frontend
    # Prefer pnpm when available (matches pnpm-lock.yaml); fall back to npm.
    if (Get-Command pnpm -ErrorAction SilentlyContinue) {
      pnpm install
      pnpm build
    } else {
      npm install
      npm run build
    }
    Pop-Location
  }
} else {
  Write-Host 'Prebuilt dashboard found (frontend\dist) - skipping Node.js build.'
}

foreach ($pair in @(
  @('config\settings.example.yaml', 'config\settings.yaml'),
  @('config\resimpli_endpoints.example.yaml', 'config\resimpli_endpoints.yaml'),
  @('.env.example', '.env')
)) {
  if (-not (Test-Path $pair[1])) { Copy-Item $pair[0] $pair[1] }
}

Write-Host 'Initializing database and applying migrations...'
& $py (Join-Path $root 'scripts\init_db.py')
if ($LASTEXITCODE -ne 0) { throw 'Database initialization failed' }

& $py -m pytest
Write-Host 'SETUP COMPLETE. Review .env and config files before starting the agent.'
