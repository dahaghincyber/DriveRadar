@echo off
chcp 65001 >nul
title DriveRadar v1.0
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
echo  Python 3 is not installed on this Windows PC.
echo  Install Python 3.10+ from python.org (check "Add python.exe to PATH")
echo  then double-click Run_DriveRadar.bat again.
echo ===================================================================
pause
