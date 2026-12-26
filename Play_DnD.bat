@echo off
chcp 65001 >nul
title D^&D 5e AI DM Server
cd /d "%~dp0"

netstat -ano | findstr ":8000 " | findstr "LISTENING" >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    echo [D^&D 5e AI DM] เซิร์ฟเวอร์เปิดอยู่แล้วที่ http://127.0.0.1:8000
    echo กำลังเปิดหน้าเว็บในเบราว์เซอร์...
    start "" "http://127.0.0.1:8000"
    timeout /t 2 /nobreak >nul
    exit /b 0
)

echo ========================================================
echo   D^&D 5e AI DM Server (http://127.0.0.1:8000)
echo   ปิดหน้าต่างนี้ หรือกด Ctrl+C เพื่อปิดเซิร์ฟเวอร์
echo ========================================================
echo.

start "" /b cmd /c "timeout /t 2 /nobreak >nul & start "" http://127.0.0.1:8000"
py -3.14 -X utf8 -m uvicorn api.main:app --host 127.0.0.1 --port 8000

echo.
echo [D^&D 5e AI DM] เซิร์ฟเวอร์หยุดทำงานแล้ว
pause
