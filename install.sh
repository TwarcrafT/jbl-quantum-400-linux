#!/usr/bin/env bash
# Install the JBL Quantum 400 Game/Chat userspace driver.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "==> udev rule (hidraw access for the audio group; needs sudo)"
sudo install -m 0644 "$HERE/99-jbl-quantum-400.rules" \
    /etc/udev/rules.d/99-jbl-quantum-400.rules
sudo udevadm control --reload-rules
# uaccess only grants ACLs on an "add" event; GROUP/MODE is applied on any.
sudo udevadm trigger --action=add --subsystem-match=input --subsystem-match=hidraw

echo "==> Friendly sink names (WirePlumber)"
mkdir -p "$HOME/.config/wireplumber/wireplumber.conf.d"
install -m 0644 "$HERE/jbl400-wireplumber-names.conf" \
    "$HOME/.config/wireplumber/wireplumber.conf.d/jbl400-names.conf"
systemctl --user restart wireplumber

echo "==> systemd user service"
mkdir -p "$HOME/.config/systemd/user"
install -m 0644 "$HERE/jbl400-driver.service" \
    "$HOME/.config/systemd/user/jbl400-driver.service"
chmod +x "$HERE/jbl400_driver.py"

echo "==> Starting the service"
systemctl --user daemon-reload
systemctl --user enable --now jbl400-driver.service

echo
echo "Done. Check:  systemctl --user status jbl400-driver.service"
echo "Logs:         journalctl --user -u jbl400-driver.service -f"
echo "Sinks:        pactl list short sinks | grep JBL"
