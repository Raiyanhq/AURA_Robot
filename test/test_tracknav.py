"""Whole visits on the mapped corridor, simulated with an inexact map and an imperfect robot."""
import contextlib
import functools
import io
import math
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tracksim  # noqa: E402
from test_live import Screen, Speaker  # noqa: E402
from aura import mission, service  # noqa: E402


class Visits(unittest.TestCase):
    def visit(self, room, stops, **options):
        robot, states = tracksim.navigator(room, **options)
        trip = mission.Mission(robot, lambda s, d="": states.append(s), clock=room.clock,
                               sleep=room.sleep, dwell_s=1, places=room.believed.rooms)
        reached = []
        pause, goal = trip._pause, room.believed.rooms[stops[-1]]

        def note():
            reached.append(math.dist((room.x, room.y), goal))
            pause()

        trip._pause = note
        self.assertEqual(trip.run(stops), "home", stops)
        self.assertLess(reached[0], 16, f"stopped short of room {stops[-1]}")
        self.assertLess(math.hypot(room.x, room.y), 14, "not back where it started")

    def test_with_an_exact_map_every_route_is_clean(self):
        for stops in (["A"], ["B"], ["A", "B"], ["B", "A"]):
            room = tracksim.TrackRoom(seed=5, wall_error=0)
            self.visit(room, stops)
            self.assertEqual(room.touches, 0, f"{stops}: closest {room.worst:.1f} cm")

    def test_trip_after_trip_without_being_reset(self):
        room = tracksim.TrackRoom(seed=2)
        for stops in (["A"], ["B"], ["A", "B"], ["B", "A"]):
            self.visit(room, stops)

    def test_a_box_in_the_corridor_is_passed(self):
        room = tracksim.TrackRoom(seed=4, wall_error=1.5, objects=[[30, 90, 6]])
        self.visit(room, ["B"])
        self.assertEqual(room.touches, 0, f"closest {room.worst:.1f} cm")

    def test_someone_in_the_way_is_waited_for(self):
        room = tracksim.TrackRoom(seed=6)

        def step_in():
            a = math.radians(room.heading)
            room.obstacles.append([room.x + 28 * math.cos(a), room.y + 28 * math.sin(a), 7])

        room.events += [(30.0, step_in), (42.0, lambda: room.obstacles.clear())]
        self.visit(room, ["B"], person_near=lambda: True)

    def test_set_down_in_the_wrong_place_it_does_not_set_off(self):
        for x, y, heading in ((0, 0, 180), (-93, 1, 90), (81, -77, 0)):
            room = tracksim.TrackRoom(seed=3, wall_error=0, place_error=0, turn_error=0)
            room.x, room.y, room.heading = x, y, heading
            room.pose.previous_imu = heading
            robot, _ = tracksim.navigator(room)
            trip = mission.Mission(robot, lambda *a: None, clock=room.clock, sleep=room.sleep,
                                   places=room.believed.rooms)
            self.assertRegex(trip.run(["A"]), "start spot|wrong way", (x, y, heading))
            self.assertLess(math.dist((room.x, room.y), (x, y)), 6, "it drove off")

    def test_something_it_cannot_get_past_ends_the_run(self):
        room = tracksim.TrackRoom(seed=3, wall_error=0)
        for y in (-8, 10, 28):                          # the only way out of the start
            room.obstacles.append([60, y, 11])
        robot, _ = tracksim.navigator(room)
        trip = mission.Mission(robot, lambda *a: None, clock=room.clock, sleep=room.sleep,
                               places=room.believed.rooms)
        self.assertIn("help", trip.run(["A"]))
        self.assertLess(room.now, 300)

    def test_stop_stops_at_once(self):
        room = tracksim.TrackRoom(seed=3)
        robot, _ = tracksim.navigator(room, aborted=lambda: room.now > 25)
        trip = mission.Mission(robot, lambda *a: None, aborted=lambda: room.now > 25, clock=room.clock,
                               sleep=room.sleep, places=room.believed.rooms)
        self.assertEqual(trip.run(["B"]), "stopped by operator")
        self.assertLess(room.now, 30)

    def test_a_dead_sensor_ends_the_run(self):
        room = tracksim.TrackRoom(seed=3)
        room.read = lambda timeout_s: (None, room.now)
        robot, _ = tracksim.navigator(room)
        trip = mission.Mission(robot, lambda *a: None, clock=room.clock, sleep=room.sleep,
                               places=room.believed.rooms)
        self.assertIn("sensor", trip.run(["A"]))
        self.assertLess(math.hypot(room.x, room.y), 10)

