# Install the agent to start automatically at Windows logon and keep it alive.
# Uses built-in Windows Task Scheduler only — no third-party service manager.
#
# Usage (run in an elevated PowerShell for best results):
#   powershell -ExecutionPolicy Bypass -File scripts\install_autostart.ps1
#
# Optional: -WithTunnel to also autostart a named Cloudflare tunnel
#   powershell -ExecutionPolicy Bypass -File scripts\install_autostart.ps1 -WithTunnel -TunnelName resimpli-agent
#
# This script:
#   1. Registers a scheduled task for the backend (restarts on failure, no time limit).
#   2. Optionally registers a task for a named Cloudflare tunnel.
#   3. Starts the backend task and verifies /api/v1/health responds.

param(
  [switch]$WithTunnel,
  [string]$TunnelName = 'resimpli-agent',
  [int]$Port = 8765,
  [string]$TaskName = 'REsimpli-Agent',
  [string]$TunnelTaskName = 'REsimpli-Agent-Tunnel'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

# --- 1. Backend task -------------------------------------------------------
$bat = Join-Path $root 'scripts\start_agent.bat'
if (-not (Test-Path $bat)) { throw "start_agent.bat not found at $bat" }

$action = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"$bat`"" -WorkingDirectory $root
$trigger = New-JobTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet `
  -RestartCount 5 `
  -RestartInterval (New-TimeSpan -Minutes 1) `
  -ExecutionTimeLimit ([TimeSpan]::Zero) `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -StartWhenAvailable

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
  -Settings $settings -Force `
  -Description 'REsimpli Autonomous System Manager - local dashboard and scheduler' | Out-Null

Write-Host "Registered scheduled task '$TaskName'."
Start-ScheduledTask -TaskName $TaskName

# --- 2. Optional tunnel task ----------------------------------------------
if ($WithTunnel) {
  $cloudflared = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
  if (-not $cloudflared) {
    Write-Warning 'cloudflared not found on PATH; skipping tunnel task. Run setup_permanent_tunnel.ps1 first.'
  } else {
    $tAction = New-ScheduledTaskAction -Execute $cloudflared `
      -Argument "tunnel --no-autoupdate run $TunnelName" -WorkingDirectory $root
    Register-ScheduledTask -TaskName $TunnelTaskName -Action $tAction -Trigger $trigger `
      -Settings $settings -Force `
      -Description "Cloudflare named tunnel '$TunnelName' for the REsimpli agent" | Out-Null
    Write-Host "Registered scheduled task '$TunnelTaskName' for tunnel '$TunnelName'."
    Start-ScheduledTask -TaskName $TunnelTaskName
  }
}

# --- 3. Health verification ------------------------------------------------
Write-Host 'Waiting for the dashboard to become healthy...'
$healthy = $false
for ($i = 0; $i -lt 30; $i++) {
  try {
    $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/v1/health" -UseBasicParsing -TimeoutSec 3
    if ($resp.StatusCode -eq 200) { $healthy = $true; break }
  } catch { Start-Sleep -Seconds 2 }
}

if ($healthy) {
  Write-Host "OK: dashboard is healthy at http://127.0.0.1:$Port"
  Write-Host "Autostart installed. Reboot to confirm it comes up automatically."
} else {
  Write-Warning "Dashboard did not become healthy in time. Check logs under $root\logs\agent.log"
}
