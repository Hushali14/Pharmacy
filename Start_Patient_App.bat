@echo off
title NeuroVista AI - Patient App
color 0B

echo ============================================
echo   NeuroVista AI - Starting Patient App...
echo   Please wait, this window will stay open
echo   while the app is running. Do not close it.
echo ============================================
echo.

cd /d "%~dp0backend"

if not exist ".deps_installed" (
    echo First-time setup - installing requirements, this may take a minute...
    pip install -r requirements.txt --break-system-packages
    echo done > .deps_installed
)

start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8000"

uvicorn main:app --reload

pause
