@echo off
title NeuroVista AI - Doctor Panel
color 0B

echo ============================================
echo   NeuroVista AI - Starting Doctor Panel...
echo   Please wait, this window will stay open
echo   while the app is running. Do not close it.
echo ============================================
echo.

cd /d "%~dp0backend"

REM Install dependencies only the first time (checked via a marker file)
if not exist ".deps_installed" (
    echo First-time setup - installing requirements, this may take a minute...
    pip install -r requirements.txt --break-system-packages
    echo done > .deps_installed
)

REM Open the doctor panel in the browser after a short delay, then start the server
for /f "delims=" %%u in ('python staff_portal.py admin') do set DOCTOR_URL=%%u
echo Doctor panel (private link): %DOCTOR_URL%
start "" cmd /c "timeout /t 3 >nul & start %DOCTOR_URL%"

uvicorn main:app --reload

pause
