"""Read-only sensor check: camera log, serial data, distance sensor, IMU. Nothing moves."""
import os, subprocess, termios, time, glob


def sh(cmd):
    print(subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip())


print("== camera config and kernel log")
sh("grep -vE '^\\s*(#|$)' /boot/firmware/config.txt")
sh("journalctl -k -b --no-pager | grep -iE 'ov5647|imx[0-9]{3}|unicam|camera' | tail -8")

print("== serial data (2 s each at 115200)")
for port in sorted(glob.glob("/dev/ttyUSB*")):
    fd = os.open(port, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
    a = termios.tcgetattr(fd)
    a[0] = a[1] = a[3] = 0
    a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
    a[4] = a[5] = termios.B115200
    termios.tcsetattr(fd, termios.TCSANOW, a)
    termios.tcflush(fd, termios.TCIFLUSH)
    data, end = b"", time.time() + 2
    while time.time() < end:
        try:
            data += os.read(fd, 4096)
        except BlockingIOError:
            time.sleep(0.02)
    os.close(fd)
    frames = []
    for i in range(len(data) - 8):
        f = data[i:i + 9]
        if f[:2] == b"YY" and sum(f[:8]) & 0xFF == f[8]:
            frames.append((f[2] | f[3] << 8, f[4] | f[5] << 8))
    print(port, len(data), "bytes,", len(frames), "lidar frames")
    if frames:
        print("   last (distance cm, strength):", frames[-1])
    elif data:
        print("   sample:", data[:80])

print("== distance sensor")
try:
    from di_sensors.easy_distance_sensor import EasyDistanceSensor
    s = EasyDistanceSensor()
    for _ in range(3):
        print("  ", s.read_mm(), "mm"); time.sleep(0.3)
except Exception as e:
    print("   failed:", type(e).__name__, e)

print("== IMU")
try:
    from di_sensors.inertial_measurement_unit import InertialMeasurementUnit
    imu = InertialMeasurementUnit(bus="RPI_1SW")
    time.sleep(1)
    print("   euler:", imu.read_euler(), "accel:", imu.read_accelerometer())
except Exception as e:
    print("   failed:", type(e).__name__, e)
