"""Fixed routes between fixed points, going round whatever is put in the way.

track.json lists each room's legs, e.g. [["forward", 110], ["left"], ["forward", 65]].
["forward", null] means "to the next wall": its length is measured on the first trip, with
the way clear, and remembered. Every corner is a fixed point worked out from the legs, so
after a detour the robot steers for the next point rather than repeating a distance.
"""
import json
import math
import os
from pathlib import Path

from . import odometry, safety
from .nav import GiveUp, Navigator

STOP_CM = 9.0           # never drive closer than this to anything in front
NOTICE_CM = 20.0        # something this close, well before the corner, is in the way
NEAR_END_CM = 30.0      # this close to the end of a leg, what is in front is the wall it expects
WALL_SLACK_CM = 18.0    # an end wall can show up this much early; more than that is an object
OBJECT_WAIT_S = 2.0     # give it this long to move, then go round
TURN_GAP_CM = 20.0      # space needed in front to turn on the spot beside something
STEP_CM = 20.0          # first step aside
MORE_CM = 12.0          # each further step while the way past is still shut
MAX_OFFSET_CM = 56.0    # never further off the line than this
SIDE_MARGIN_CM = 8.0    # room to keep beyond where it steps to
BEYOND_CM = 20.0        # "past it" means seeing this much further than the thing stood
ADVANCE_CM = 12.0       # how often it checks whether it can come back
HALF_WIDTH_CM = 14.0    # half the robot's width plus a little
NARROW_CM = 10.0        # the same without the little, for looking along a wall
PROBE = (66, 78, 90, 102, 114)
GLANCE_CM = 20.0        # how far it drives between looks left and right
GLANCE_RANGE_CM = 40.0  # something this close in its path is in the way
GLANCE_MARGIN_CM = 4.0  # including just past where it means to stop
TURNS = {"left": -90.0, "right": 90.0}
WALL_STOP_CM = 18.0     # first trip: a "to the wall" leg ends this far short of it
LONGEST_LEG_CM = 450.0
SHORTEST_WALL_LEG_CM = 30.0
UNKNOWN_LEG_CM = 100.0  # only for the progress shown before a leg has been measured
OFF_POINT_CM = 10.0     # further than this to the side of a destination: go back to it



