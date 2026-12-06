#!/usr/bin/env bash
# Installs L99 Studio for your user (no root, no rpm-ostree layering; fine on Bazzite):
#   - a private Python environment in ~/.local/share/l99studio/venv
#   - an app-menu entry with icon
#   - optional: start in the tray when you log in    ->  ./setup/install.sh --autostart
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
VENV="$HOME/.local/share/l99studio/venv"

echo "==> Creating the Python environment ($VENV)"
python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip >/dev/null
"$VENV/bin/pip" install -r "$HERE/requirements.txt"
chmod +x "$HERE/run.sh"

echo "==> Adding L99 Studio to your app menu"
mkdir -p "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/scalable/apps"
cp "$HERE/setup/l99studio.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/l99studio.svg"
DESKTOP="$HOME/.local/share/applications/l99studio.desktop"
cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=L99 Studio
GenericName=Keyboard settings
Comment=Lighting, screen and settings for the AULA L99 keyboard
Exec="$HERE/run.sh"
Icon=l99studio
Terminal=false
Categories=Utility;Settings;HardwareSettings;
Keywords=keyboard;rgb;aula;l99;lighting;
StartupWMClass=l99studio
EOF
update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true

if [[ "${1:-}" == "--autostart" ]]; then
    echo "==> Starting L99 Studio in the tray when you log in"
    mkdir -p "$HOME/.config/autostart"
    sed "s|^Exec=.*|Exec=\"$HERE/run.sh\" --hidden|" "$DESKTOP" > "$HOME/.config/autostart/l99studio.desktop"
fi

cat <<EOF

Done. Next:
  sudo ./setup/install-permissions.sh   (one time), then reboot
  Start "L99 Studio" from your app menu.
EOF
