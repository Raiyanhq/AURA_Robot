"""Guide the robot to a point: sense, map, plan, drive, and plan again when things change.

It does not give up at the first obstacle. It waits for people, looks around, routes past,
backs out of tight spots, asks for room, and only ends on a stop request, a sensor fault,
blocked wheels or a long time with no way through.
"""
import math
import time
from dataclasses import dataclass

from . import gridmap, odometry, safety

CORRIDOR = (60, 75, 105, 120, 90)                  # a glance either side of straight on
FULL = (80, 70, 60, 50, 40, 90, 100, 110, 120, 130, 140, 90)   # fine steps, to find gaps
CONE_DEG = 6.0                                      # half the width of the sensor's beam, at least
HALF_WIDTH_CM = 3.0


@dataclass
class Limits:
    stop_cm: float = 14.0           # stop for something this close to the sensor
    hard_stop_cm: float = 7.0
    sensor_ahead_cm: float = 8.0    # sensor position in front of the wheel axis
    map_range_cm: float = 80.0      # the beam is too wide to place anything farther than this
    arrive_cm: float = 7.0
    goal_ok_cm: float = 15.0        # further from the destination than this is not "arrived"
    long_way_cm: float = 50.0       # a route this much longer than direct gets a second look first
    near_cm: float = 60.0           # only say "excuse me" for something at least this close
    switch_cm: float = 25.0         # another route must be this much shorter to change over
    forget_s: float = 45.0          # what has not been sensed for this long may have walked away
    person_wait_s: float = 8.0
    object_wait_s: float = 1.5
    make_way_wait_s: float = 5.0
    help_after_s: float = 45.0
    leg_max_s: float = 300.0
    stall_s: float = 3.0
    glance_every_cm: float = 45.0
    backup_cm: float = 10.0
    margin_cm: float = 130.0        # how far off the direct line a route may wander
    period_s: float = 0.05
    read_timeout_s: float = 1.0
    max_age_s: float = 0.6


class GiveUp(Exception):
    pass


