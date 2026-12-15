"""The mapped corridor, simulated, with everything that makes the real one harder than the map:
walls a few centimetres off, the robot set down slightly wrong, wheels that slip, a wide noisy
beam, and objects and people in the way."""
import copy
import json
import math
import random
from pathlib import Path

import sim
from aura import odometry, track, tracknav

DATA = json.loads((Path(track.__file__).with_name("track.json")).read_text())
RADIUS = 8.0            # the robot, seen from above
BEAM = (-11, -7, -3, 0, 3, 7, 11)


class TrackRoom(sim.Room):
    def __init__(self, seed=1, wall_error=3.0, place_error=4.0, turn_error=6.0, slip=0.02,
                 noise=1.0, objects=()):
        super().__init__(objects, seed=seed, slip=slip)
        r = random.Random(seed + 1000)
        self.believed = track.Track(DATA).home()
        real = copy.deepcopy(self.believed._data)
        real["floor"] = [(x + r.uniform(-wall_error, wall_error), y + r.uniform(-wall_error, wall_error))
                         for x, y in real["floor"]]
        self.real = track.Track(real)
        self.x, self.y = r.uniform(-place_error, place_error), r.uniform(-place_error, place_error)
        self.heading = r.uniform(-turn_error, turn_error)
        self.noise, self.worst, self.touches, self._in_touch = noise, math.inf, 0, False
        self.walls = self.real.walls()
        self.pose = odometry.Pose()
        self.pose.update(0, 0, self.heading % 360)

    def distance_mm(self, bearing):
        heading = math.radians(self.heading)
        sx, sy = self.x + 8 * math.cos(heading), self.y + 8 * math.sin(heading)
        best = 230.0
        for spread in BEAM:
            angle = heading + math.radians(bearing + spread)
            dx, dy = math.cos(angle), math.sin(angle)
            for index, ((ax, ay), (bx, by)) in enumerate(self.walls):
                ex, ey = bx - ax, by - ay
                cross = dx * ey - dy * ex
                if abs(cross) < 1e-9:
                    continue
                along = ((ax - sx) * ey - (ay - sy) * ex) / cross
                across = ((ax - sx) * dy - (ay - sy) * dx) / cross
                if 0 <= along < best and 0 <= across <= 1:
                    # as seen on the robot: black things and shallow angles are often missed
                    faint = 0.6 if index in self.believed.dim else 0.0
                    if abs(cross) / math.hypot(ex, ey) < 0.4:
                        faint = max(faint, 0.6)
                    if self.random.random() >= faint:
                        best = along
            for x, y, radius in self.obstacles:
                a = (x - sx) * dx + (y - sy) * dy
                off2 = (x - sx) ** 2 + (y - sy) ** 2 - a * a
                if a > 0 and off2 < radius ** 2:
                    best = min(best, max(0.0, a - math.sqrt(radius ** 2 - off2)))
        return int(max(0.0, best + self.random.gauss(0, self.noise / 2)) * 10)

    def _touch(self):
        gap = self.real.clearance(self.x, self.y) - RADIUS
        for x, y, radius in self.obstacles:
            gap = min(gap, math.hypot(x - self.x, y - self.y) - radius - RADIUS)
        self.worst = min(self.worst, gap)
        if gap < -1.0 and not self._in_touch:
            self.touches += 1
        self._in_touch = gap < -1.0

    def position_error(self):
        """How far the robot's idea of where it is differs from the truth."""
        return math.hypot(self.pose.x - self.x, self.pose.y - self.y)


def navigator(room, **kwargs):
    states = []
    robot = tracknav.TrackNavigator(room, room, room.pose, room.sync, lambda s, d="": states.append(s),
                                    clock=room.clock, sleep=room.sleep, track=room.believed, **kwargs)
    robot.log = lambda text: None
    return robot, states
