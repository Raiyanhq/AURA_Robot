"""The fixed route to room A, on an open simulated floor."""
import contextlib
import functools
import io
import math
import os
import tempfile
import time
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim  # noqa: E402
from aura import mission, routenav, service
from aura.track import Track
from test_tracknav import Board, Screen, Sensor, Speaker  # noqa: E402

LEGS = [["forward", 110], ["left"], ["forward", 65], ["left"], ["forward", 25]]
ROOM = (160.0, -80.0)


class Route(unittest.TestCase):
    def build(self, room, **options):
        robot = routenav.RouteNavigator(room, room, room.pose, room.sync, lambda *a: None,
                                        clock=room.clock, sleep=room.sleep, routes={ROOM: LEGS}, **options)
        trip = mission.Mission(robot, lambda *a: None, clock=room.clock, sleep=room.sleep, dwell_s=1,
                               places={"A": ROOM})
        arrived, pause = [], trip._pause

        def note():
            arrived.append((room.x, room.y))
            pause()

        trip._pause = note
        return trip, arrived

    def test_forward_left_left_and_home_again(self):
        room = sim.Room(seed=1)
        trip, arrived = self.build(room)
        self.assertEqual(trip.run(["A"]), "home")
        self.assertLess(math.dist(arrived[0], (85, -65)), 6, arrived)     # 110-25 ahead, 65 left
        self.assertLess(math.hypot(room.x, room.y), 6)
        self.assertLess(abs((room.heading + 180) % 360 - 180), 8)

    def test_waits_for_something_in_the_way_then_carries_on(self):
        room = sim.Room(seed=1)
        room.events += [(3.0, lambda: room.obstacles.append([room.x + 22, room.y, 6])),
                        (15.0, lambda: room.obstacles.clear())]
        trip, arrived = self.build(room)
        self.assertEqual(trip.run(["A"]), "home")
        self.assertEqual(room.collisions, 0)
        self.assertLess(math.dist(arrived[0], (85, -65)), 8, arrived)

    def test_goes_round_something_that_stays(self):
        for x, y, radius in ((50, 0, 6), (55, 3, 5), (55, -3, 5), (45, 0, 7)):
            room = sim.Room([[x, y, radius]], seed=1)
            trip, arrived = self.build(room)
            self.assertEqual(trip.run(["A"]), "home", (x, y, radius))
            self.assertEqual(room.collisions, 0, f"{(x, y, radius)} closest {room.closest:.1f}")
            self.assertLess(math.dist(arrived[0], (85, -65)), 9, arrived)

    def test_goes_round_on_the_short_middle_straight_both_ways(self):
        for y in (-33, -38):
            room = sim.Room([[110, y, 6]], seed=1)
            trip, arrived = self.build(room)
            self.assertEqual(trip.run(["A"]), "home", y)
            self.assertEqual(room.collisions, 0, f"{y} closest {room.closest:.1f}")
            self.assertLess(math.dist(arrived[0], (85, -65)), 9, arrived)
            self.assertLess(math.hypot(room.x, room.y), 12)

    def test_goes_round_a_wide_suitcase(self):
        def suitcase(x0, x1, y0, y1):                  # a filled block, as a row of round posts
            return [[x, y, 4] for x in range(x0, x1 + 1, 5) for y in range(y0, y1 + 1, 6)]
        for name, block in (("middle", suitcase(98, 128, -40, -30)),
                            ("first", suitcase(45, 55, -18, 18)),
                            ("first, sticking out right", suitcase(45, 55, -8, 28))):
            room = sim.Room([list(o) for o in block], seed=1)
            trip, arrived = self.build(room)
            self.assertEqual(trip.run(["A"]), "home", name)
            self.assertEqual(room.collisions, 0, f"{name} closest {room.closest:.1f}")
            self.assertLess(math.dist(arrived[0], (85, -65)), 10, (name, arrived))
            self.assertLess(math.hypot(room.x, room.y), 15, name)

    def test_goes_round_even_when_the_beam_slips_past_for_a_moment(self):
        room = sim.Room([[110, -38, 6]], seed=1)
        trip, _ = self.build(room)
        read, noticed, states = room.read, [], []

        def flicker(timeout_s):
            mm, at = read(timeout_s)
            if noticed and 1.2 < room.now - noticed[0] < 2.6:
                mm = 1337
            return mm, at

        def told(state, detail=""):
            if state == "WAITING" and not noticed:
                noticed.append(room.now)
            states.append(state)

        room.read, trip.notify = flicker, told
        self.assertEqual(trip.run(["A"]), "home")
        self.assertIn("LOOKING", states)
        self.assertEqual(room.collisions, 0)

    def test_goes_round_something_near_a_corner(self):
        room = sim.Room([[90, -65, 6]], seed=1)
        trip, _ = self.build(room)
        self.assertEqual(trip.run(["A"]), "home")
        self.assertEqual(room.collisions, 0)
        self.assertLess(math.hypot(room.x, room.y), 12)


