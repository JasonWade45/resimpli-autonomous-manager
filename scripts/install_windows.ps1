# Install background startup using the built-in Windows Task Scheduler.
# No third-party service manager or paid dependency is used.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$taskName = 'REsimpli-Agent'

$bat = Join-Path $root 'scripts\start_agent.bat'
$action = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"$bat`""
$trigger = New-JobTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet `
  -RestartCount 3 `
  -RestartInterval (New-TimeSpan -Minutes 1) `
  -ExecutionTimeLimit ([TimeSpan]::Zero) `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
  -Settings $settings -Force `
  -Description 'REsimpli Autonomous System Manager - local background dashboard and scheduler'
Start-ScheduledTask -TaskName $taskName
Write-Host "Installed and started scheduled task '$taskName'. Dashboard: http://127.0.0.1:8765"
