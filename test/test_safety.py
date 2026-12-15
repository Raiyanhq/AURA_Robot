"""Software tests with fake inputs. No robot needed: python3 -m unittest discover -s test"""
import contextlib
import io
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aura import hardware, run, safety  # noqa: E402


class Clock:
    now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Sensor:
    """Replays readings. An exception instance is raised; the last item repeats."""

    def __init__(self, clock, items, delay=0.0):
        self.clock, self.items, self.delay = clock, list(items), delay

    def read(self, timeout_s):
        item = self.items.pop(0) if len(self.items) > 1 else self.items[0]
        started = self.clock()
        self.clock.now += self.delay
        if isinstance(item, BaseException):
            raise item
        return item, started


class Motors:
    def __init__(self):
        self.log = []

    def step(self):
        self.log.append("step")

    def stop(self):
        self.log.append("stop")


def go(items, delay=0.0, **settings):
    clock, motors = Clock(), Motors()
    reason = safety.run(Sensor(clock, items, delay), motors, safety.Config(**settings),
                        clock=clock, sleep=clock.sleep)
    return reason, motors.log


class ObstacleStop(unittest.TestCase):
    def assert_never_moved(self, log):
        self.assertEqual(log, ["stop"])

    def test_moves_only_while_clear_then_latches(self):
        reason, log = go([800] * 6 + [250] + [800] * 20)
        self.assertIn("obstacle", reason)
        self.assertGreater(log.count("step"), 0)
        self.assertEqual(log[-1], "stop")
        self.assertEqual(log.count("stop"), 1)

    def test_obstacle_at_startup(self):
        self.assert_never_moved(go([100])[1])

    def test_missing_or_invalid_reading(self):
        for bad in (None, "800", True, 0, -1, 2301, 3000, 8190, float("nan")):
            with self.subTest(bad=bad):
                self.assert_never_moved(go([bad])[1])

    def test_stale_reading(self):
        reason, log = go([800], delay=0.3)
        self.assertEqual(reason, "stale reading")
        self.assert_never_moved(log)

    def test_bad_reading_while_moving(self):
        for bad in (None, safety.ReadTimeout(), OSError("i2c")):
            with self.subTest(bad=bad):
                log = go([800] * 6 + [bad] + [800])[1]
                self.assertIn("step", log)
                self.assertEqual(log[-1], "stop")

    def test_timer(self):
        reason, log = go([800], max_run_s=1.0)
        self.assertEqual(reason, "run timer expired")
        self.assertEqual(log[-1], "stop")

    def test_operator_interrupt(self):
        reason, log = go([800] * 6 + [KeyboardInterrupt()])
        self.assertEqual(reason, "operator interrupt")
        self.assertEqual(log[-1], "stop")

    def test_broken_screen_does_not_affect_motion(self):
        clock, motors = Clock(), Motors()

        def broken(*_):
            raise OSError("screen unplugged")

        with contextlib.redirect_stdout(io.StringIO()):
            reason = safety.run(Sensor(clock, [800] * 6 + [250]), motors, safety.Config(),
                                broken, clock=clock, sleep=clock.sleep)
        self.assertIn("obstacle", reason)
        self.assertEqual(motors.log[-1], "stop")

    def test_hung_read_times_out(self):
        release = threading.Event()
        with self.assertRaises(safety.ReadTimeout):
            safety.BoundedSensor(release.wait).read(0.05)
        release.set()

    def test_dry_run_needs_no_hardware(self):
        saved = hardware.Drive, hardware.distance_reader, hardware.center_servo

        def forbidden(*a, **k):
            raise AssertionError("hardware was initialised")

        hardware.Drive = hardware.distance_reader = hardware.center_servo = forbidden
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                run.main(["--fake", "800,800,800,800,800,250"])
            self.assertIn("obstacle at 250", out.getvalue())
        finally:
            hardware.Drive, hardware.distance_reader, hardware.center_servo = saved

if __name__ == "__main__":
    unittest.main()
