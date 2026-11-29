@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo === Installation de ScreenPop (Windows) ===
echo.

where py >nul 2>&1
if %errorlevel%==0 (
    set "PY_CMD=py -3"
) else (
    where python >nul 2>&1
    if %errorlevel%==0 (
        set "PY_CMD=python"
    ) else (
        echo [ERREUR] Python 3 n'est pas installe.
        echo Telecharge Python 3.11 ou 3.12 sur https://www.python.org/downloads/
        echo (Coche bien "Add python.exe to PATH" pendant l'installation)
        pause
        exit /b 1
    )
)

echo [1/4] Creation de l'environnement virtuel (.venv)...
if not exist ".venv" (
    %PY_CMD% -m venv .venv
    if errorlevel 1 (
        echo [ERREUR] Impossible de creer .venv
        pause
        exit /b 1
    )
)

echo [2/4] Installation des dependances (discord.py, aiohttp, PySide6)...
.venv\Scripts\python.exe -m pip install --upgrade pip >nul
.venv\Scripts\pip.exe install -r requirements.txt
if errorlevel 1 (
    echo [ERREUR] Echec de l'installation des dependances.
    pause
    exit /b 1
)

echo [3/4] Preparation du fichier .env...
if not exist ".env" (
    copy /y ".env.example" ".env" >nul
    echo   - Fichier .env cree depuis .env.example
) else (
    echo   - Fichier .env deja present (conserve)
)

echo [4/4] Creation du raccourci ScreenPop sur le Bureau...
set "ICON_LOC=%~dp0assets\logo.ico"
if not exist "%ICON_LOC%" set "ICON_LOC=shell32.dll,15"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ws = New-Object -ComObject WScript.Shell; $desk = [Environment]::GetFolderPath('Desktop'); $s = $ws.CreateShortcut((Join-Path $desk 'ScreenPop.lnk')); $s.TargetPath = '%~dp0ScreenPop.bat'; $s.WorkingDirectory = '%~dp0'; $s.IconLocation = '%ICON_LOC%'; $s.Save()" >nul 2>&1

echo.
echo === Installation terminee ! ===
echo 1. Ouvre le fichier .env et renseigne DISCORD_TOKEN et DISCORD_CHANNEL_ID.
echo 2. Double-clique sur ScreenPop (sur ton Bureau ou ScreenPop.bat ici) pour lancer l'application.
echo.
pause