class RouteNavigator(Navigator):
    def __init__(self, *args, routes, memory=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.routes = routes            # {(x, y) of the room: legs}
        self.memory = Path(memory) if memory else None
        self.learned = {}               # {room: lengths of its "to the wall" legs}
        if self.memory and self.memory.exists():
            try:
                self.learned = json.loads(self.memory.read_text())
            except (OSError, ValueError) as error:      # damaged: measure again next trip
                print("could not read the measured distances:", error, flush=True)
        self.path = []                  # legs driven from home: (course, length, start, end)
        self.course = 0.0               # the heading it should be on
        self.seen_cm = NOTICE_CM
        self.stuck_since = None
        self.half = HALF_WIDTH_CM       # how wide a path it looks for

    def prepare(self):
        self.sync()
        self.path, self.course, self.stuck_since = [], 0.0, None

    @staticmethod
    def _key(room):
        return f"{room[0]:.0f},{room[1]:.0f}"

    def _plan(self, room):
        """[(course, length or None)] from home to the room."""
        known = list(self.learned.get(self._key(room), []))
        course, plan = 0.0, []
        for leg in self.routes[room]:
            if leg[0] != "forward":
                course += TURNS[leg[0]]
            elif len(leg) > 1 and leg[1] is not None:
                plan.append((course, float(leg[1])))
            else:
                plan.append((course, known.pop(0) if known else None))
        return plan

    def distance_to(self, start, goal):
        room = tuple(goal) if tuple(goal) in self.routes else tuple(start)
        if room not in self.routes:
            return 0.0
        return sum(UNKNOWN_LEG_CM if length is None else length for _, length in self._plan(room))

    def turn_to(self, course):
        self.course = course
        self.tell("MOVING", "")
        for _ in range(2):              # a second pass takes out what the first one missed
            self.face(course)
            self.sleep(0.2)
        if abs(odometry.normalise(course - self.pose.heading)) > 25:
            raise GiveUp("I cannot turn here, please help")

    def _run(self, cm, stop_cm, left, glance=True):
        """Drive up to cm straight. Returns (how far it got, whether something is close ahead)."""
        self.check()
        self.tell("MOVING", "")
        start = self.drive.position_cm()
        moved, best, best_at, near = 0.0, 0.0, self.clock(), 0
        look_at, driving = 0.0 if glance else math.inf, False
        try:
            while moved < cm:
                if moved >= look_at and cm - moved > 5:
                    self.drive.stop()           # the beam is thin: stop and check the full width
                    driving = False
                    free = self._view()
                    if free <= GLANCE_RANGE_CM and free < cm - moved + GLANCE_MARGIN_CM:
                        self.seen_cm = free
                        return max(moved, self.drive.position_cm() - start), True
                    look_at, best_at = moved + GLANCE_CM, self.clock()
                if not driving:
                    self.drive.begin()
                    driving = True
                ahead = self.read()
                near = near + 1 if ahead <= stop_cm else 0
                if near >= 2:
                    self.seen_cm = ahead        # how far off the thing was when it was noticed
                    break
                now = self.drive.position_cm() - start
                if now >= best + 0.5:
                    best, best_at = now, self.clock()
                elif self.clock() - best_at > self.limits.stall_s:
                    raise GiveUp("my wheels are blocked, please help")
                moved = max(moved, now)
                self.drive.step(odometry.normalise(self.course - self.pose.heading))
                self.remaining_cm = left - moved
                self.sleep(self.limits.period_s)
        finally:
            self.drive.stop()
        return max(moved, self.drive.position_cm() - start), near >= 2

    def _clears(self, seconds, beyond):
        """Stand still and watch. True as soon as the way is clear again."""
        until, clear = self.clock() + seconds, 0
        while self.clock() < until:
            clear = clear + 1 if self.read() > beyond else 0
            if clear >= 10:                 # a second without a break: one odd reading is not enough
                return True
            self.sleep(0.1)
        return False

    def _wait_until_clear(self, beyond):
        self.tell("WAITING", "person" if self.person_near() else "object")
        if not self._clears(self.limits.help_after_s, beyond):
            raise GiveUp("something is in my way, please help")

    def _view(self, half=None):
        """How far the robot's width is free in front of it, in cm. Only while standing still."""
        free = min(self.read() for _ in range(4))
        found = self.sensor.look(angles=PROBE) or {}
        self.sync()
        for angle, mm in found.items():
            if isinstance(mm, int) and mm >= 0:
                bearing = math.radians(90 - angle)
                if abs(mm / 10 * math.sin(bearing)) <= (half or self.half):
                    free = min(free, mm / 10 * math.cos(bearing))
        return free

    def _sideways(self, side, line, cm, left):
        """Turn to one side, drive up to cm, turn back. Returns how far it got."""
        self.turn_to(line + side * 90)
        moved, _ = self._run(cm, STOP_CM, left)
        self.turn_to(line)
        return moved

    def _rejoin(self, side, line, offset, along, room, after):
        """Come back to the line, going further along first if something is beside it."""
        while offset > 3.0:
            self.turn_to(line - side * 90)
            if self._view() >= offset + SIDE_MARGIN_CM:
                moved, _ = self._run(offset, STOP_CM, room - along + after)
                offset -= moved
            self.turn_to(line)
            if offset <= 3.0 or room - along <= 1.0:
                break                               # back, or at the corner: the next point sorts it
            moved, blocked = self._run(min(ADVANCE_CM, room - along), STOP_CM, room - along + after)
            along += moved
            if blocked:
                break
        return along

    def _pass_on(self, side, free, ahead, room, after):
        """Go round on one side. Returns how far along the leg it got, None if that side is shut."""
        line, offset, widest = self.course, 0.0, min(MAX_OFFSET_CM, free - SIDE_MARGIN_CM)
        while True:                                 # aside until the way past is open
            step = min(STEP_CM if not offset else MORE_CM, widest - offset)
            if step < 5:
                break
            moved = self._sideways(side, line, step, room + after)
            offset += moved
            if self._view() >= min(ahead + BEYOND_CM, room + STOP_CM):
                return self._along(side, line, offset, ahead, room, after)
            if moved < step - 3:
                break                               # something that side too
        # as far over as this side goes: is there just enough room for the robot itself?
        if offset and self._view(half=NARROW_CM) >= min(ahead + BEYOND_CM, room + STOP_CM):
            self.half = NARROW_CM               # squeeze through, looking no wider than itself
            try:
                return self._along(side, line, offset, ahead, room, after)
            finally:
                self.half = HALF_WIDTH_CM
        if offset:
            self._sideways(-side, line, offset, room + after)
        return None

    def _along(self, side, line, offset, ahead, room, after):
        """Drive beside the thing until there is room to come back, then come back."""
        along, clear, shut = 0.0, 0, 0
        while room - along > 1.0:
            step = min(ahead + BEYOND_CM if not along else ADVANCE_CM, room - along)
            moved, blocked = self._run(step, STOP_CM, room - along + after)
            along += moved
            if moved > 3:
                shut = 0
            if blocked:
                if room - along <= WALL_SLACK_CM:
                    break                           # the wall at the end of the leg
                shut, clear = shut + 1, 0
                if shut == 1:                       # something more in front: swing wider
                    extra = min(MORE_CM, MAX_OFFSET_CM - offset)
                    went = self._sideways(side, line, extra, room - along + after) if extra >= 5 else 0.0
                    offset += went
                    shut += went < 3
                if 2 <= shut <= 4 and offset > 8:   # or come back in: it may be a wall out there
                    went = self._sideways(-side, line, min(MORE_CM, offset - 4), room - along + after)
                    offset -= went
                    shut += went < 3
                elif shut > 1:                      # neither helps: give up on this side
                    break
                continue
            if room - along <= 1.0 or room < ahead + BEYOND_CM:
                continue                            # to the corner first
            self.turn_to(line - side * 90)          # is the line beside me free yet?
            clear = clear + 1 if self._view() >= offset + SIDE_MARGIN_CM else 0
            if clear >= 2:                          # twice running: the back end is past it too
                break
            self.turn_to(line)
        return self._rejoin(side, line, offset, along, room, after)

    def _go_round(self, left_on_leg, after, prefer):
        """Back off, turn right and look, turn left and look, then take the roomier way past."""
        ahead = min(self.read(), self.seen_cm)  # the beam can slip past an edge for a moment
        backed = 0.0
        if ahead < TURN_GAP_CM:                     # too close to turn: back off first
            backed = TURN_GAP_CM - ahead
            self.back(backed)
            ahead = TURN_GAP_CM
        room, line = left_on_leg + backed, self.course
        self.tell("LOOKING", "start")
        free = {}
        for side in (1, -1):                        # right, then left
            self.turn_to(line + side * 90)
            free[side] = self._view(half=NARROW_CM)     # a wall running alongside is not in the way
        self.turn_to(line)
        print(f"free beside me: right {free[1]:.0f} cm, left {free[-1]:.0f} cm", flush=True)
        order = sorted(free, key=free.get, reverse=True)
        if room < ahead + BEYOND_CM and prefer and free[prefer] - SIDE_MARGIN_CM >= STEP_CM:
            order.sort(key=lambda side: side != prefer)     # at a corner: cut inside it
        for side in order:
            if free[side] - SIDE_MARGIN_CM < 5:
                continue
            print(f"going round on the {'right' if side > 0 else 'left'}", flush=True)
            along = self._pass_on(side, free[side], ahead, room, after)
            if along is not None:
                if along > 5:
                    self.stuck_since = None
                    return along - backed
                self.stuck_since = self.clock() if self.stuck_since is None else self.stuck_since
                if self.clock() - self.stuck_since > self.limits.help_after_s:
                    raise GiveUp("something is in my way, please help")
                return along - backed
        # shut in on both sides: give it a moment, then look all over again
        print("no way past yet, looking again", flush=True)
        self.stuck_since = self.clock() if self.stuck_since is None else self.stuck_since
        if self.clock() - self.stuck_since > self.limits.help_after_s:
            raise GiveUp("something is in my way, please help")
        self.tell("WAITING", "object")
        self._clears(3.0, NOTICE_CM + 5)
        return -backed

    def forward(self, cm, after=0.0, prefer=None):
        """Drive cm along the current course, going round whatever is put in the way."""
        done = 0.0
        while cm - done > 1.0:
            left_here = cm - done
            notice = NOTICE_CM if left_here > NEAR_END_CM else STOP_CM
            moved, blocked = self._run(left_here, notice, left_here + after)
            done += moved
            if not blocked:
                continue
            if cm - done <= WALL_SLACK_CM:
                return                              # that is the wall at the end of the leg
            self.tell("WAITING", "person" if self.person_near() else "object")
            seen = self.seen_cm
            self.sleep(OBJECT_WAIT_S)               # give it a moment to move away
            if self._view() > max(seen + 10, NOTICE_CM + 5):
                continue
            closer = self.seen_cm - TURN_GAP_CM - 2     # seen from far off: come up to it first,
            if closer > 3:                              # where the sideways looks are accurate
                moved, _ = self._run(min(closer, cm - done), STOP_CM, cm - done + after, glance=False)
                done += moved
                self.seen_cm -= moved
            done += self._go_round(cm - done, after, prefer)

    # ---------- the route ----------
    def _to_wall(self):
        """First trip only, with the way clear: drive until the wall."""
        done = 0.0
        while True:
            moved, blocked = self._run(LONGEST_LEG_CM - done, WALL_STOP_CM, UNKNOWN_LEG_CM, glance=False)
            done += moved
            if not blocked:
                raise GiveUp("I did not find the wall, please help")
            if not self._clears(OBJECT_WAIT_S, WALL_STOP_CM + 6):
                return

    def _drive_to(self, course, point, after, prefer):
        """Face along the leg and drive until level with its end point."""
        self.deadline = self.clock() + self.limits.leg_max_s
        self.turn_to(course)
        cm = self._ahead_of(point, course)
        if cm > 2:
            self.forward(cm, after=after, prefer=prefer)

    def _ahead_of(self, point, course):
        self.sync()
        a = math.radians(course)
        return (point[0] - self.pose.x) * math.cos(a) + (point[1] - self.pose.y) * math.sin(a)

    def _settle_on(self, point, course):
        """If a detour left it beside the point, go across to it."""
        aside = self._ahead_of(point, course + 90)
        if abs(aside) > OFF_POINT_CM:
            self.turn_to(course + (90 if aside > 0 else -90))
            self.forward(abs(aside))
            self.turn_to(course)

    @staticmethod
    def _inside(course, then):
        """Which side the next turn is on: 1 right, -1 left, None for no turn."""
        turn = odometry.normalise(then - course) if then is not None else 0.0
        return (1 if turn > 0 else -1) if 45 < abs(turn) < 135 else None

    def _travel_to(self, plan):
        """Go from wherever it is on its path to the end of the plan (empty means home)."""
        keep = 0
        while (keep < min(len(self.path), len(plan)) and self.path[keep][:2] == plan[keep]):
            keep += 1
        back, onward = self.path[keep:], plan[keep:]
        moves = [(course + 180, start, length) for course, length, start, _ in reversed(back)]
        for index, (course, start, length) in enumerate(moves):
            after = sum(m[2] for m in moves[index + 1:]) + sum(n or UNKNOWN_LEG_CM for _, n in onward)
            then = moves[index + 1][0] if index + 1 < len(moves) else (onward[0][0] if onward else None)
            self._drive_to(course, start, after, self._inside(course, then))
            self.path.pop()
        measured = []
        for index, (course, length) in enumerate(onward):
            start = self.path[-1][3] if self.path else (0.0, 0.0)
            a = math.radians(course)
            if length is None:
                self.deadline = self.clock() + self.limits.leg_max_s
                self.turn_to(course)
                self._to_wall()
                length = max(0.0, -self._ahead_of(start, course))
                # the last leg may be short: the destination can be just round the corner
                if length < SHORTEST_WALL_LEG_CM and index < len(onward) - 1:
                    raise GiveUp("something is close in front, clear the way for the first trip")
                measured.append(round(length, 1))
                end = (start[0] + length * math.cos(a), start[1] + length * math.sin(a))
            else:
                end = (start[0] + length * math.cos(a), start[1] + length * math.sin(a))
                then = onward[index + 1][0] if index + 1 < len(onward) else None
                after = sum(n or UNKNOWN_LEG_CM for _, n in onward[index + 1:])
                self._drive_to(course, end, after, self._inside(course, then))
            self.path.append((course, length, start, end))
        if self.path:
            self._settle_on(self.path[-1][3], self.path[-1][0])
        elif back:
            self._settle_on((0.0, 0.0), back[0][0] + 180)
        return measured

    def _remember(self, room, lengths):
        if not lengths:
            return
        self.learned[self._key(room)] = lengths
        print(f"measured to the walls: {lengths}", flush=True)
        if self.memory:
            draft = self.memory.with_suffix(".tmp")
            with open(draft, "w") as out:
                json.dump(self.learned, out)
                out.flush()
                os.fsync(out.fileno())                  # survive the power being cut
            os.replace(draft, self.memory)

    def go(self, goal):
        """Returns 'arrived' or the reason it could not."""
        self.deadline = self.clock() + self.limits.leg_max_s
        try:
            self.sync()
            if math.hypot(*goal) < 1:           # home
                self._travel_to([])
            else:
                room = tuple(goal)
                if room not in self.routes:
                    return "I do not know the way there yet, please help"
                self._remember(room, self._travel_to(self._plan(room)))
            return "arrived"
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
