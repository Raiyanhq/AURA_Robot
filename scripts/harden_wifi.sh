#!/bin/sh
# Run ON THE PI with sudo: keep the current WiFi awake and retrying forever.
set -e
name=$(nmcli -g GENERAL.CONNECTION device show wlan0)
[ -n "$name" ] || { echo "wlan0 is not connected" >&2; exit 1; }
nmcli connection modify "$name" 802-11-wireless.powersave 2 \
  connection.autoconnect yes connection.autoconnect-retries 0 connection.autoconnect-priority 10
/usr/sbin/iw dev wlan0 set power_save off
echo "power saving: $(/usr/sbin/iw dev wlan0 get power_save)"
