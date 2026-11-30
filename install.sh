#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== ScreenPop Installer ==="

if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is not installed. Install Python 3.10+ and re-run ./install.sh"
    exit 1
fi

# Reuse system PySide6 when already installed (useful on Fedora/Arch)
VENV_ARGS=()
if python3 -c "import PySide6" >/dev/null 2>&1; then
    echo "[1/4] System PySide6 detected: creating .venv with system site packages..."
    VENV_ARGS+=(--system-site-packages)
else
    echo "[1/4] Creating Python virtual environment (.venv)..."
fi

if [ ! -d ".venv" ]; then
    python3 -m venv "${VENV_ARGS[@]}" .venv
fi

echo "[2/4] Installing Python dependencies..."
.venv/bin/python -m pip install --upgrade pip >/dev/null
if python3 -c "import PySide6" >/dev/null 2>&1; then
    .venv/bin/pip install "discord.py>=2.4.0" "aiohttp>=3.9.0" "python-dotenv>=1.0.1" "yt-dlp>=2024.12.0"
else
    .venv/bin/pip install -r requirements.txt
fi

echo "[3/4] Preparing configuration (.env)..."
if [ ! -f ".env" ]; then
    cp .env.example .env
    echo "  -> Created .env from .env.example."
else
    echo "  -> Existing .env preserved."
fi

chmod +x "$SCRIPT_DIR/start.sh" 2>/dev/null || true

# Create desktop launcher entry on Linux
if [ "$(uname -s)" = "Linux" ]; then
    echo "[4/4] Creating ScreenPop application shortcut..."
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
    echo "[4/4] Installation complete."
fi

echo
echo "Installation complete!"
echo "Launch ScreenPop with ./start.sh or from your ScreenPop app shortcut."
