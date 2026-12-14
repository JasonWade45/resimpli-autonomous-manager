# Secure backup of the secret-encryption key on Windows.
# Usage: powershell -File scripts\backup_secrets.ps1 "C:\SecureBackup\resimpli.key"
param([Parameter(Mandatory = $false)][string]$Destination = "$PSScriptRoot\..\backups\secrets.key")

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root 'data\secrets.key'
if (-not (Test-Path $source)) { throw "Encryption key not found: $source" }
$destination = [System.IO.Path]::GetFullPath($Destination)
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $destination) | Out-Null
Copy-Item -Force $source $destination
icacls $destination /inheritance:r /grant:r "$($env:USERNAME):F" | Out-Null
Write-Host "Key backed up to $destination (restricted ACL)"
