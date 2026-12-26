@echo off
chcp 65001 >nul
title Stop D^&D 5e AI DM Server

echo [D^&D 5e AI DM] กำลังตรวจสอบและปิดเซิร์ฟเวอร์พอร์ต 8000...
powershell -NoProfile -Command "$pids = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique; if ($pids) { foreach ($p in $pids) { Stop-Process -Id $p -Force; Write-Host ('ปิดเซิร์ฟเวอร์แล้ว (PID: ' + $p + ')') } } else { Write-Host 'ไม่พบเซิร์ฟเวอร์ที่เปิดอยู่บนพอร์ต 8000' }"
timeout /t 2 /nobreak >nul
