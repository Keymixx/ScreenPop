#!/usr/bin/env bash
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

if [ ! -x ".venv/bin/python" ]; then
    echo "Environnement .venv introuvable. Lance d'abord ./install.sh"
    exit 1
fi

# Utilise XWayland (xcb) sous Linux quand disponible pour que la fenêtre overlay PC
# puisse se placer aux coordonnées exactes et flotter par-dessus toutes les fenêtres.
if [ "$(uname -s)" = "Linux" ] && [ -n "${DISPLAY:-}" ] && [ -z "${QT_QPA_PLATFORM:-}" ]; then
    export QT_QPA_PLATFORM=xcb
fi

exec .venv/bin/python gui.py
