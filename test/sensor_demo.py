"""Demo of working parts: speaker, servo + distance sensor, heart rate port, short drive."""
import io, math, struct, subprocess, time, wave

import easygopigo3
from di_sensors.easy_distance_sensor import EasyDistanceSensor

DRIVE_CM, SPEED_DPS = 10, 100
NEED_CLEAR_MM, STOP_MM = 400, 200


def beep(freq=660, secs=0.4):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * freq * i / 44100)))
                               for i in range(int(44100 * secs))))
    r = subprocess.run(["aplay", "-q", "-D", "plughw:CARD=UACDemoV10"], input=buf.getvalue(), capture_output=True)
    print("beep", "sent" if r.returncode == 0 else "failed: " + r.stderr.decode().strip())


gpg = easygopigo3.EasyGoPiGo3()
dist = EasyDistanceSensor()
beep()

print("== servo sweep (SERVO1)")
servo = gpg.init_servo("SERVO1")
try:
    for angle in (90, 60, 90, 120, 90):
        servo.rotate_servo(angle); time.sleep(0.8)
        print(f"   angle {angle}: {dist.read_mm()} mm")
finally:
    servo.disable_servo()

print("== heart rate: analog ports AD1 and AD2, 5 s each")
for name, port, pin in (("AD1", gpg.GROVE_1, gpg.GROVE_1_1), ("AD2", gpg.GROVE_2, gpg.GROVE_2_1)):
    gpg.set_grove_type(port, gpg.GROVE_TYPE.CUSTOM)
    gpg.set_grove_mode(port, gpg.GROVE_INPUT_ANALOG)
    time.sleep(0.2)
    vals, end = [], time.time() + 5
    while time.time() < end:
        try:
            vals.append(gpg.get_grove_analog(pin))
        except Exception as e:
            print(f"   {name} read error:", type(e).__name__, e); break
        time.sleep(0.02)
    if vals:
        print(f"   {name}: {len(vals)} samples, min {min(vals)}, max {max(vals)}, mean {sum(vals) / len(vals):.0f} (of 4095)")


def drive(cm, watch):
    l0, r0 = gpg.get_motor_encoder(gpg.MOTOR_LEFT), gpg.get_motor_encoder(gpg.MOTOR_RIGHT)
    try:
        gpg.set_speed(SPEED_DPS)
        gpg.drive_cm(cm, blocking=False)
        end = time.time() + 3
        while time.time() < end:
            if watch and dist.read_mm() < STOP_MM:
                print("   obstacle, stopping"); break
            time.sleep(0.05)
    finally:
        gpg.stop()
    l = gpg.get_motor_encoder(gpg.MOTOR_LEFT) - l0
    r = gpg.get_motor_encoder(gpg.MOTOR_RIGHT) - r0
    print(f"   wheels: left {l} deg, right {r} deg")
    return (l + r) / 2 / 360 * math.pi * 6.65


print("== drive")
ahead = dist.read_mm()
if ahead < NEED_CLEAR_MM:
    print(f"   not moving: only {ahead} mm clear")
else:
    moved = drive(DRIVE_CM, watch=True)
    time.sleep(0.5)
    drive(-moved, watch=False)   # back only as far as it actually went
beep(880)
print("battery V:", gpg.get_voltage_battery())
