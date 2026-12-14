@echo off
powershell -NoProfile -Command "Stop-ScheduledTask -TaskName 'REsimpli-Agent' -ErrorAction SilentlyContinue; Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"
echo Agent stopped.
