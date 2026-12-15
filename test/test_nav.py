"""Route planning and navigation in a simulated room."""
import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim  # noqa: E402
from aura import gridmap, mission, odometry  # noqa: E402

BOUNDS = (-130, 280, -200, 130)


class Planning(unittest.TestCase):
    def test_straight_when_nothing_is_in_the_way(self):
        self.assertEqual(gridmap.plan((0, 0), (150, 0), [], BOUNDS), [(0, 0), (150, 0)])

    def test_goes_round_and_keeps_its_distance(self):
        box = [(75, y) for y in range(-20, 25, 5)]
        path = gridmap.plan((0, 0), (150, 0), box, BOUNDS)
        self.assertGreater(len(path), 2)
        for a, b in zip(path, path[1:]):
            for i in range(21):
                x, y = a[0] + (b[0] - a[0]) * i / 20, a[1] + (b[1] - a[1]) * i / 20
                self.assertGreater(min(math.hypot(x - px, y - py) for px, py in box), 9)

    def test_finds_the_one_gap(self):
        wall = [(75, y) for y in range(-200, 135, 5) if not 40 <= y <= 80]
        path = gridmap.plan((0, 0), (150, 0), wall, BOUNDS)
        self.assertTrue(path and any(40 <= y <= 80 for _, y in path))

    def test_no_way_through_is_reported(self):
        self.assertIsNone(gridmap.plan((0, 0), (150, 0), [(75, y) for y in range(-200, 135, 5)], BOUNDS))

    def test_occupied_goal_is_approached(self):
        path = gridmap.plan((0, 0), (150, 0), [(150, 0)], BOUNDS)
        self.assertTrue(10 < math.hypot(path[-1][0] - 150, path[-1][1]) <= 30)


class Driving(unittest.TestCase):
    def go(self, obstacles, goal=(150, 0), **room_options):
        room = sim.Room(obstacles, **room_options)
        robot, states = sim.navigator(room)
        reason = robot.go(goal)
        return room, robot, states, reason

    def check(self, room, reason, goal=(150, 0), near=14):
        self.assertEqual(reason, "arrived")
        self.assertEqual(room.collisions, 0, f"touched something, closest {room.closest:.1f} cm")
        self.assertLess(math.hypot(room.x - goal[0], room.y - goal[1]), near)

    def test_clear_floor_ends_on_target(self):
        room, _, _, reason = self.go([])
        self.check(room, reason, near=8)

    def test_one_box(self):
        room, _, states, reason = self.go([[75, 0, 9]])
        self.check(room, reason)
        self.assertIn("DETOUR", states)         # seen early: steered round without stopping

    def test_no_dithering_between_left_and_right(self):
        for y in (-3, 0, 3):
            for radius in (7, 9, 11):
                room, _, _, reason = self.go([[75, y, radius]])
                self.check(room, reason)
                self.assertLess(room.now, 60, f"box at y={y} radius {radius}")

    def test_a_second_box_on_the_detour_is_no_problem(self):
        for side in (-1, 1):
            room, _, _, reason = self.go([[60, 0, 9], [85, side * 35, 9], [115, side * 5, 8]])
            self.check(room, reason)

    def test_wheel_slip_is_corrected_by_the_motion_sensor(self):
        room, _, _, reason = self.go([], slip=0.08, seed=3)
        self.check(room, reason, near=9)

    def test_someone_who_moves_is_simply_waited_for(self):
        room = sim.Room()
        room.events.append((6.0, lambda: room.obstacles.append([room.x + 26, room.y, 6])))
        room.events.append((11.0, lambda: room.obstacles.clear()))      # they walk on
        robot, states = sim.navigator(room, person_near=lambda: True)
        reason = robot.go((150, 0))
        self.check(room, reason, near=10)
        self.assertIn("WAITING", states)
        self.assertNotIn("LOOKING", states)     # waited for them instead of steering round

    def test_something_dropped_in_front_is_looked_at_and_passed(self):
        room = sim.Room()
        room.events.append((6.0, lambda: room.obstacles.append([room.x + 26, room.y, 8])))
        robot, states = sim.navigator(room)
        reason = robot.go((150, 0))
        self.check(room, reason)
        self.assertIn("LOOKING", states)

    def test_blocked_on_every_side_asks_then_carries_on_when_cleared(self):
        ring = [[40 * math.cos(a / 16 * math.tau), 40 * math.sin(a / 16 * math.tau), 9] for a in range(16)]
        room = sim.Room(ring)
        room.events.append((90.0, lambda: room.obstacles.clear()))
        robot, states = sim.navigator(room)
        reason = robot.go((150, 0))
        self.assertIn("BLOCKED", states)
        self.check(room, reason)

    def test_gives_up_only_after_a_long_time(self):
        ring = [[40 * math.cos(a / 16 * math.tau), 40 * math.sin(a / 16 * math.tau), 9] for a in range(16)]
        room, _, states, reason = self.go(ring)
        self.assertEqual(reason, "could not find a way through, please help")
        self.assertGreater(room.now, 250)
        self.assertEqual(room.collisions, 0)

    def test_an_occupied_destination_is_not_called_arrived(self):
        room = sim.Room([[150, 0, 10]])
        room.events.append((60.0, lambda: room.obstacles.clear()))
        robot, _ = sim.navigator(room)
        self.assertEqual(robot.go((150, 0)), "arrived")
        self.assertGreater(room.now, 60)
        self.assertLess(math.hypot(room.x - 150, room.y), 16)

    def test_sensor_fault_ends_the_run(self):
        room = sim.Room()
        room.read = lambda timeout: (None, room.now)
        robot, _ = sim.navigator(room)
        self.assertEqual(robot.go((150, 0)), "distance sensor fault, please help")

    def test_stop_request_ends_the_run(self):
        room = sim.Room()
        robot, _ = sim.navigator(room, aborted=lambda: room.now > 3)
        self.assertEqual(robot.go((150, 0)), "stopped by operator")
        self.assertLess(room.x, 100)


