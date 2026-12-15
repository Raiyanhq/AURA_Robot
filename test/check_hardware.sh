#!/bin/sh
# Read-only inventory of what the robot detects. Nothing moves.
# Usage: ssh aura 'sh -s' < test/check_hardware.sh
export PYTHONDONTWRITEBYTECODE=1
echo "== power";   vcgencmd get_throttled; uptime
echo "== battery"; ~/pawvigate-env/bin/python -c "import gopigo3; g=gopigo3.GoPiGo3(); print(g.get_voltage_battery(), 'V')"
echo "== usb";     lsusb
echo "== serial ports"
for d in /dev/ttyUSB* /dev/ttyACM*; do
  [ -e "$d" ] || continue
  echo "$d"; udevadm info -q property -n "$d" | grep -E '^ID_(VENDOR|MODEL)(_ID|_FROM_DATABASE)?=|^ID_PATH='
done
echo "== camera";  rpicam-hello --list-cameras 2>&1 | head -20
echo "== audio";   aplay -l 2>&1 | grep -E '^card'
echo "== i2c";     /usr/sbin/i2cdetect -y 1
