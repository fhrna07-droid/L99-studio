#!/usr/bin/env bash
# Start L99 Studio. Pass --hidden to start in the system tray.
cd "$(dirname "$(readlink -f "$0")")" || exit 1
VENV="$HOME/.local/share/l99studio/venv"
if [ -x "$VENV/bin/python" ]; then
    exec "$VENV/bin/python" -m l99studio "$@"
fi
exec python3 -m l99studio "$@"
