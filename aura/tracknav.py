"""Navigation on the known track (track.json).

The walls are fixed and never forgotten. Only readings that no wall explains become objects.
Every short stretch the robot stops, looks around, corrects its position from the walls and
plans again. It waits for people, goes round what stays, and asks for room if the way is shut.
"""
import math

from . import gridmap, odometry, safety, track as tracks
from .nav import FULL, GiveUp, Limits, Navigator

WALL_TOL_CM = 7.0       # a hit this close to a wall is the wall (the map is not exact)
NEARER_CM = 7.0         # and an object reads at least this much closer than the wall would
STRIDE_CM = 35.0        # drive at most this far before looking again
TIGHT_STRIDE_CM = 18.0  # and less where the walls are close, to stay in the middle
START_FIT = 0.55        # share of readings the walls must explain before it sets off
LOST_AFTER = 6          # this many looks in a row that fit no wall: stop
SURE_CM = 35.0          # an object seen this close counts at once; farther needs a second sighting
ROOM_TO_TURN_CM = 13.0


class TrackNavigator(Navigator):
    def __init__(self, *args, track, **kwargs):
        kwargs.setdefault("limits", Limits(arrive_cm=7.0, stop_cm=13.0, map_range_cm=70.0, leg_max_s=600.0))
        super().__init__(*args, **kwargs)
        self.track, self.misses = track, 0
        self.log = lambda text: print(text, flush=True)

    # ---------- sensing ----------
    def _unexplained(self, bearing, cm):
        """The world point of this reading if it is an object, else None."""
        if cm >= self.limits.map_range_cm:
            return None
        _, end = self._place(bearing, cm)
        if self.track.clearance(*end) < WALL_TOL_CM:
            return None
        if cm > self.track.expected(self.pose.x, self.pose.y, self.pose.heading, bearing) - NEARER_CM:
            return None
        return end

    def mark(self, bearing, cm, weight=2):
        reach = min(cm, self.limits.map_range_cm)
        for spread in (-6.0, 0.0, 6.0):
            self.map.clear(*self._place(bearing, reach)[0], *self._place(bearing + spread, reach)[1])
        end = self._unexplained(bearing, cm)
        if end:
            self.map.hit(*end, self.clock(), weight if cm <= SURE_CM else 1)

    def look_around(self, turns=(0,), angles=FULL):
        """Sweep the sensor, facing each of 'turns' from here. Returns (turned, bearing, cm)."""
        start, readings = self.pose.heading, []
        look = getattr(self.sensor, "look", None)
        for offset in turns:
            if offset:
                self.face(start + offset)
            self.drive.stop()
            found = (look(angles=angles) or {}) if look else {}
            self.sync()
            turned = odometry.normalise(self.pose.heading - start)
            readings += [(turned, 90 - a, mm / 10) for a, mm in found.items()
                         if isinstance(mm, int) and mm >= 0]
            self.check()
        return readings, start

    def relocate(self, turns=(0,), window_cm=8.0, window_deg=7.0, needed=0.45):
        """Look, correct the position from the walls, then put what is left on the object map."""
        readings, start = self.look_around(turns)
        self.log(f"look at x={self.pose.x:.0f} y={self.pose.y:.0f} heading={start:.0f}: "
                 + " ".join(f"{odometry.normalise(t + b):.0f}:{cm:.0f}" for t, b, cm in readings))
        now = self.pose.heading
        base = (self.pose.x, self.pose.y, start)
        self.track.last_fit = 0.0
        found = self.track.locate(base, readings, window_cm, window_deg, needed)
        if len(turns) > 1:
            self.log(f"{self.track.last_fit:.0%} of readings fit the map")
        if found:
            dx, dy, da = found[0] - base[0], found[1] - base[1], found[2] - start
            if math.hypot(dx, dy) > 1 or abs(da) > 1:
                self.log(f"position corrected by x={dx:+.0f} y={dy:+.0f} heading={da:+.0f}")
            self.pose.x, self.pose.y, self.pose.heading = found[0], found[1], now + da
        self.last_look = (base, readings, getattr(self.track, "last_fit", 0.0))
        if found:
            self.misses = 0
        elif len(readings) >= 8:
            self.misses += 1
            self.log(f"these readings do not fit the map ({self.misses} in a row)")
        kept = self.pose.heading
        for turned, bearing, cm in readings:            # as seen from where it really stood
            self.pose.heading = kept - odometry.normalise(now - start) + turned
            self.mark(bearing, cm)
        self.pose.heading = kept
        return bool(found)

    def back(self, cm):
        """Reverse, but only as far as the map says there is floor behind."""
        a = math.radians(self.pose.heading)
        while cm >= 2 and self.track.clearance(self.pose.x - cm * math.cos(a),
                                               self.pose.y - cm * math.sin(a)) < 9:
            cm -= 2
        if cm >= 2:
            super().back(cm)

    # ---------- planning ----------
    def plan(self):
        here = (self.pose.x, self.pose.y)
        self.map.forget(self.clock() - self.limits.forget_s)
        objects = self.obstacles(camera=False)
        for wall, gap in ((tracks.MIN_CLEAR_CM, tracks.OBJECT_CLEAR_CM), (9.0, 10.0), (7.5, 9.0)):
            path = self.track.route(here, self.goal, objects, min_clear=wall, object_clear=gap)
            if path:
                self.doubtful = False
                return path
        # What has been seen closes the way. It may be wrong, or gone: go and see, carefully.
        self.doubtful = True
        return self.track.route(here, self.goal) if self.blocks < 3 else None

    def distance_to(self, start, goal):
        path = self.track.route(start, goal)
        return gridmap.length(path) if path else math.dist(start, goal)

    # ---------- driving ----------
    def _drive_to(self, target, detouring):
        """Drive straight to target. Returns 'reached', 'blocked' or 'stalled'."""
        limits = self.limits
        aim = self._direction(target)
        sx, sy, length = self.pose.x, self.pose.y, self._distance(target)
        ux, uy = math.cos(math.radians(aim)), math.sin(math.radians(aim))
        self.tell("DETOUR" if detouring else "MOVING", "")
        self.drive.begin()
        start = self.drive.position_cm()
        best, best_at, near = 0.0, self.clock(), 0
        try:
            while True:
                ahead = self.read()
                left = self._distance(target) * math.cos(math.radians(self._direction(target) - aim))
                if left <= 3:
                    return "reached"
                if ahead <= 4:                          # about to touch: stop, whatever it is
                    return "reached" if left <= 8 else "blocked"
                # an object (not a wall) close enough to be where the robot is about to be
                in_way = (ahead <= limits.stop_cm and ahead + limits.sensor_ahead_cm - left < 9
                          and self._unexplained(0.0, ahead) is not None)
                near = near + 1 if in_way else 0
                if near >= 2:
                    return "blocked"
                done = self.drive.position_cm() - start
                if done >= best + 0.5:
                    best, best_at = done, self.clock()
                elif self.clock() - best_at > limits.stall_s:
                    return "stalled"
                # steer back onto the planned line, not just towards its far end
                along = (self.pose.x - sx) * ux + (self.pose.y - sy) * uy + 10.0
                wanted = self._direction((sx + ux * along, sy + uy * along)) if along < length else aim
                self.drive.step(odometry.normalise(wanted - self.pose.heading))
                self.remaining_cm = self._distance(target) + self.after_target
                self.sleep(limits.period_s)
        finally:
            self.drive.stop()

    def _wait_for_way(self, person):
        """Something is right ahead: give it a chance to move on."""
        limits = self.limits
        self.tell("WAITING", "person" if person else "object")
        until = self.clock() + (limits.person_wait_s if person else limits.object_wait_s)
        clear = 0
        while self.clock() < until:
            clear = clear + 1 if self.read() > limits.stop_cm + 6 else 0
            if clear >= 3:
                return True
            self.sleep(0.1)
        return False

    def _no_way(self, since):
        """No route past what has been seen: ask for room, then look afresh."""
        limits = self.limits
        self.drive.stop()
        self.tell("HELP" if self.clock() - since > limits.help_after_s else "BLOCKED", "")
        until = self.clock() + limits.make_way_wait_s
        while self.clock() < until:
            self.check()
            self.sleep(0.1)
        self.map.cells.clear()
        self.seen_by_camera = []
        self.blocks = 0
        self.tell("LOOKING", "")
        self.relocate()

    # ---------- a journey ----------
    def go(self, goal):
        """Returns 'arrived' or the reason it could not."""
        limits = self.limits
        self.goal, self.after_target, self.blocks, self.doubtful = goal, 0.0, 0, False
        self.deadline = self.clock() + limits.leg_max_s
        stalls, blocked_since, looked_at = 0, None, None
        stuck = None                                    # (x, y, since, times) of the last hold-up
        try:
            self.sync()
            while True:
                self.read()
                if self._distance(goal) <= limits.arrive_cm:
                    return "arrived"
                here = (self.pose.x, self.pose.y)
                if looked_at is None or math.dist(here, looked_at[:2]) > 12 or \
                        abs(odometry.normalise(self.pose.heading - looked_at[2])) > 25:
                    self.relocate()
                    if self.misses >= LOST_AFTER:
                        raise GiveUp("I have lost my place, please help")
                    looked_at = (self.pose.x, self.pose.y, self.pose.heading)
                    continue
                path = self.plan()
                if path is None:
                    blocked_since = self.clock() if blocked_since is None else blocked_since
                    self._no_way(blocked_since)
                    looked_at = None
                    continue
                blocked_since = None
                if self._distance(path[-1]) <= limits.arrive_cm:
                    if self._distance(goal) <= limits.goal_ok_cm:
                        return "arrived"
                    self._no_way(self.clock())          # something is standing on the spot
                    looked_at = None
                    continue
                index = 1
                while index < len(path) - 1 and self._distance(path[index]) <= limits.arrive_cm:
                    index += 1
                target = path[index]
                self.after_target = gridmap.length(path[index:])
                far = self._distance(target)
                tight = self.track.clearance(*here) < 14
                stride = TIGHT_STRIDE_CM if tight else STRIDE_CM
                if far > stride + 6:                    # one stride, then look again
                    target = (self.pose.x + (target[0] - self.pose.x) * stride / far,
                              self.pose.y + (target[1] - self.pose.y) * stride / far)
                    self.after_target += far - stride
                self.remaining_cm = self._distance(target) + self.after_target
                turn = odometry.normalise(self._direction(target) - self.pose.heading)
                if abs(turn) > 4:
                    self.face(self._direction(target))
                    if abs(turn) > 25:
                        continue                        # a new view: look before moving
                direct = math.dist(here, goal)
                detouring = self.map.points() != [] and self.remaining_cm > direct + 15
                outcome = self._drive_to(target, detouring)
                if outcome == "reached":
                    if not self.doubtful:
                        self.blocks = 0
                    looked_at = None
                    continue
                if outcome == "blocked":
                    if self._wait_for_way(self.person_near()):
                        continue
                    self.blocks += 1
                    if stuck is None or math.dist(stuck[:2], (self.pose.x, self.pose.y)) > 12:
                        stuck = (self.pose.x, self.pose.y, self.clock(), 0)
                    stuck = stuck[:3] + (stuck[3] + 1,)
                    if self.clock() - stuck[2] > limits.help_after_s:
                        raise GiveUp("something is in my way, please help")
                    if stuck[3] % 2 == 0:               # waiting here is not working: step back
                        self.back(10.0)
                    ahead = self.read()
                    end = self._unexplained(0.0, ahead)
                    if end:
                        self.map.hit(*end, self.clock(), 4)
                    if ahead < 9:
                        self.back(8.0)
                else:
                    stalls += 1
                    if stalls >= 4:
                        raise GiveUp("my wheels are blocked, please help")
                    self.back(8.0)
                self.tell("LOOKING", "")
                looked_at = None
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

    # ---------- at home ----------
    def prepare(self):
        """Before setting off: find out exactly where it was put down."""
        self.tell("LOOKING", "start")
        self.sync()
        turns = (0, 90, 180, -90) if self.track.clearance(self.pose.x, self.pose.y) >= ROOM_TO_TURN_CM else (0,)
        found = self.relocate(turns, window_cm=12.0, window_deg=12.0, needed=START_FIT)
        if not found:
            raise GiveUp("I am not on my start spot, please help")
        base, readings, fit = self.last_look
        ahead = [cm for turned, bearing, cm in readings if abs(odometry.normalise(turned + bearing)) <= 10]
        if ahead and max(ahead) < self.track.lane_cm:   # the long way out must be in front
            raise GiveUp("I am facing the wrong way, please help")
        for quarter in (90.0, 180.0, 270.0):            # would it fit better turned round?
            self.track.last_fit = 0.0
            self.track.locate((base[0], base[1], base[2] + quarter), readings, 12.0, 12.0, 0.0)
            if self.track.last_fit > fit + 0.08:
                self.log(f"fits better turned {quarter:.0f} degrees: {self.track.last_fit:.0%} against {fit:.0%}")
                raise GiveUp("I am facing the wrong way, please help")
        self.face(0.0)
        self.log(f"start position x={self.pose.x:.0f} y={self.pose.y:.0f}")

    def settle(self):
        """Back home: check the position against the walls and put right what is left over."""
        self.map.cells.clear()
        if self.track.clearance(self.pose.x, self.pose.y) >= ROOM_TO_TURN_CM:
            self.relocate((0, 90, 180, -90))
        if self._distance((0.0, 0.0)) > 6:
            self.go((0.0, 0.0))
        self.face(0.0)
        self.relocate()
        self.face(0.0)
