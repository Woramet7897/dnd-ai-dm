@echo off
setlocal
title DnD 5e AI DM Server
cd /d "%~dp0"

powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }"
if %ERRORLEVEL% EQU 0 (
    echo [DnD 5e AI DM] Server is already running at http://127.0.0.1:8000
    if not "%DND_NO_BROWSER%"=="1" (
        echo Opening browser...
        start "" "http://127.0.0.1:8000"
    )
    if not "%DND_NO_PAUSE%"=="1" timeout /t 2 /nobreak >nul
    exit /b 0
)

echo ========================================================
echo   DnD 5e AI DM Server (http://127.0.0.1:8000)
echo   Close this window or press Ctrl+C to stop the server
echo ========================================================
echo.

if not "%DND_NO_BROWSER%"=="1" (
    start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for ($i=0; $i -lt 30; $i++) { Start-Sleep -Milliseconds 500; if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) { Start-Process 'http://127.0.0.1:8000'; break } }"
)

py -3.14 -X utf8 -m uvicorn api.main:app --host 127.0.0.1 --port 8000
set EXIT_CODE=%ERRORLEVEL%

echo.
echo [DnD 5e AI DM] Server stopped (exit code %EXIT_CODE%).
if not "%DND_NO_PAUSE%"=="1" pause
exit /b %EXIT_CODE%
