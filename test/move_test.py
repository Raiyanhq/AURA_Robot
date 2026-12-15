"""Hardware test: drive forward a few cm at low speed and report encoder travel."""
import time

import easygopigo3

DISTANCE_CM = 5   # negative drives backward
SPEED_DPS = 100   # slow

gpg = easygopigo3.EasyGoPiGo3()
left0 = gpg.get_motor_encoder(gpg.MOTOR_LEFT)
right0 = gpg.get_motor_encoder(gpg.MOTOR_RIGHT)
try:
    gpg.set_speed(SPEED_DPS)
    gpg.drive_cm(DISTANCE_CM, blocking=False)
    time.sleep(2.5)
finally:
    gpg.stop()

print("left wheel deg:", gpg.get_motor_encoder(gpg.MOTOR_LEFT) - left0)
print("right wheel deg:", gpg.get_motor_encoder(gpg.MOTOR_RIGHT) - right0)
print("battery V:", gpg.get_voltage_battery())
