# Verify that the local agent is running and healthy.
# Usage: powershell -File scripts\health_check.ps1 [-Token "<dashboard-token>"]
param([string]$Token = $env:RESIMPLI_AGENT_DASHBOARD_TOKEN)

$ErrorActionPreference = 'Stop'
$base = 'http://127.0.0.1:8765'

try {
  $health = Invoke-RestMethod -Uri "$base/api/v1/health" -TimeoutSec 5
  Write-Host "Health: $($health.status) (v$($health.version))"
} catch {
  Write-Error "Agent is not reachable at $base — is start_agent.bat running?"; exit 1
}

$headers = @{}
if ($Token) { $headers['Authorization'] = "Bearer $Token" }
try {
  $status = Invoke-RestMethod -Uri "$base/api/v1/status" -Headers $headers -TimeoutSec 5
  Write-Host "Source: $($status.source)  Permission: $($status.permission_level)"
  Write-Host "Connection: $($status.connection.status)  Pending approvals: $($status.pending_approvals)"
  Write-Host "Endpoints callable: $(($status.endpoints.PSObject.Properties | Where-Object { $_.Value.callable }).Count)"
  if ($status.source -eq 'test') {
    Write-Host 'NOTE: isolated test data is active; this is NOT a live REsimpli connection.' -ForegroundColor Yellow
  }
} catch {
  Write-Error "Authenticated status check failed: $($_.Exception.Message)"; exit 1
}
