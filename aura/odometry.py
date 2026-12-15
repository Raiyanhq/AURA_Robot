"""Where the robot is: distance from the wheel encoders, heading from the motion sensor (IMU)
when there is one, otherwise from the encoders too. No hardware imports.

Home is (0, 0) facing along +x. y and heading grow to the right. Position still drifts: expect a
few centimetres per trip on a hard floor, more on carpet.
"""
import math


class Pose:
    def __init__(self, wheel_diameter_mm=66.5, wheel_base_mm=117.0):
        self.cm_per_degree = math.pi * wheel_diameter_mm / 10 / 360
        self.base_cm = wheel_base_mm / 10
        self.previous = self.previous_imu = None
        self.agreement = 0.0        # which way round the IMU counts, learned from the wheels
        self.reset()

    def reset(self):
        self.x = self.y = self.heading = 0.0

    def update(self, left_deg, right_deg, imu=None):
        if self.previous:
            left = (left_deg - self.previous[0]) * self.cm_per_degree
            right = (right_deg - self.previous[1]) * self.cm_per_degree
            turned = (left - right) / self.base_cm
            if imu is not None and self.previous_imu is not None:
                sensed = math.radians(normalise(imu - self.previous_imu))
                if abs(turned) > 0.02:
                    self.agreement = max(-3.0, min(3.0, self.agreement + turned * sensed))
                if abs(self.agreement) > 0.05:      # learned: trust the IMU over slipping wheels
                    measured = sensed if self.agreement > 0 else -sensed
                    if abs(measured - turned) < math.radians(30):
                        turned = measured
            angle = math.radians(self.heading) + turned / 2
            forward = (left + right) / 2
            self.x += forward * math.cos(angle)
            self.y += forward * math.sin(angle)
            self.heading += math.degrees(turned)
        self.previous, self.previous_imu = (left_deg, right_deg), imu

    def towards(self, x, y):
        """(turn in degrees, distance in cm) needed to reach the point."""
        bearing = math.degrees(math.atan2(y - self.y, x - self.x))
        return normalise(bearing - self.heading), math.hypot(x - self.x, y - self.y)


def normalise(degrees):
    return (degrees + 180) % 360 - 180
