@echo off
title SENTRA - Industrial Machine Failure Warning System
cd /d "%~dp0"
echo ============================================================
echo   SENTRA - Industrial Machine Failure Warning System
echo   Starting server... browser will open in a few seconds.
echo   Keep this window open while demoing. Ctrl+C to stop.
echo ============================================================
start "" /min cmd /c "timeout /t 2 /nobreak >nul && start http://localhost:8000"
where py >nul 2>nul
if %errorlevel%==0 (
  py server.py
) else (
  python server.py
)
echo.
echo Server stopped. Press any key to close.
pause >nul
