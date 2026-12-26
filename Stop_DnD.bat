@echo off
setlocal
title Stop DnD 5e AI DM Server

echo [DnD 5e AI DM] Checking port 8000...
powershell -NoProfile -Command "$pids = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique; if ($pids) { foreach ($p in $pids) { Stop-Process -Id $p -Force; Write-Host ('Stopped server (PID: ' + $p + ')') } } else { Write-Host 'No server listening on port 8000.' }"
if not "%DND_NO_PAUSE%"=="1" timeout /t 2 /nobreak >nul
exit /b 0