def cluttered(seed, count):
    """Random boxes between start and goal, leaving both ends free and gaps to get through."""
    rng, boxes = random.Random(seed), []
    for _ in range(1000):
        if len(boxes) == count:
            break
        x, y, r = rng.uniform(35, 130), rng.uniform(-75, 75), rng.uniform(5, 10)
        if all(math.hypot(x - a, y - b) > r + c + 32 for a, b, c in boxes):
            boxes.append([x, y, r])
    return boxes


class ClutteredRooms(unittest.TestCase):
    def test_many_random_rooms_without_a_single_touch(self):
        failures = []
        for seed in range(60):
            room = sim.Room(cluttered(seed, 2 + seed % 3), seed=seed, slip=0.04)
            robot, _ = sim.navigator(room)
            reason = robot.go((160, 0))
            if reason != "arrived" or room.collisions:
                failures.append((seed, reason, room.collisions, round(room.closest, 1)))
        self.assertEqual(failures, [])


class Visit(unittest.TestCase):
    def test_two_stops_and_home_through_clutter(self):
        room = sim.Room([[70, 5, 9], [130, -55, 9]], slip=0.03)
        robot, states = sim.navigator(room)
        events = []
        visit = mission.Mission(robot, lambda s, d="": events.append((s, d, room.x, room.y)),
                                wait_to_continue=lambda: True, clock=room.clock, sleep=room.sleep, dwell_s=1)
        self.assertEqual(visit.run(["A", "B"]), "home")
        self.assertEqual(room.collisions, 0, room.closest)
        where = {state: (x, y) for state, _, x, y in events if state in ("AT_STOP", "AT_DESTINATION")}
        for state, spot in (("AT_STOP", "A"), ("AT_DESTINATION", "B")):
            self.assertLess(math.hypot(*[a - b for a, b in zip(where[state], mission.DESTINATIONS[spot])]), 15)
        self.assertLess(math.hypot(room.x, room.y), 15)
        self.assertLess(abs(odometry.normalise(room.heading)), 8)

    def test_checkpoints_are_passed_out_and_back(self):
        room = sim.Room()
        robot, _ = sim.navigator(room)
        visited, go = [], robot.go
        robot.go = lambda point: visited.append(point) or go(point)
        mission.CHECKPOINTS["A"] = [(70, 60)]
        self.addCleanup(mission.CHECKPOINTS.__setitem__, "A", [])
        visit = mission.Mission(robot, lambda *a: None, clock=room.clock, sleep=room.sleep, dwell_s=1)
        self.assertEqual(visit.run(["A"]), "home")
        self.assertEqual(visited, [(70, 60), (150, 0), (70, 60), (0, 0)])

    def test_a_real_gap_is_driven_through(self):
        posts = [[75, y, 4] for y in (-60, -48, -36, -24, 24, 36, 48, 60)]     # 40 cm clear opening
        room = sim.Room(posts)
        robot, states = sim.navigator(room)
        self.assertEqual(robot.go((150, 0)), "arrived")
        self.assertEqual(room.collisions, 0, room.closest)
        self.assertLess(max(abs(p) for p in (room.y,)), 16)
        self.assertNotIn("BLOCKED", states)

    def test_no_reply_at_the_first_stop_returns_home(self):
        room = sim.Room()
        robot, _ = sim.navigator(room)
        visit = mission.Mission(robot, lambda *a: None, wait_to_continue=lambda: False,
                                clock=room.clock, sleep=room.sleep, dwell_s=1)
        self.assertEqual(visit.run(["A", "B"]), "home")
        self.assertLess(math.hypot(room.x, room.y), 12)


if __name__ == "__main__":
    unittest.main()
