


@echo off
title NeuroVista - Backup
cd /d "%~dp0backend"
if not exist "neurovista.db" (
    echo No local database file found. If you use the online database, it is backed up by your database provider.
    pause & exit /b
)
if not exist "..\backups" mkdir "..\backups"
for /f %%t in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd_HHmm"') do set STAMP=%%t
copy /y "neurovista.db" "..\backups\neurovista_%STAMP%.db" >nul
echo Backup saved to: %~dp0backups\neurovista_%STAMP%.db
echo Copy the "backups" folder to a pen drive or cloud drive regularly.
pause
