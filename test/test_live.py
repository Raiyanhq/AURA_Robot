"""Live status, screen messages and the service, with simulated devices."""
import sys
import threading
import os
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aura import mission, protocol, safety, service, status  # noqa: E402
from aura.sensors import LiveSensor  # noqa: E402


class Motion(unittest.TestCase):
    def feed(self, left_dps, right_dps, seconds=1.0):
        detector, t = status.MotionDetector(), 0.0
        while t < seconds:
            detector.update(t, left_dps * t, right_dps * t)
            t += 0.1
        return detector

    def test_still_wheels_are_not_moving(self):
        self.assertIsNone(self.feed(0, 0).kind)

    def test_direction_speed_and_distance(self):
        detector = self.feed(90, 90)
        self.assertEqual(detector.kind, "forward")
        self.assertAlmostEqual(detector.speed_cm_s, 5.2, delta=0.2)
        self.assertAlmostEqual(detector.travel_cm, 4.7, delta=0.7)
        self.assertEqual(self.feed(-90, -90).kind, "backward")
        self.assertEqual(self.feed(90, -90).kind, "turning")


class ShownState(unittest.TestCase):
    def test_moving_only_when_wheels_turn(self):
        for phase in ("STARTING", "MOVING", "DETOUR", "WAITING"):
            self.assertNotEqual(status.display_state(100, None, phase)[0], "MOVING", phase)
        self.assertEqual(status.display_state(100, "forward", "MOVING")[0], "MOVING")

    def test_lifecycle(self):
        show = status.display_state
        self.assertEqual(show(100, None)[0], "READY")
        self.assertEqual(show(100, None, "STARTING")[0], "STARTING")
        self.assertEqual(show(100, None, "WAITING")[0], "WAITING")
        self.assertEqual(show(100, "turning", "LOOKING")[0], "LOOKING")
        self.assertEqual(show(100, None, last=("arrived", 99))[0], "ARRIVED")
        self.assertEqual(show(100, None, last=("stopped by operator", 99))[0], "STOPPED")
        self.assertEqual(show(100, None, last=("arrived", 50))[0], "READY")
        self.assertEqual(show(100, None, fault="x")[0], "SENSOR ERROR")


class Protocol(unittest.TestCase):
    def test_checksum_and_unknowns(self):
        line = protocol.encode("READY", "a|b*c").decode().strip()
        body, check = line.rsplit("*", 1)
        self.assertEqual(int(check, 16), protocol.checksum(body))
        self.assertEqual(body, "A2|READY|abc|-1|-1|-1|-1|-1|-1||0")
        self.assertLess(len(protocol.encode("SENSOR ERROR", "x" * 90, 2300, 25.5, 400, 400, 12.6, 100,
                                            [2300] * 7, 127)), 200)


class SharedSensor(unittest.TestCase):
    def test_fresh_reading_error_and_hang(self):
        sensor = LiveSensor(lambda: 500)
        self.assertEqual(sensor.read(1)[0], 500)
        sensor.close()

        def broken():
            raise OSError("unplugged")
        sensor = LiveSensor(broken)
        with self.assertRaises(OSError):
            sensor.read(1)
        sensor.close()
        release = threading.Event()
        sensor = LiveSensor(release.wait)
        with self.assertRaises(safety.ReadTimeout):
            sensor.read(0.05)
        sensor.close()
        release.set()


class Board:
    """Motors that really advance when stepped, so the service sees motion."""
    MOTOR_LEFT, MOTOR_RIGHT = 1, 2

    def __init__(self, stuck=False):
        self.left = self.right = 0.0
        self.stuck, self.stops = stuck, 0

    def get_motor_encoder(self, motor):
        return self.left if motor == 1 else self.right

    def get_voltage_battery(self):
        return 9.0

    # drive side
    def begin(self):
        pass

    def step(self, error_deg=0.0):
        if not self.stuck:
            self.left += 8
            self.right += 8

    def position_cm(self):
        return (self.left + self.right) / 2 * 0.058

    def turn(self, degrees, tick=None):
        wheel = degrees * 117 / 66.5
        self.left += wheel
        self.right -= wheel

    def back(self, cm, tick=None):
        self.left -= cm / 0.058
        self.right -= cm / 0.058

    def stop(self):
        self.stops += 1


