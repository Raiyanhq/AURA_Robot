"""Where things are, and how to get past them. Plain Python, no hardware.

World coordinates in cm: x ahead of the start, y to its right.
"""
import heapq
import math

CELL = 5.0
LETHAL_CM = 13.0        # the robot's centre never plans closer than this to anything
SOFT_CM = 25.0          # and prefers to stay this far when there is room
ESCAPE_CM = 19.0        # a robot already squeezed in may still plan its way out


def cell(x, y):
    return int(round(x / CELL)), int(round(y / CELL))


class Map:
    """Cells that sensor readings have hit. A later ray passing through one removes it."""

    def __init__(self):
        self.cells = {}                 # (i, j) -> [score, last seen]

    def hit(self, x, y, now, weight=2):
        entry = self.cells.setdefault(cell(x, y), [0, now])
        entry[0], entry[1] = min(6, entry[0] + weight), now

    def clear(self, x0, y0, x1, y1):
        """A ray from 0 to 1 saw nothing on the way (the last bit is left alone)."""
        length = math.hypot(x1 - x0, y1 - y0) - 8
        seen = set()
        for step in range(int(max(0, length) / (CELL / 2)) + 1):
            f = step * (CELL / 2) / max(1e-9, length + 8)
            seen.add(cell(x0 + (x1 - x0) * f, y0 + (y1 - y0) * f))
        for key in seen:
            entry = self.cells.get(key)
            if entry:
                entry[0] -= 1
                if entry[0] <= 0:
                    del self.cells[key]

    def forget(self, before):
        """Drop whatever has not been seen since 'before': it may have moved away."""
        for key in [k for k, (_, seen) in self.cells.items() if seen < before]:
            del self.cells[key]

    def forget_ahead(self, x, y, heading, half_angle=45.0, reach=120.0):
        """Drop what lies in front, so the next look maps only what is there now."""
        for i, j in list(self.cells):
            dx, dy = i * CELL - x, j * CELL - y
            off = (math.degrees(math.atan2(dy, dx)) - heading + 180) % 360 - 180
            if math.hypot(dx, dy) <= reach and abs(off) <= half_angle:
                del self.cells[(i, j)]

    def points(self):
        return [(i * CELL, j * CELL) for (i, j), (score, _) in list(self.cells.items()) if score >= 2]

    def nearest(self, x, y):
        return min((math.hypot(px - x, py - y) for px, py in self.points()), default=math.inf)


def _costs(obstacles):
    costs, reach = {}, int(SOFT_CM / CELL) + 1
    for ox, oy in obstacles:
        ci, cj = cell(ox, oy)
        for i in range(ci - reach, ci + reach + 1):
            for j in range(cj - reach, cj + reach + 1):
                d = math.hypot(i * CELL - ox, j * CELL - oy)
                if d < SOFT_CM:
                    cost = math.inf if d < LETHAL_CM else 4.0 * (SOFT_CM - d) / (SOFT_CM - LETHAL_CM)
                    if cost > costs.get((i, j), 0):
                        costs[(i, j)] = cost
    return costs


def clear_line(a, b, costs, limit=math.inf):
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    for step in range(int(length / (CELL / 2)) + 2):
        f = min(1.0, step * (CELL / 2) / max(1e-9, length))
        cost = costs.get(cell(a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f), 0)
        if cost == math.inf or cost > limit:
            return False
    return True


def segment_clear(a, b, obstacles):
    """Is it still safe to drive straight from a to b? Ignores what is right beside the start."""
    far = [(x, y) for x, y in obstacles if math.hypot(x - a[0], y - a[1]) >= LETHAL_CM]
    return clear_line(a, b, _costs(far))


def path_clear(path, obstacles):
    """Is every part of a path still safe to drive?"""
    if not segment_clear(path[0], path[1], obstacles):
        return False
    costs = _costs(obstacles)
    return all(clear_line(a, b, costs) for a, b in zip(path[1:], path[2:]))


def plan(start, goal, obstacles, bounds, near_goal_cm=30.0):
    """A list of points from start to goal that stays clear of obstacles, or None.

    If the goal itself is occupied, ends at the closest free spot within near_goal_cm.
    bounds is (x_min, x_max, y_min, y_max).
    """
    costs = _costs(obstacles)
    begin, end = cell(*start), cell(*goal)

    def cost_of(key):
        value = costs.get(key, 0)
        if value == math.inf and math.hypot(key[0] * CELL - start[0], key[1] * CELL - start[1]) < ESCAPE_CM:
            return 25.0                 # allowed, but only to get out
        return value

    if costs.get(end) == math.inf:
        reach = int(near_goal_cm / CELL)
        free = [(math.hypot(i, j), (end[0] + i, end[1] + j))
                for i in range(-reach, reach + 1) for j in range(-reach, reach + 1)
                if math.hypot(i, j) <= reach and costs.get((end[0] + i, end[1] + j), 0) != math.inf]
        if not free:
            return None
        end = min(free)[1]
        goal = (end[0] * CELL, end[1] * CELL)

    low_i, high_i = int(bounds[0] / CELL), int(bounds[1] / CELL)
    low_j, high_j = int(bounds[2] / CELL), int(bounds[3] / CELL)
    frontier, came, best = [(0.0, begin)], {begin: None}, {begin: 0.0}
    while frontier:
        _, here = heapq.heappop(frontier)
        if here == end:
            break
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            there = (here[0] + di, here[1] + dj)
            if not (low_i <= there[0] <= high_i and low_j <= there[1] <= high_j):
                continue
            penalty = cost_of(there)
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
    points = [start] + [(i * CELL, j * CELL) for i, j in cells[::-1][1:-1]] + [goal]

    escape = {key: cost_of(key) for key in costs}
    smooth, at = [points[0]], 0
    while at < len(points) - 1:         # pull the path straight wherever that stays clear
        ahead = len(points) - 1
        while ahead > at + 1 and not clear_line(        # no worse than the route it replaces
                points[at], points[ahead], escape,
                max([2.0] + [escape.get(cell(*p), 0) for p in points[at:ahead + 1]])):
            ahead -= 1
        smooth.append(points[ahead])
        at = ahead
    return smooth


def length(path):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[1:]))
