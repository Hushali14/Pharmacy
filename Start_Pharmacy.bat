@echo off
title NeuroVista AI - Pharmacy Counter
color 0A

echo ============================================
echo   NeuroVista - Starting Pharmacy Counter...
echo   Keep this window open while the pharmacy
echo   is working. Closing it stops the system.
echo ============================================
echo.

cd /d "%~dp0backend"

if not exist ".deps_installed" (
    echo First-time setup - installing requirements, this may take a minute...
    pip install -r requirements.txt --break-system-packages
    echo done > .deps_installed
)

for /f "delims=" %%u in ('python staff_portal.py pharmacy') do set PHARMA_URL=%%u
echo.
echo  Private pharmacy link (do not share): %PHARMA_URL%
echo  The link only works with the secret key inside it; anyone else sees 404.
echo.

start "" cmd /c "timeout /t 4 >nul & start %PHARMA_URL%"

uvicorn main:app --host 0.0.0.0 --port 8000

pause