class Eyes:
    """Stands in for the camera processing: the test decides what is 'seen'."""
    code, person = None, 0.0

    def decode(self, jpeg):
        return jpeg

    def qr_text(self, image):
        return self.code

    def objects(self, image):
        return [(0, self.person, 0.4, 0.1, 0.6, 0.9)] if self.person >= 0.45 else []

    def preview(self, jpeg):
        return b"small"


class Camera:
    def latest(self, max_age_s=1.5):
        return bytes(bytearray(b"frame"))       # a new object each time, like a new frame


class Screen:
    ack, last_ack = "", 0.0

    def __init__(self):
        self.lines, self.buttons = [], []

    def send(self, data):
        self.lines.append(data.decode())


class Speaker:
    ok = True

    def __init__(self):
        self.played = []

    def play(self, key):
        self.played.append(key)

    def speaking(self):
        return False

    def wait(self, abort, timeout_s=10.0):
        pass


class WholeService(unittest.TestCase):
    def build(self, mm=1500, stuck=False):
        self.sensor = LiveSensor(lambda: mm)
        self.sensor.sweep, self.sensor.driving = lambda: [-1] * 7, False
        self.sensor.read(1)
        board, screen, speaker = Board(stuck), Screen(), Speaker()
        robot = service.Service(self.sensor, board, lambda abort: board, screen, speaker,
                                countdown_s=0.2, dwell_s=1.0, camera=Camera(), eyes=Eyes(),
                                patients={"P001": "Alex"}, stop_wait_s=5)
        self.addCleanup(self.sensor.close)
        return robot, board, screen, speaker

    def watch(self, robot, seconds, until=None):
        states, end = [], time.monotonic() + seconds
        while time.monotonic() < end:
            robot.tick()
            if not states or states[-1] != robot.state:
                states.append(robot.state)
            if until and until in states and (robot.phase is None or until == "NEXT"):
                break
            time.sleep(0.05)
        return states

    def test_tap_scan_then_greeted_by_name_and_guided(self):
        robot, _, screen, speaker = self.build()
        screen.buttons.append("tap")
        robot.tick()
        self.assertEqual(robot.state, "SCAN")
        self.assertIsNone(robot.phase)              # looking, not moving
        robot.see()                                 # nothing shown yet
        self.assertIsNone(robot.phase)
        robot.eyes.code = "AURA:DEST:A:P001"
        robot.see()
        states = self.watch(robot, 0.15)
        self.assertEqual(states[0], "WELCOME")
        self.assertEqual(robot.detail, "Alex")
        self.assertEqual(speaker.played, ["scan", "welcome_P001"])
        robot._notify("AT_DESTINATION")
        self.assertEqual(speaker.played[-1], "arrived_P001")
        robot.stop()
        self.watch(robot, 4, until="STOPPED")

    def test_a_code_does_nothing_until_the_button_is_tapped(self):
        robot, board, _, speaker = self.build()
        robot.eyes.code = "AURA:DEST:A:P001"
        robot.see()
        robot.handle_code("AURA:DEST:A:P001")
        self.assertIsNone(robot.phase)
        self.assertEqual(speaker.played, [])

    def test_unknown_code_is_refused_and_scanning_continues(self):
        robot, board, _, speaker = self.build()
        robot.tap()
        robot.eyes.code = "AURA:DEST:A:P999"
        robot.see()
        robot.see()
        robot.tick()
        self.assertEqual((robot.state, robot.detail), ("SCAN", "I don't know that code"))
        self.assertIsNone(robot.phase)
        self.assertEqual((board.left, board.right), (0, 0))
        self.assertEqual(speaker.played, ["scan", "unknown_code"])

    def test_scan_can_be_cancelled_and_times_out(self):
        robot, _, _, speaker = self.build()
        robot.tap()
        robot.tap()
        self.assertIsNone(robot.scan_until)
        robot.tap()
        robot.scan_until = time.monotonic() - 1
        robot.tick()
        self.assertEqual(robot.state, "READY")
        self.assertEqual(speaker.played[-1], "scan_timeout")

    def test_seeing_a_person_shows_the_button_and_greets_once(self):
        robot, _, _, speaker = self.build()
        robot.eyes.person = 0.9
        robot.see()
        robot.person_checked_at = -1e9
        robot.see()
        robot.tick()
        self.assertEqual(robot.state, "HELLO")
        self.assertEqual(speaker.played, ["hello"])

    def test_patient_is_told_when_it_cannot_start(self):
        robot, board, _, speaker = self.build(mm=10)
        robot.tap()
        robot.handle_code("AURA:DEST:A")
        self.assertIsNone(robot.phase)
        self.assertEqual(speaker.played, ["scan", "cannot_start"])

    def test_says_the_right_thing_once(self):
        robot, _, _, speaker = self.build()
        robot.stops = ["A", "B"]
        for state, detail in (("MOVING", ""), ("WAITING", "person"), ("MOVING", ""), ("WAITING", "object"),
                              ("LOOKING", ""), ("DETOUR", ""), ("AT_STOP", "A"), ("MOVING", ""),
                              ("AT_DESTINATION", "B"), ("RETURNING", "")):
            robot._notify(state, detail)
        self.assertEqual(speaker.played, ["waiting", "thanks", "looking", "stop_A", "next",
                                          "arrived", "returning"])
        self.assertEqual(robot.goal, "Point B")

    def test_two_stops_wait_for_a_tap_between_them(self):
        robot, _, screen, speaker = self.build()
        mission.DESTINATIONS.update(T=(15, 0), U=(30, 0))
        self.addCleanup(lambda: [mission.DESTINATIONS.pop(k) for k in "TU"])
        self.assertTrue(robot.go("T+U")["ok"])
        states = self.watch(robot, 15, until="NEXT")
        self.assertIn("NEXT", states)
        robot.tick()
        flags = int(screen.lines[-1].split("*")[0].split("|")[-1])
        self.assertEqual(flags & 1, 0)                  # so a touch means "next", not "stop"
        screen.buttons.append("tap")
        self.watch(robot, 25, until="HOME")
        self.assertEqual(robot.last[0], "home")
        self.assertIn("stop_T", speaker.played)
        self.assertIn("next", speaker.played)

    def test_every_spoken_line_is_recorded(self):
        folder = os.path.join(os.path.dirname(service.__file__), "voice")
        named = [f"{line}_{patient}" for patient in service.load_patients()
                 for line in ("welcome", "arrived")]
        named += [f"stop_{place}" for place in mission.DESTINATIONS] + ["next", "make_way"]
        for key in named + ["scan", "scan_timeout"] + list(
                   ("ready", "problem", "hello", "checked_in", "moving", "waiting", "thanks",
                    "looking", "arrived", "returning", "home", "stopped", "help",
                    "unknown_code", "cannot_start", "low_battery")):
            self.assertTrue(os.path.exists(os.path.join(folder, key + ".wav")), key)

    def test_screen_button_starts_and_stops(self):
        robot, _, screen, _ = self.build()
        screen.buttons.append("hold")
        self.watch(robot, 0.6)
        self.assertIsNotNone(robot.phase)
        screen.buttons.append("stop")
        self.watch(robot, 4, until="STOPPED")
        self.assertEqual(robot.last[0], "stopped by operator")

    def test_ready_then_moving_then_home(self):
        robot, board, screen, speaker = self.build()
        mission.DESTINATIONS["T"] = (20, 0)
        self.addCleanup(mission.DESTINATIONS.pop, "T")

        robot.tick()
        self.assertEqual(robot.state, "READY")
        self.assertTrue(robot.go("T")["ok"])
        self.assertFalse(robot.go("T")["ok"])
        states = self.watch(robot, 20, until="HOME")
        self.assertEqual([s for s in states if s != "READY"][0], "STARTING")
        self.assertIn("MOVING", states)
        self.assertIn("ARRIVED", states)
        self.assertEqual(states[-1], "HOME")
        self.assertEqual(speaker.played[0], "moving")
        self.assertEqual(speaker.played[-1], "home")
        self.assertTrue(screen.lines[-1].startswith("A2|HOME|"))

    def test_stop_command(self):
        robot, board, _, speaker = self.build()
        robot.go("A")
        self.watch(robot, 0.8)
        robot.stop()
        states = self.watch(robot, 4, until="STOPPED")
        self.assertIn("STOPPED", states)
        self.assertEqual(robot.last[0], "stopped by operator")
        self.assertGreater(board.stops, 0)

    def test_blocked_wheels_end_the_run(self):
        robot, _, _, _ = self.build(stuck=True)
        robot.go("A")
        self.watch(robot, 25, until="STOPPED")
        self.assertEqual(robot.last[0], "my wheels are blocked, please help")

    def test_refuses_bad_requests(self):
        robot, _, _, _ = self.build(mm=10)
        self.assertFalse(robot.go("A")["ok"])
        self.assertFalse(robot.go("Z")["ok"])
        self.assertIsNone(robot.phase)


if __name__ == "__main__":
    unittest.main()
