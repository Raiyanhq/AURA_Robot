#!/bin/sh
# Send the built screen firmware to the Pi and flash it there. Run build_display.sh first.
set -e
cd "$(dirname "$0")/.."
BIN=firmware/build/${1:-ili9341}/aura_display.ino.merged.bin
PORT=/dev/serial/by-path/platform-3f980000.usb-usb-0:1.2:1.0-port0
gzip -c "$BIN" | ssh "${ROBOT:-aura}" "set -e
  gunzip -c > /tmp/aura_display.bin
  systemctl --user stop aura
  trap 'systemctl --user start aura' EXIT
  ~/pawvigate-env/bin/python -m esptool --port $PORT --baud 460800 write_flash 0x0 /tmp/aura_display.bin"
