@echo off
chcp 65001 >nul
title Build DriveRadar v2.0 EXE
cd /d "%~dp0"

echo Installing/Updating PyInstaller...
python -m pip install --upgrade pyinstaller
if %errorlevel% neq 0 (
    echo Failed to install PyInstaller. Check Python and internet connection.
    pause
    exit /b 1
)

echo Building standalone Windows EXE (v2.0)...
python -m PyInstaller --noconfirm --onefile --windowed --name "DriveRadar_v2" "DriveRadar.py"

echo.
echo ===================================================================
echo  Build complete! Standalone EXE: dist\DriveRadar_v2.exe
echo ===================================================================
pause
