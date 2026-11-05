#!/bin/bash
set -euo pipefail

source_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
data_dir="${XDG_DATA_HOME:-$HOME/.local/share}/nightwatch"
config_dir="${XDG_CONFIG_HOME:-$HOME/.config}"
mkdir -p "$data_dir" "$config_dir/systemd/user" "$config_dir/autostart" "${XDG_DATA_HOME:-$HOME/.local/share}/applications"
install -m 755 "$source_dir/nightwatch.py" "$data_dir/nightwatch.py"

cat > "$config_dir/systemd/user/nightwatch.service" <<EOF
[Unit]
Description=Nightwatch awake-mode tray control
PartOf=graphical-session.target
After=graphical-session.target

[Service]
Type=simple
Environment=NO_AT_BRIDGE=1
ExecStart=/usr/bin/python3 "$data_dir/nightwatch.py"
Restart=on-failure
RestartSec=5
EOF

cat > "$config_dir/autostart/nightwatch.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Nightwatch
Comment=Keep your laptop awake while agents work
Exec=systemctl --user start nightwatch.service
Icon=weather-clear-night
Terminal=false
Categories=Utility;
X-GNOME-Autostart-enabled=true
EOF
install -m 644 "$config_dir/autostart/nightwatch.desktop" "${XDG_DATA_HOME:-$HOME/.local/share}/applications/nightwatch.desktop"
systemctl --user daemon-reload
systemctl --user restart nightwatch.service
echo 'Nightwatch installed. Use the moon icon in the top panel.'
