#!/usr/bin/env bash
# One-time setup so L99 Studio can talk to the keyboard without root.  Run with sudo.
#
#   keyboard (cable)   0C45:800A  hidraw + input devices -> the logged-in user (udev "uaccess")
#   keyboard (dongle)  05AC:024F  hidraw                 -> the logged-in user
#   screen             EEEF:268A  USB serial             -> the logged-in user + dialout group
#   /dev/uinput                     so touch buttons can pass normal keys through
#
# Only these devices are affected, not your other keyboards.
set -euo pipefail
if [[ $EUID -ne 0 ]]; then
    echo "Please run with sudo:  sudo $0"; exit 1
fi
USER_NAME="${SUDO_USER:-$USER}"

RULE=/etc/udev/rules.d/70-l99studio.rules
echo "==> Writing $RULE"
cat > "$RULE" <<'EOF'
# AULA L99 keyboard, USB cable
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="0c45", ATTRS{idProduct}=="800a", TAG+="uaccess"
SUBSYSTEM=="input",  ATTRS{idVendor}=="0c45", ATTRS{idProduct}=="800a", TAG+="uaccess"
# AULA L99 2.4 GHz dongle (it reports Apple's vendor id)
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="05ac", ATTRS{idProduct}=="024f", TAG+="uaccess"
# AULA L99 touchscreen (USB serial)
SUBSYSTEM=="tty", ATTRS{idVendor}=="eeef", ATTRS{idProduct}=="268a", TAG+="uaccess"
# Virtual keyboard for the touch deck
KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"
EOF

echo "==> Loading uinput now and at every boot"
echo uinput > /etc/modules-load.d/l99studio-uinput.conf
modprobe uinput || true

echo "==> Adding $USER_NAME to the dialout group"
# Fedora Atomic / Bazzite keep system groups in /usr/lib/group; copy the entry first.
if ! grep -qE '^dialout:' /etc/group && [ -f /usr/lib/group ] && grep -qE '^dialout:' /usr/lib/group; then
    grep -E '^dialout:' /usr/lib/group | tee -a /etc/group > /dev/null
fi
usermod -aG dialout "$USER_NAME"

udevadm control --reload-rules
udevadm trigger

echo
echo "Done. Reboot, then plug the keyboard in again."
