"""The known corridor: its floor outline, routes that stay on it, and finding yourself in it.

No hardware imports.

Map coordinates in cm, as in track.json: x towards the door with blinds, y to the right of that.
"""
import heapq
import json
import math
from pathlib import Path

import numpy as np

CELL = 2.5
OBJECT_CLEAR_CM = 11.0  # robot centre to the nearest point seen on an object
ESCAPE_CM = 14.0        # inside this distance of the start, a squeezed robot may plan its way out
SENSOR_AHEAD_CM = 8.0   # the range sensor sits this far in front of the wheel axis
BEAM_DEG = (-8.0, -4.0, 0.0, 4.0, 8.0)     # the beam is wide: it reports the nearest thing inside it
SHALLOW = 0.45          # sine of the angle below which a surface may not be seen
TRUST_CM = 140.0        # range readings beyond this say little about position
MIN_CLEAR_CM = 10.0     # robot centre never closer to a wall than this
COMFORT_CM = 20.0       # and keeps this far where the passage is wide enough
TIGHT_CM = 12.5         # below this every centimetre counts


class Track:
    def __init__(self, data):
        self.floor = [tuple(p) for p in data["floor"]]
        self.labels = data.get("labels", [])
        self.dim = set(data.get("dim", []))     # walls the sensor often misses (black)
        self.start = tuple(data["start"]["at"])
        self.facing = data["start"]["facing_deg"]
        self.lane_cm = data["start"].get("lane_cm", 0)     # it starts with this much clear ahead
        self.rooms = {name: tuple(room["at"]) for name, room in data["rooms"].items()}
        self.names = {name: room["name"] for name, room in data["rooms"].items()}
        self.legs = {name: room["legs"] for name, room in data["rooms"].items() if "legs" in room}
        self._data, self._clear = data, {}

    @classmethod
    def load(cls, path=Path(__file__).with_name("track.json")):
        return cls(json.loads(Path(path).read_text()))

    def home(self):
        """The same track measured from the start, x the way the robot faces there."""
        sx, sy = self.start
        a = math.radians(self.facing)

        def move(p):
            dx, dy = p[0] - sx, p[1] - sy
            return (dx * math.cos(a) + dy * math.sin(a), -dx * math.sin(a) + dy * math.cos(a))

        data = dict(self._data, floor=[move(p) for p in self.floor], start={"at": [0, 0], "facing_deg": 0, "lane_cm": self.lane_cm},
                    rooms={n: dict(self._data["rooms"][n], at=move(p)) for n, p in self.rooms.items()})
        return Track(data)

    def walls(self):
        return list(zip(self.floor, self.floor[1:] + self.floor[:1]))

    def inside(self, x, y):
        crossed = False
        for (ax, ay), (bx, by) in self.walls():
            if (ay > y) != (by > y) and x < ax + (y - ay) / (by - ay) * (bx - ax):
                crossed = not crossed
        return crossed

    def clearance(self, x, y):
        """Distance to the nearest wall; negative when off the floor."""
        nearest = math.inf
        for (ax, ay), (bx, by) in self.walls():
            dx, dy = bx - ax, by - ay
            f = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
            nearest = min(nearest, math.hypot(x - ax - f * dx, y - ay - f * dy))
        return nearest if self.inside(x, y) else -nearest

    def _cell_clearance(self, key):
        value = self._clear.get(key)
        if value is None:
            value = self._clear[key] = self.clearance(key[0] * CELL, key[1] * CELL)
        return value

    def route(self, start, goal, objects=(), min_clear=MIN_CLEAR_CM, object_clear=OBJECT_CLEAR_CM):
        """Points from start to goal along the floor, round any objects, or None.

        If the goal itself is taken, ends at the closest free spot within 20 cm of it.
        """
        near, reach = {}, int((object_clear + 6) / CELL) + 1
        for ox, oy in objects:
            ci, cj = round(ox / CELL), round(oy / CELL)
            for i in range(ci - reach, ci + reach + 1):
                for j in range(cj - reach, cj + reach + 1):
                    d = math.hypot(i * CELL - ox, j * CELL - oy)
                    if d < near.get((i, j), math.inf):
                        near[(i, j)] = d

        def cell(p):
            return round(p[0] / CELL), round(p[1] / CELL)

        begin, known = cell(start), {}

        def cost(key):
            value = known.get(key)
            if value is None:
                value = known[key] = price(key)
            return value

        def price(key):
            wall = self._cell_clearance(key)
            gap = near.get(key, math.inf)
            if wall < min_clear or gap < object_clear:
                out = math.hypot(key[0] * CELL - start[0], key[1] * CELL - start[1]) < ESCAPE_CM
                return 25.0 if out and wall > 3 and gap > 6 else math.inf
            return (4.0 * max(0.0, COMFORT_CM - wall) / (COMFORT_CM - min_clear)
                    + 6.0 * max(0.0, TIGHT_CM - wall)          # in a gap, hold the middle
                    + 3.0 * max(0.0, object_clear + 6 - gap) / 6)

        end = cell(goal)
        if cost(end) == math.inf:
            r = int(20 / CELL)
            free = [(math.hypot(i, j), (end[0] + i, end[1] + j)) for i in range(-r, r + 1)
                    for j in range(-r, r + 1) if cost((end[0] + i, end[1] + j)) != math.inf]
            if not free or min(free)[0] * CELL > 20:
                return None
            end = min(free)[1]
            goal = (end[0] * CELL, end[1] * CELL)
        frontier, came, best = [(0.0, begin)], {begin: None}, {begin: 0.0}
        while frontier:
            _, here = heapq.heappop(frontier)
            if here == end:
                break
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                there = (here[0] + di, here[1] + dj)
                penalty = cost(there)
                if penalty == math.inf:
                    continue
                total = best[here] + math.hypot(di, dj) * (1 + penalty)
                if total < best.get(there, math.inf):
                    best[there], came[there] = total, here
                    heapq.heappush(frontier, (total + math.hypot(end[0] - there[0], end[1] - there[1]), there))
        if end not in came:
            return None
        cells, here = [], end
        while here is not None:
            cells.append(here)
            here = came[here]
        cells = cells[::-1]
        points = [start] + [(i * CELL, j * CELL) for i, j in cells[1:-1]] + [goal]
        costs = [cost(c) for c in cells[:len(points)]] + [0.0] * (len(points) - len(cells))
        costs[0] = min(costs[0], 25.0)      # it may start closer than it would ever plan to

        def line_costs(a, b):
            steps = int(math.hypot(b[0] - a[0], b[1] - a[1]) / CELL) + 1
            return [cost(cell((a[0] + (b[0] - a[0]) * k / steps, a[1] + (b[1] - a[1]) * k / steps)))
                    for k in range(steps + 1)]

        def as_good(a, b, replaced):    # no tighter at its worst, nor on the whole
            line = line_costs(a, b)
            if math.inf in line[1:]:    # never through a wall or an object
                return False
            line[0] = min(line[0], replaced[0])
            return (max(line) <= max(replaced) + 0.1
                    and sum(line) / len(line) <= sum(replaced) / len(replaced) + 0.1)

        smooth, at = [points[0]], 0
        while at < len(points) - 1:     # straighten, staying as far from things as the route did
            ahead = len(points) - 1
            while ahead > at + 1 and not as_good(points[at], points[ahead], costs[at:ahead + 1]):
                ahead -= 1
            smooth.append(points[ahead])
            at = ahead
        return smooth

    def expected(self, x, y, heading, bearing):
        """What the sensor should read here with nothing but the walls, in cm."""
        return float(self._expected(np.array([x]), np.array([y]), np.array([heading]),
                                    np.array([0.0]), np.array([bearing]))[0, 0])

    def _expected(self, x, y, heading, turned, bearing, both=False):
        """Expected readings for every pose (x, y, heading) and every reading (turned, bearing)."""
        face = np.radians(heading[:, None] + turned[None, :])           # pose, reading
        sx = x[:, None] + SENSOR_AHEAD_CM * np.cos(face)
        sy = y[:, None] + SENSOR_AHEAD_CM * np.sin(face)
        ray = face[:, :, None] + np.radians(bearing[None, :, None] + np.array(BEAM_DEG)[None, None, :])
        dx, dy = np.cos(ray)[..., None], np.sin(ray)[..., None]         # pose, reading, beam, 1
        a = np.array(self.floor, float)
        e = np.roll(a, -1, axis=0) - a
        wx, wy = a[:, 0] - sx[:, :, None, None], a[:, 1] - sy[:, :, None, None]
        cross = dx * e[:, 1] - dy * e[:, 0]
        cross = np.where(np.abs(cross) < 1e-9, 1e-9, cross)
        along = (wx * e[:, 1] - wy * e[:, 0]) / cross
        across = (wx * dy - wy * dx) / cross
        hit = np.where((along >= 0) & (across >= 0) & (across <= 1), along, 1000.0)
        # a surface met at a shallow angle often sends nothing back, and the sensor reads past it
        square = np.abs(cross) / np.hypot(e[:, 0], e[:, 1]) >= SHALLOW
        square = square & np.array([i not in self.dim for i in range(len(a))])
        nearest = hit.min(axis=(2, 3))
        if not both:
            return nearest
        return nearest, np.where(square, hit, 1000.0).min(axis=(2, 3))

    def locate(self, pose, readings, window_cm=10.0, window_deg=8.0, needed=0.45):
        """Where the robot must be for these readings to fit the walls.

        pose is (x, y, heading) as believed; readings are (turned, bearing, cm) taken from that
        spot. Returns the corrected (x, y, heading), or None if the walls do not settle it.
        Readings that fit no wall (objects, people) are given little weight.
        """
        use = [r for r in readings if 3 <= r[2] <= TRUST_CM]
        if len(use) < 5:
            return None
        turned, bearing, cm = (np.array(v, float) for v in zip(*use))

        def score(dx, dy, da):
            def part(i):
                near, solid = self._expected(pose[0] + dx[i:i + 64], pose[1] + dy[i:i + 64],
                                             pose[2] + da[i:i + 64], turned, bearing, both=True)
                return np.where(np.abs(near - cm) <= np.abs(solid - cm), near, solid) - cm

            off = np.concatenate([part(i) for i in range(0, len(dx), 64)])
            cost = np.minimum(off ** 2, 64.0).sum(axis=1)
            cost += 30.0 * ((dx / window_cm) ** 2 + (dy / window_cm) ** 2 + (da / window_deg) ** 2)
            return cost, off

        def grid(centre, half, step):
            axes = [np.arange(c - h, c + h + 1e-6, s) for c, h, s in zip(centre, half, step)]
            return [g.ravel() for g in np.meshgrid(*axes, indexing="ij")]

        dx, dy, da = grid((0, 0, 0), (window_cm, window_cm, window_deg), (window_cm / 4,) * 2 + (window_deg / 4,))
        cost, _ = score(dx, dy, da)
        i = int(cost.argmin())
        dx, dy, da = grid((dx[i], dy[i], da[i]), (window_cm / 4,) * 2 + (window_deg / 4,), (max(0.8, window_cm / 14),) * 2 + (max(0.8, window_deg / 14),))
        cost, off = score(dx, dy, da)
        i = int(cost.argmin())
        fits = int((np.abs(off[i]) < 5).sum())
        self.last_fit = fits / len(use)     # share of readings that a wall explains
        if fits < max(5, needed * len(use)):
            return None
        found = (pose[0] + float(dx[i]), pose[1] + float(dy[i]), pose[2] + float(da[i]))
        return found if self.clearance(found[0], found[1]) > 5 else None

    def line_clearance(self, a, b):
        steps = int(math.hypot(b[0] - a[0], b[1] - a[1]) / CELL) + 1
        return min(self.clearance(a[0] + (b[0] - a[0]) * k / steps, a[1] + (b[1] - a[1]) * k / steps)
                   for k in range(steps + 1))
