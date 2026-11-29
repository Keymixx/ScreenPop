#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== Installation de ScreenPop ==="

if ! command -v python3 >/dev/null 2>&1; then
    echo "Erreur : python3 n'est pas installé. Installe Python 3.10+ puis relance ./install.sh"
    exit 1
fi

# Réutilise PySide6 du système s'il est déjà installé (utile sous Fedora/Arch récents)
VENV_ARGS=()
if python3 -c "import PySide6" >/dev/null 2>&1; then
    echo "[1/4] PySide6 détecté sur le système : création du .venv avec accès système..."
    VENV_ARGS+=(--system-site-packages)
else
    echo "[1/4] Création de l'environnement virtuel Python (.venv)..."
fi

if [ ! -d ".venv" ]; then
    python3 -m venv "${VENV_ARGS[@]}" .venv
fi

echo "[2/4] Installation des dépendances Python..."
.venv/bin/python -m pip install --upgrade pip >/dev/null
if python3 -c "import PySide6" >/dev/null 2>&1; then
    .venv/bin/pip install "discord.py>=2.4.0" "aiohttp>=3.9.0" "python-dotenv>=1.0.1" "yt-dlp>=2024.12.0"
else
    .venv/bin/pip install -r requirements.txt
fi

echo "[3/4] Préparation de la configuration (.env)..."
if [ ! -f ".env" ]; then
    cp .env.example .env
    echo "  -> Fichier .env créé depuis .env.example (pense à remplir DISCORD_TOKEN et DISCORD_CHANNEL_ID)."
else
    echo "  -> Fichier .env déjà présent (conservé)."
fi

chmod +x "$SCRIPT_DIR/start.sh" "$SCRIPT_DIR/start_bot.sh" 2>/dev/null || true

# Création du raccourci dans le menu d'applications (Linux)
if [ "$(uname -s)" = "Linux" ]; then
    echo "[4/4] Création du raccourci ScreenPop..."
    APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
    mkdir -p "$APP_DIR"
    ICON_PATH="$SCRIPT_DIR/assets/logo.png"
    [ -f "$ICON_PATH" ] || ICON_PATH="video-display"
    DESKTOP_CONTENT="[Desktop Entry]
Version=1.0
Type=Application
Name=ScreenPop
Comment=Real-time frosted-glass Discord media overlay for PC and Android TV
Exec=\"$SCRIPT_DIR/start.sh\"
Path=$SCRIPT_DIR
Icon=$ICON_PATH
StartupWMClass=ScreenPop
Terminal=false
Categories=Utility;Network;
"
    rm -f "$APP_DIR/Discord-Shield-Bot.desktop" 2>/dev/null || true
    printf "%s" "$DESKTOP_CONTENT" > "$APP_DIR/ScreenPop.desktop"
    chmod +x "$APP_DIR/ScreenPop.desktop"

    for DESK in "$HOME/Desktop" "$HOME/Bureau"; do
        if [ -d "$DESK" ]; then
            rm -f "$DESK/Discord-Shield-Bot.desktop" 2>/dev/null || true
            printf "%s" "$DESKTOP_CONTENT" > "$DESK/ScreenPop.desktop"
            chmod +x "$DESK/ScreenPop.desktop"
            break
        fi
    done
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APP_DIR" 2>/dev/null || true
else
    echo "[4/4] Installation terminée."
fi

echo
echo "Installation terminée !"
echo "1. Ouvre .env et remplis DISCORD_TOKEN, DISCORD_CHANNEL_ID (et SHIELD_IP si tu utilises une TV)."
echo "2. Lance ScreenPop avec ./start.sh ou depuis le raccourci ScreenPop."
