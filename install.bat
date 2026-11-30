@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo === ScreenPop Installer (Windows) ===
echo.

where py >nul 2>&1
if %errorlevel%==0 (
    set "PY_CMD=py -3"
) else (
    where python >nul 2>&1
    if %errorlevel%==0 (
        set "PY_CMD=python"
    ) else (
        echo [ERROR] Python 3 is not installed.
        echo Download Python 3.11 or 3.12 from https://www.python.org/downloads/
        echo (Make sure to check "Add python.exe to PATH" during installation)
        pause
        exit /b 1
    )
)

echo [1/4] Creating Python virtual environment (.venv)...
if not exist ".venv" (
    %PY_CMD% -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create .venv
        pause
        exit /b 1
    )
)

echo [2/4] Installing dependencies (discord.py, aiohttp, PySide6, yt-dlp)...
.venv\Scripts\python.exe -m pip install --upgrade pip >nul
.venv\Scripts\pip.exe install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install dependencies.
    pause
    exit /b 1
)

echo [3/4] Preparing .env configuration...
if not exist ".env" (
    copy /y ".env.example" ".env" >nul
    echo   - Created .env from .env.example
) else (
    echo   - Existing .env preserved
)

echo [4/4] Creating ScreenPop desktop shortcut...
set "ICON_LOC=%~dp0assets\logo.ico"
if not exist "%ICON_LOC%" set "ICON_LOC=shell32.dll,15"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ws = New-Object -ComObject WScript.Shell; $desk = [Environment]::GetFolderPath('Desktop'); $s = $ws.CreateShortcut((Join-Path $desk 'ScreenPop.lnk')); $s.TargetPath = '%~dp0ScreenPop.bat'; $s.WorkingDirectory = '%~dp0'; $s.IconLocation = '%ICON_LOC%'; $s.Save()" >nul 2>&1

echo.
echo === Installation complete! ===
echo Double-click ScreenPop on your Desktop (or ScreenPop.bat) to launch the app.
echo.
pause
