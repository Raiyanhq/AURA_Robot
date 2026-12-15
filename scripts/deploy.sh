#!/bin/sh
# Copy the code to the Pi and (re)start the service. ROBOT is an SSH alias or user@host.
set -e
cd "$(dirname "$0")/.."
COPYFILE_DISABLE=1 tar --no-xattrs --exclude __pycache__ -czf - aura scripts/aura.service scripts/setup_vision.sh scripts/harden_wifi.sh |
  ssh "${ROBOT:-aura}" 'mkdir -p ~/aura_robot ~/.config/systemd/user && tar -xzf - -C ~/aura_robot &&
    cp ~/aura_robot/scripts/aura.service ~/.config/systemd/user/ && systemctl --user daemon-reload &&
    systemctl --user enable aura && systemctl --user restart aura && sleep 4 && systemctl --user is-active aura'
