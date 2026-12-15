@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Flight Monitor is not set up yet.
    echo First run: powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1
    pause
    exit /b 1
)

".venv\Scripts\python.exe" monitor.py
echo.
echo Flight Monitor finished. Check monitor.log for details.
pause
