@echo off
chcp 65001 >nul
title Build DriveRadar.exe
cd /d "%~dp0"

echo Installing/Updating PyInstaller...
python -m pip install --upgrade pyinstaller
if %errorlevel% neq 0 (
    echo Failed to install PyInstaller. Check Python and internet connection.
    pause
    exit /b 1
)

echo Building standalone Windows EXE...
python -m PyInstaller --noconfirm --onefile --windowed --name "DriveRadar" "DriveRadar.py"

echo.
echo ===================================================================
echo  Build complete! Standalone EXE: dist\DriveRadar.exe
echo ===================================================================
pause