class Navigator:
    def __init__(self, sensor, drive, pose, sync, notify, clock=time.monotonic, sleep=time.sleep,
                 aborted=lambda: False, person_near=lambda: False, limits=None):
        self.sensor, self.drive, self.pose, self._sync = sensor, drive, pose, sync
        self.notify, self.clock, self.sleep = notify, clock, sleep
        self.aborted, self.person_near = aborted, person_near
        self.limits = limits or Limits()
        self.map = gridmap.Map()
        self.seen_by_camera = []        # [(x, y, expires)]
        self.remaining_cm = 0.0
        self.deadline = math.inf

    # ---------- sensing ----------
    def tell(self, state, detail=""):
        try:
            self.notify(state, detail)
        except Exception as error:
            print("notify failed:", error)

    def check(self):
        if self.aborted():
            raise safety.Aborted()
        if self.clock() >= self.deadline:
            raise GiveUp("could not find a way through, please help")

    def sync(self):
        self._sync()

    def _place(self, bearing, distance):
        """World point 'distance' from the sensor, 'bearing' degrees right of straight ahead."""
        heading = math.radians(self.pose.heading)
        sx = self.pose.x + self.limits.sensor_ahead_cm * math.cos(heading)
        sy = self.pose.y + self.limits.sensor_ahead_cm * math.sin(heading)
        angle = heading + math.radians(bearing)
        return (sx, sy), (sx + distance * math.cos(angle), sy + distance * math.sin(angle))

    def mark(self, bearing, cm, weight=2):
        reach = min(cm, self.limits.map_range_cm)
        origin, end = self._place(bearing, reach)
        # the whole beam is empty up to the reading, so clear its edges as well as its middle
        for spread in (-CONE_DEG, 0.0, CONE_DEG):
            self.map.clear(*origin, *self._place(bearing + spread, reach)[1])
        if cm < self.limits.map_range_cm:
            # but mark only a narrow patch: marking the full beam width closes real gaps
            half = math.degrees(math.atan2(HALF_WIDTH_CM, max(cm, 10.0)))
            for spread in (-half, 0.0, half):
                self.map.hit(*self._place(bearing + spread, cm)[1], self.clock(), weight)

    def read(self):
        """Distance straight ahead in cm, added to the map. A doubtful reading ends the run."""
        self.check()
        mm, read_at = self.sensor.read(self.limits.read_timeout_s)
        if isinstance(mm, bool) or not isinstance(mm, int) or mm < 0:
            raise GiveUp("distance sensor fault, please help")
        if self.clock() - read_at > self.limits.max_age_s:
            raise GiveUp("distance sensor is too slow, please help")
        self.sync()
        self.mark(0.0, mm / 10)
        return mm / 10

    def look(self, angles):
        """Sweep the sensor while standing still and map what it sees."""
        self.drive.stop()
        look = getattr(self.sensor, "look", None)
        if not look:
            return
        found = look(angles=angles) or {}
        self.sync()
        for angle, mm in found.items():
            if isinstance(mm, int) and mm >= 0:
                self.mark(90 - angle, mm / 10)          # low servo angles point right
        self.check()

    def camera_saw(self, objects, ttl_s=12.0):
        """objects: [(bearing right of ahead, distance cm)] from the camera."""
        expires = self.clock() + ttl_s
        kept = [p for p in self.seen_by_camera if p[2] > self.clock()]
        self.seen_by_camera = kept + [(*self._place(bearing, cm)[1], expires) for bearing, cm in objects]

    def obstacles(self, camera=True):
        seen = [(x, y) for x, y, until in self.seen_by_camera if until > self.clock()] if camera else []
        return self.map.points() + seen

    # ---------- moving ----------
    def face(self, heading):
        """Turn to a heading, checking the result and correcting it."""
        for _ in range(3):
            self.check()
            self.sync()
            error = odometry.normalise(heading - self.pose.heading)
            if abs(error) < 5:
                return
            self.drive.turn(error, tick=self.sync)
            self.sync()

    def back(self, cm):
        self.check()
        self.drive.back(cm, tick=self.sync)
        self.sync()

    def plan(self):
        here = (self.pose.x, self.pose.y)
        self.map.forget(self.clock() - self.limits.forget_s)
        path = gridmap.plan(here, self.goal, self.obstacles(), self.bounds)
        if path is None:            # the camera only estimates distances: do not let it wall us in
            path = gridmap.plan(here, self.goal, self.obstacles(camera=False), self.bounds)
        if path is None:
            return None
        # While still turning on the spot, stay with the side already chosen: swapping back and
        # forth gets nowhere. Once it has driven on, the route is planned freely again.
        ahead = [p for p in self.route if self._distance(p) > self.limits.arrive_cm]
        if ahead and self._distance(self.route_from) < 4:
            kept = [here] + ahead
            same_end = math.hypot(ahead[-1][0] - path[-1][0], ahead[-1][1] - path[-1][1]) < 10
            if (same_end and gridmap.length(kept) <= gridmap.length(path) + self.limits.switch_cm
                    and gridmap.path_clear(kept, self.obstacles())):
                return kept
        self.route, self.route_from = path[1:], here
        return path

    def _distance(self, point):
        return math.hypot(point[0] - self.pose.x, point[1] - self.pose.y)

    def _direction(self, point):
        return math.degrees(math.atan2(point[1] - self.pose.y, point[0] - self.pose.x))

    def _drive_to(self, target, detouring):
        """Drive straight to target. Returns 'reached', 'blocked', 'replan' or 'stalled'."""
        limits = self.limits
        aim = self._direction(target)
        self.tell("DETOUR" if detouring else "MOVING", "")
        self.drive.begin()
        start = self.drive.position_cm()
        best, best_at, glanced, checked = 0.0, self.clock(), 0.0, 0.0
        try:
            while True:
                ahead = self.read()
                left_to_go = self._distance(target) * math.cos(math.radians(self._direction(target) - aim))
                if left_to_go <= 3:
                    return "reached"
                # something close matters only if it sits where we are about to be
                if ahead <= limits.hard_stop_cm or (
                        ahead <= limits.stop_cm
                        and ahead + limits.sensor_ahead_cm - left_to_go < gridmap.LETHAL_CM):
                    return "blocked"
                done = self.drive.position_cm() - start
                if done >= best + 0.5:
                    best, best_at = done, self.clock()
                elif self.clock() - best_at > limits.stall_s:
                    return "stalled"
                if done - checked >= 6:
                    checked = done
                    if not gridmap.segment_clear((self.pose.x, self.pose.y), target, self.obstacles()):
                        return "replan"
                if done - glanced >= limits.glance_every_cm and left_to_go > 15:
                    glanced = done
                    self.look(CORRIDOR)
                    self.drive.begin()
                    start, best, checked, glanced = self.drive.position_cm(), 0.0, 0.0, 0.0
                    best_at = self.clock()
                wanted = self._direction(target) if left_to_go > 12 else aim
                self.drive.step(odometry.normalise(wanted - self.pose.heading))
                self.remaining_cm = self._distance(target) + self.after_target
                self.sleep(limits.period_s)
        finally:
            self.drive.stop()

    def _wait_for_room(self):
        """Something is right ahead. Give it a chance to move; if it stays, look around."""
        limits = self.limits
        person = self.person_near()
        self.tell("WAITING", "person" if person else "object")
        until = self.clock() + (limits.person_wait_s if person else limits.object_wait_s)
        clear = 0
        while self.clock() < until:
            clear = clear + 1 if self.read() > limits.stop_cm + 6 else 0
            if clear >= 3:
                return
            self.sleep(0.1)
        ahead = self.read()
        if ahead <= limits.stop_cm + 6:
            self.mark(0.0, ahead, weight=4)
        self.tell("LOOKING", "")
        self.look(FULL)
        if self.read() < 10:                    # too close to turn: retreat the way we came
            self.back(limits.backup_cm)

    def _pause_then_look(self, state, detail, seconds):
        """Stand still so people can pass, drop what was only just there, and look again."""
        self.drive.stop()
        self.tell(state, detail)
        until = self.clock() + seconds
        while self.clock() < until:
            self.check()
            self.sleep(0.1)
        self.map.forget_ahead(self.pose.x, self.pose.y, self.pose.heading)
        self.seen_by_camera = []
        self.look(FULL)

    def _search(self):
        """No route on the map: look in more directions, then ask for room and look again."""
        self.tell("LOOKING", "")
        if self.map.nearest(self.pose.x, self.pose.y) < 11:
            self.back(self.limits.backup_cm)
        start = self.pose.heading
        for offset in (-75, 75, 0):
            self.face(start + offset)
            self.look(FULL)
        if self.plan():
            return
        if self.blocked_since is None:
            self.blocked_since = self.clock()
        asked = self.clock() - self.blocked_since > self.limits.help_after_s
        self.tell("HELP" if asked else "BLOCKED", "")
        until = self.clock() + self.limits.make_way_wait_s
        while self.clock() < until:
            self.check()
            self.sleep(0.1)
        self.map.forget(self.clock() - self.limits.make_way_wait_s)     # they may have moved
        self.seen_by_camera = []
        self.look(FULL)

    def go(self, goal):
        """Returns 'arrived' or the reason it could not."""
        limits = self.limits
        self.goal, self.after_target, self.blocked_since = goal, 0.0, None
        self.route = []
        self.deadline = self.clock() + limits.leg_max_s
        self.sync()
        margin = limits.margin_cm
        self.bounds = (min(self.pose.x, goal[0]) - margin, max(self.pose.x, goal[0]) + margin,
                       min(self.pose.y, goal[1]) - margin, max(self.pose.y, goal[1]) + margin)
        stalls, fresh, started, doubted = 0, True, False, False
        try:
            while True:
                self.read()
                path = self.plan()
                if path is None:
                    self._search()
                    continue
                self.blocked_since = None
                long_way = gridmap.length(path) > self._distance(goal) + limits.long_way_cm
                if long_way and not doubted:    # probably someone passing: wait before going far
                    doubted = True
                    if self.person_near() and self.read() < limits.near_cm:
                        self._pause_then_look("WAITING", "person", limits.make_way_wait_s)
                    else:                       # nothing to announce: just check again
                        self._pause_then_look("LOOKING", "", 0.5)
                    continue
                doubted = long_way
                if self._distance(goal) <= limits.arrive_cm:
                    return "arrived"
                if self._distance(path[-1]) <= limits.arrive_cm:
                    if self._distance(goal) <= limits.goal_ok_cm:
                        return "arrived"
                    self._pause_then_look("BLOCKED", "", limits.make_way_wait_s)    # it is occupied
                    continue
                index = 1
                while index < len(path) - 1 and self._distance(path[index]) <= limits.arrive_cm:
                    index += 1
                target = path[index]
                self.after_target = gridmap.length(path[index:])
                self.remaining_cm = self._distance(target) + self.after_target
                turn = odometry.normalise(self._direction(target) - self.pose.heading)
                if abs(turn) > 5:
                    self.face(self._direction(target))
                    fresh = fresh or abs(turn) > 30
                    continue
                if fresh:                       # a new direction: check its edges first
                    fresh = False
                    self.look(CORRIDOR if started else FULL)   # setting off: look all round
                    continue
                started = True
                outcome = self._drive_to(target, detouring=len(path) > 2)
                if outcome in ("blocked", "stalled"):
                    self.route = []             # that way did not work: free to choose again
                if outcome == "blocked":
                    self._wait_for_room()
                    fresh = True
                elif outcome == "stalled":
                    stalls += 1
                    if stalls >= 3:
                        raise GiveUp("my wheels are blocked, please help")
                    self.back(limits.backup_cm)
                    self.mark(0.0, limits.backup_cm, weight=4)
                    fresh = True
        except GiveUp as stop:
            return str(stop)
        except safety.Aborted:
            return "stopped by operator"
        except safety.ReadTimeout:
            return "distance sensor timed out, please help"
        except Exception as error:
            return f"error: {type(error).__name__}: {error}"
        finally:
            self.drive.stop()