class RoomB(unittest.TestCase):
    """The longer route: its lengths are measured on a first clear trip, then objects are added."""
    ROOM_B = (-138.0, 20.0)
    LEGS_B = [["forward", 110], ["right"], ["forward", None], ["right"], ["forward", None],
              ["right"], ["forward", None]]

    @staticmethod
    def walls():
        def wall(x0, y0, x1, y1):
            n = int(math.dist((x0, y0), (x1, y1)) / 5)
            return [[x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n, 4] for i in range(n + 1)]
        return (wall(170, -120, 170, 162) + wall(-122, 162, 170, 162) + wall(-122, -57, -122, 162)
                + wall(-122, -57, 45, -57) + wall(45, -120, 45, -57) + wall(45, -120, 170, -120)
                + wall(-30, 55, 50, 55) + wall(-30, 75, 50, 75) + wall(-30, 55, -30, 75)
                + wall(50, 55, 50, 75))

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.memory = os.path.join(self.folder.name, "route.json")
        self.addCleanup(self.folder.cleanup)

    def run_trip(self, stops, objects=()):
        room = sim.Room(self.walls() + [list(o) for o in objects], seed=1)
        nav = routenav.RouteNavigator(
            room, room, room.pose, room.sync, lambda *a: None, clock=room.clock, sleep=room.sleep,
            routes={ROOM: LEGS, self.ROOM_B: self.LEGS_B}, memory=self.memory)
        trip = mission.Mission(nav, lambda *a: None, clock=room.clock, sleep=room.sleep, dwell_s=1,
                               places={"A": ROOM, "B": self.ROOM_B})
        arrived, pause = [], trip._pause

        def note():
            arrived.append((room.x, room.y))
            pause()

        trip._pause = note
        with contextlib.redirect_stdout(io.StringIO()):
            result = trip.run(stops)
        return room, result, arrived

    def test_measures_the_way_once_then_goes_round_objects(self):
        room, result, arrived = self.run_trip(["B"])
        self.assertEqual((result, room.collisions), ("home", 0))
        where_b = arrived[0]
        for thing in ([110, 60, 7], [20, 130, 8], [-90, 60, 6]):
            room, result, arrived = self.run_trip(["B"], [thing])
            self.assertEqual((result, room.collisions), ("home", 0), thing)
            self.assertLess(math.dist(arrived[0], where_b), 20, thing)
            self.assertLess(math.hypot(room.x, room.y), 20, thing)

    def test_both_rooms_in_one_trip(self):
        for stops in (["B"], ["A", "B"], ["B", "A"]):
            room, result, _ = self.run_trip(stops)
            self.assertEqual((result, room.collisions), ("home", 0), stops)
            self.assertLess(math.hypot(room.x, room.y), 10, stops)

    def test_a_damaged_memory_file_is_ignored(self):
        open(self.memory, "w").close()
        room, result, _ = self.run_trip(["B"])
        self.assertEqual((result, room.collisions), ("home", 0))


class WholeProgram(unittest.TestCase):
    """A check-in code through the real service, both rooms on their fixed routes, and home."""

    def test_two_room_patient_on_the_fixed_routes(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        room = sim.Room(RoomB.walls() + [[110, -33, 6], [40, 130, 7]], seed=1)
        track = Track.load().home()
        saved = service.routenav.RouteNavigator, service.mission.Mission
        service.routenav.RouteNavigator = functools.partial(saved[0], sleep=room.sleep)
        service.mission.Mission = functools.partial(saved[1], sleep=room.sleep)
        self.addCleanup(lambda: (setattr(service.routenav, "RouteNavigator", saved[0]),
                                 setattr(service.mission, "Mission", saved[1])))
        speaker = Speaker()
        robot = service.Service(Sensor(room), Board(room), lambda abort: room, Screen(), speaker,
                                clock=room.clock, countdown_s=0.1, dwell_s=1.0, camera=None, eyes=None,
                                patients={"P004": "Raiyan"}, imu=lambda: room.heading % 360,
                                stop_wait_s=60, track=track,
                                route_memory=os.path.join(folder.name, "route.json"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertTrue(robot.go("A+B", "welcome_P004", "P004")["ok"])
            deadline = time.monotonic() + 120
            while robot.phase is not None and time.monotonic() < deadline:
                if robot.phase == "AT_STOP":
                    robot.tap()
                time.sleep(0.005)
        self.assertIsNone(robot.phase, "still running")
        self.assertEqual(robot.last[0], "home", out.getvalue()[-800:])
        self.assertLess(math.hypot(room.x, room.y), 14)
        self.assertTrue(os.path.exists(os.path.join(folder.name, "route.json")))


if __name__ == "__main__":
    unittest.main()