class Sensor:
    """The simulated room, looking like the servo-mounted sensor the service uses."""
    driving = False

    def __init__(self, room):
        self.room, self.read, self.look = room, room.read, room.look

    def latest(self):
        return self.room.distance_mm(0), 0.0, None

    def sweep(self):
        return [-1] * 7


class Board:
    MOTOR_LEFT, MOTOR_RIGHT = 1, 2

    def __init__(self, room):
        self.room = room

    def get_motor_encoder(self, motor):
        return self.room.left if motor == self.MOTOR_LEFT else self.room.right

    def get_voltage_battery(self):
        return 9.6


class WholeProgram(unittest.TestCase):
    """A check-in code, through the real service, round the mapped corridor and home."""

    def test_two_room_patient_from_code_to_home(self):
        room = tracksim.TrackRoom(seed=2)
        # map mode is what runs when a room has no fixed legs
        legs, room.believed.legs = room.believed.legs, {}
        self.addCleanup(setattr, room.believed, "legs", legs)
        saved = service.tracknav.TrackNavigator, service.mission.Mission
        service.tracknav.TrackNavigator = functools.partial(saved[0], sleep=room.sleep)
        service.mission.Mission = functools.partial(saved[1], sleep=room.sleep)
        self.addCleanup(lambda: (setattr(service.tracknav, "TrackNavigator", saved[0]),
                                 setattr(service.mission, "Mission", saved[1])))
        speaker = Speaker()
        robot = service.Service(Sensor(room), Board(room), lambda abort: room, Screen(), speaker,
                                clock=room.clock, countdown_s=0.1, dwell_s=1.0, camera=None, eyes=None,
                                patients={"P004": "Raiyan"}, imu=lambda: room.heading % 360,
                                stop_wait_s=60, track=room.believed)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertTrue(robot.go("A+B", "welcome_P004", "P004")["ok"])
            deadline = time.monotonic() + 90
            while robot.phase is not None and time.monotonic() < deadline:
                if robot.phase == "AT_STOP":
                    robot.tap()                     # "take me to my next stop"
                time.sleep(0.005)
        self.assertIsNone(robot.phase, "still running")
        self.assertEqual(robot.last[0], "home", out.getvalue()[-800:])
        self.assertLess(math.hypot(room.x, room.y), 14)
        self.assertEqual(speaker.played[0], "welcome_P004")
        for line in ("stop_A", "arrived_P004", "returning", "home"):
            self.assertIn(line, speaker.played)

    def test_a_survey_turns_and_measures_but_goes_nowhere(self):
        room = tracksim.TrackRoom(seed=2)
        start = (room.x, room.y)
        robot = service.Service(Sensor(room), Board(room), lambda abort: room, Screen(), Speaker(),
                                clock=room.clock, camera=None, eyes=None, patients={},
                                imu=lambda: room.heading % 360, track=room.believed)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertTrue(robot.handle({"cmd": "survey"})["ok"])
            deadline = time.monotonic() + 20
            while robot.phase is not None and time.monotonic() < deadline:
                time.sleep(0.005)
        self.assertIn("survey done", out.getvalue())
        self.assertLess(math.dist((room.x, room.y), start), 3)


if __name__ == "__main__":
    unittest.main()
