@echo off
title NeuroVista - Pharmacy Desk
color 0B

echo ============================================
echo   NeuroVista - Starting Pharmacy Desk...
echo   Do not close this window while in use.
echo ============================================
echo.

cd /d "%~dp0backend"

REM Reuse the clinic server when it is already running.
powershell -NoProfile -Command "try { Invoke-RestMethod 'http://127.0.0.1:8000/api/health' -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }"
if not errorlevel 1 goto open_pharmacy

if not exist ".deps_installed" (
    echo First-time setup - installing requirements, this may take a minute...
    pip install -r requirements.txt --break-system-packages
    if errorlevel 1 (
        echo Dependency installation failed. Please check the error above.
        pause
        exit /b 1
    )
    echo done > .deps_installed
)

for /f "delims=" %%u in ('python staff_portal.py pharmacy') do set PHARMA_URL=%%u
echo Private pharmacy link: %PHARMA_URL%
start "" cmd /c "timeout /t 3 >nul & start %PHARMA_URL%"
uvicorn main:app --host 127.0.0.1 --port 8000
pause
exit /b

:open_pharmacy
for /f "delims=" %%u in ('python staff_portal.py pharmacy') do start "" %%u
