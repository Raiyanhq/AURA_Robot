"""A small simulated room: round obstacles, a robot with real size, an imperfect drive and a
narrow range sensor. Used to test navigation without hardware."""
import math
import random

from aura import nav, odometry

ROBOT_RADIUS = 9.0
CM_PER_DEG = math.pi * 6.65 / 360


class Room:
    def __init__(self, obstacles=(), seed=1, slip=0.0, imu=True):
        self.obstacles = [list(o) for o in obstacles]      # [x, y, radius]
        self.random = random.Random(seed)
        self.slip, self.has_imu = slip, imu
        self.now = 0.0
        self.x = self.y = self.heading = 0.0               # where the robot really is
        self.left = self.right = 0.0                       # encoder degrees
        self.collisions, self.closest, self.events = 0, math.inf, []
        self.pose = odometry.Pose()
        self.pose.update(0, 0, 0.0 if imu else None)

    # ---------- world ----------
    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        for when, action in list(self.events):
            if self.now >= when:
                self.events.remove((when, action))
                action()

    def sync(self):
        self.pose.update(self.left, self.right, self.heading % 360 if self.has_imu else None)

    def _touch(self):
        for x, y, radius in self.obstacles:
            gap = math.hypot(x - self.x, y - self.y) - radius - ROBOT_RADIUS
            self.closest = min(self.closest, gap)
            if gap < -0.5:
                self.collisions += 1

    def distance_mm(self, bearing):
        """What the sensor reads pointing 'bearing' degrees right of ahead (a 12-degree beam)."""
        heading = math.radians(self.heading)
        sx, sy = self.x + 8 * math.cos(heading), self.y + 8 * math.sin(heading)
        best = 230.0
        for spread in (-6, -3, 0, 3, 6):
            angle = heading + math.radians(bearing + spread)
            dx, dy = math.cos(angle), math.sin(angle)
            for x, y, radius in self.obstacles:
                along = (x - sx) * dx + (y - sy) * dy
                off2 = (x - sx) ** 2 + (y - sy) ** 2 - along ** 2
                if along > 0 and off2 < radius ** 2:
                    best = min(best, max(0.0, along - math.sqrt(radius ** 2 - off2)))
        return int(best * 10)

    # ---------- sensor ----------
    def read(self, timeout_s):
        self.sleep(0.03)
        return self.distance_mm(0), self.now

    def look(self, angles):
        self.sleep(0.15 * len(angles))
        return {a: self.distance_mm(90 - a) for a in angles}

    # ---------- drive ----------
    def _wheels(self, left_cm, right_cm):
        self.left += left_cm / CM_PER_DEG
        self.right += right_cm / CM_PER_DEG
        # what the floor actually does differs a little from what the wheels did
        left_cm *= 1 - self.slip * self.random.random()
        right_cm *= 1 - self.slip * self.random.random()
        turned = (left_cm - right_cm) / 11.7
        angle = math.radians(self.heading) + turned / 2
        self.x += (left_cm + right_cm) / 2 * math.cos(angle)
        self.y += (left_cm + right_cm) / 2 * math.sin(angle)
        self.heading += math.degrees(turned)
        self._touch()

    def begin(self):
        self.steer = 0.0

    def step(self, error_deg=0.0):
        # as in hardware.Drive: 'steer' is how far one wheel is set ahead of the other
        before, self.steer = self.steer, max(-45, min(45, self.steer + 0.25 * error_deg))
        bend = (self.steer - before) * CM_PER_DEG
        self._wheels(0.4 + bend, 0.4 - bend)

    def stop(self):
        pass

    def position_cm(self):
        return (self.left + self.right) / 2 * CM_PER_DEG

    def turn(self, degrees, tick=None):
        for _ in range(10):
            arc = math.radians(degrees / 10) * 11.7 / 2
            self._wheels(arc, -arc)
            self.sleep(0.1)
            if tick:
                tick()

    def back(self, cm, tick=None):
        for _ in range(10):
            self._wheels(-cm / 10, -cm / 10)
            self.sleep(0.1)
            if tick:
                tick()


def navigator(room, **kwargs):
    states = []
    robot = nav.Navigator(room, room, room.pose, room.sync, lambda s, d="": states.append(s),
                          clock=room.clock, sleep=room.sleep, **kwargs)
    return robot, states
