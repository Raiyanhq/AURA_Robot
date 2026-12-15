"""Hardware test: drive one full circle and end where it started.

Needs about 70 x 70 cm of clear floor. The circle goes to the robot's right.
"""
import time

import easygopigo3

RADIUS_CM = 15
DEGREES = 360     # negative circles to the left
SPEED_DPS = 150   # outer wheel speed
MAX_SECONDS = 30

gpg = easygopigo3.EasyGoPiGo3()


def encoders():
    return (gpg.get_motor_encoder(gpg.MOTOR_LEFT),
            gpg.get_motor_encoder(gpg.MOTOR_RIGHT))


start = encoders()
try:
    gpg.set_speed(SPEED_DPS)
    gpg.orbit(DEGREES, RADIUS_CM, blocking=False)
    deadline = time.time() + MAX_SECONDS
    last = start
    while time.time() < deadline:
        time.sleep(1)
        now = encoders()
        if max(abs(now[0] - last[0]), abs(now[1] - last[1])) <= 2:
            break  # wheels have stopped
        last = now
finally:
    gpg.stop()

end = encoders()
print("left wheel deg:", end[0] - start[0])
print("right wheel deg:", end[1] - start[1])
print("battery V:", gpg.get_voltage_battery())
