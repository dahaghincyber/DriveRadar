@echo off
chcp 65001 >nul
title DriveRadar v3.0.0
cd /d "%~dp0"

where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "%~dp0DriveRadar.py"
    exit /b 0
)

where python >nul 2>nul
if %errorlevel%==0 (
    python "%~dp0DriveRadar.py"
    exit /b 0
)

echo ===================================================================
echo  Python 3.10+ is required to run DriveRadar from source.
echo  Install Python from python.org (check "Add python.exe to PATH")
echo  then double-click Run_DriveRadar.bat again.
echo ===================================================================
pause
