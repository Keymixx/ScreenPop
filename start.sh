#!/usr/bin/env bash
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

if [ ! -x ".venv/bin/python" ]; then
    echo "Virtual environment .venv not found. Run ./install.sh first."
    exit 1
fi

# Prefer XWayland (xcb) on Linux so calibrated overlay coordinates work reliably
if [ "$(uname -s)" = "Linux" ] && [ -n "${DISPLAY:-}" ] && [ -z "${QT_QPA_PLATFORM:-}" ]; then
    export QT_QPA_PLATFORM=xcb
fi

exec .venv/bin/python gui.py
