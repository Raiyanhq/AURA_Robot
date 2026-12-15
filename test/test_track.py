import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aura import track


class TrackTest(unittest.TestCase):
    def setUp(self):
        self.track = track.Track.load()

    def test_start_and_rooms_are_on_the_floor(self):
        for point in [self.track.start] + list(self.track.rooms.values()):
            self.assertGreater(self.track.clearance(*point), track.MIN_CLEAR_CM, point)

    def test_off_the_floor_is_negative(self):
        self.assertLess(self.track.clearance(90, -45), 0)        # inside the suitcase

    def test_every_route_stays_on_the_floor(self):
        places = [self.track.start] + list(self.track.rooms.values())
        for a in places:
            for b in places:
                if a == b:
                    continue
                path = self.track.route(a, b)
                self.assertIsNotNone(path, (a, b))
                for p, q in zip(path, path[1:]):
                    self.assertGreaterEqual(self.track.line_clearance(p, q), track.MIN_CLEAR_CM - 1, (p, q))

    def test_a_route_starting_against_a_wall_still_goes_round_the_walls(self):
        home = self.track.home()
        goal = home.rooms["B"]
        for start in ((140.0, -10.0), (138.0, 60.0), (60.0, -12.0), (-45.0, 68.0)):
            path = home.route(start, goal)
            if path is None:
                continue
            for a, b in zip(path[1:], path[2:]):        # after getting out, stays on the floor
                self.assertGreater(home.line_clearance(a, b), 7.0, (start, path))


if __name__ == "__main__":
    unittest.main()
