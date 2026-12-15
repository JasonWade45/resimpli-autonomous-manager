# Permanent public URL for the dashboard using a NAMED Cloudflare Tunnel.
# Unlike a Quick Tunnel (random URL every restart), a named tunnel keeps a
# stable hostname (e.g. agent.yourdomain.com) as long as cloudflared runs.
#
# Prerequisites (one-time):
#   1. A Cloudflare account and a domain managed by Cloudflare.
#   2. cloudflared installed and on PATH:
#      winget install --id Cloudflare.cloudflared
#   3. You are logged in:  cloudflared tunnel login
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\setup_permanent_tunnel.ps1 `
#     -TunnelName resimpli-agent -Hostname agent.yourdomain.com
#
# The script creates/reuses the tunnel, writes config.yml, routes DNS, and
# installs the tunnel as a Windows service so it restarts on boot.

param(
  [Parameter(Mandatory=$true)][string]$TunnelName,
  [Parameter(Mandatory=$true)][string]$Hostname,
  [int]$Port = 8765,
  [string]$Cloudflared = 'cloudflared'
)

$ErrorActionPreference = 'Stop'

function Require-Command($name) {
  if (-not (Get-Command $name -ErrorAction SilentlyContinue)) {
    throw "$name was not found on PATH. Install it first: winget install --id Cloudflare.cloudflared"
  }
}

Require-Command $Cloudflared

# 1. Ensure the tunnel exists (create is idempotent-safe: we check the list first).
Write-Host "[1/4] Checking for tunnel '$TunnelName'..."
$listJson = & $Cloudflared tunnel list --output json 2>$null | Out-String
$exists = $false
try {
  $tunnels = $listJson | ConvertFrom-Json
  $exists = @($tunnels | Where-Object { $_.name -eq $TunnelName }).Count -gt 0
} catch { $exists = $false }

if (-not $exists) {
  Write-Host "      Creating tunnel '$TunnelName'..."
  & $Cloudflared tunnel create $TunnelName
  if ($LASTEXITCODE -ne 0) { throw "Failed to create tunnel '$TunnelName'." }
} else {
  Write-Host "      Tunnel already exists; reusing it."
}

# 2. Locate the tunnel credentials JSON written by cloudflared.
$credDir = Join-Path $env:USERPROFILE '.cloudflared'
$tunnelId = (& $Cloudflared tunnel list --output json | ConvertFrom-Json |
  Where-Object { $_.name -eq $TunnelName } | Select-Object -First 1).id
if (-not $tunnelId) { throw "Could not resolve tunnel id for '$TunnelName'." }
$credFile = Join-Path $credDir "$tunnelId.json"
if (-not (Test-Path $credFile)) { throw "Tunnel credentials not found: $credFile" }

# 3. Write config.yml mapping the hostname to the local dashboard.
Write-Host "[2/4] Writing config.yml..."
$configPath = Join-Path $credDir 'config.yml'
$config = @"
tunnel: $tunnelId
credentials-file: $credFile

ingress:
  - hostname: $Hostname
    service: http://127.0.0.1:$Port
  - service: http_status:404
"@
Set-Content -Path $configPath -Value $config -Encoding UTF8
Write-Host "      Config written to $configPath"

# 4. Route DNS (CNAME) for the hostname to the tunnel.
Write-Host "[3/4] Routing DNS for $Hostname..."
& $Cloudflared tunnel route dns $TunnelName $Hostname
if ($LASTEXITCODE -ne 0) { throw "DNS routing failed. Check the domain is on Cloudflare and you ran 'cloudflared tunnel login'." }

# 5. Install as a Windows service so it starts at boot and restarts on failure.
Write-Host "[4/4] Installing cloudflared as a Windows service..."
& $Cloudflared service install
if ($LASTEXITCODE -ne 0) {
  Write-Host "      Service install requires an elevated PowerShell. Run this script as Administrator, or start manually:"
  Write-Host "      cloudflared --config `"$configPath`" tunnel run $TunnelName"
} else {
  Write-Host "      Service installed. Start it with:  Start-Service cloudflared"
}

Write-Host ""
Write-Host "PERMANENT URL: https://$Hostname"
Write-Host "Make sure the dashboard token is set in .env (RESIMPLI_AGENT_DASHBOARD_TOKEN) so the public URL stays protected."
