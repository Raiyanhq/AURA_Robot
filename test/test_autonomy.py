"""Heading, the sensor servo, camera positions and codes, all with simulated inputs."""
import math
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from aura import odometry, sensors, vision  # noqa: E402

CM_PER_DEGREE = math.pi * 6.65 / 360


class Pose(unittest.TestCase):
    def test_drive_turn_drive(self):
        pose, left, right = odometry.Pose(), 0.0, 0.0
        pose.update(left, right)
        left += 100 / CM_PER_DEGREE
        right += 100 / CM_PER_DEGREE
        pose.update(left, right)
        wheel = math.radians(90) * 11.7 / 2 / CM_PER_DEGREE
        left, right = left + wheel, right - wheel
        pose.update(left, right)
        self.assertAlmostEqual(pose.x, 100, delta=0.5)
        self.assertAlmostEqual(pose.heading, 90, delta=0.5)
        turn, distance = pose.towards(0, 0)
        self.assertAlmostEqual(abs(turn), 90, delta=1)
        self.assertAlmostEqual(distance, 100, delta=0.5)


class Heading(unittest.TestCase):
    def turn(self, pose, degrees, wheels, imu_sign=1):
        """Wheels report 'wheels' degrees of turning; the robot really turns 'degrees'."""
        state = getattr(self, "state", [0.0, 0.0, 100.0])
        for _ in range(10):
            wheel = math.radians(wheels / 10) * 11.7 / 2 / CM_PER_DEGREE
            state = [state[0] + wheel, state[1] - wheel, state[2] + imu_sign * degrees / 10]
            pose.update(state[0], state[1], state[2] % 360)
        self.state = state

    def test_motion_sensor_overrides_slipping_wheels_either_way_up(self):
        for imu_sign in (1, -1):
            pose, self.state = odometry.Pose(), [0.0, 0.0, 100.0]
            pose.update(0, 0, 100.0)
            self.turn(pose, 90, 90, imu_sign)           # learns which way the IMU counts
            self.turn(pose, 60, 90, imu_sign)           # wheels slip on the next turn
            self.assertAlmostEqual(pose.heading, 150, delta=2, msg=imu_sign)

    def test_works_without_a_motion_sensor(self):
        pose, self.state = odometry.Pose(), [0.0, 0.0, 0.0]
        pose.update(0, 0)
        wheel = math.radians(90) * 11.7 / 2 / CM_PER_DEGREE
        pose.update(wheel, -wheel, None)
        self.assertAlmostEqual(pose.heading, 90, delta=0.5)


class CameraPositions(unittest.TestCase):
    def test_a_lower_box_is_a_nearer_thing(self):
        def box(bottom):
            return [(56, 0.9, 0.45, 0.2, 0.55, bottom)]
        near = vision.floor_positions(box(0.90), 12, 0.5)
        far = vision.floor_positions(box(0.62), 12, 0.5)
        self.assertEqual(len(near), 3)
        self.assertLess(near[1][1], far[1][1])
        self.assertAlmostEqual(near[1][0], 0, delta=1)
        self.assertAlmostEqual(near[1][1], 22, delta=3)

    def test_unknown_distances_and_other_things_are_ignored(self):
        self.assertEqual(vision.floor_positions([(0, 0.9, 0.4, 0.0, 0.6, 1.0)], 12, 0.5), [])
        self.assertEqual(vision.floor_positions([(0, 0.9, 0.4, 0.0, 0.6, 0.4)], 12, 0.5), [])
        self.assertEqual(vision.floor_positions([(4, 0.9, 0.4, 0.2, 0.6, 0.8)], 12, 0.5), [])


class SensorServo(unittest.TestCase):
    def build(self, read=None):
        moves = []
        angle = [None]

        def point(a):
            angle[0] = a
            moves.append(a)
        scanner = sensors.Scanner(read or (lambda: 400 if angle[0] == 40 else 2300), point,
                                  lambda: moves.append("off"), settle_s=0, rest_s=0.05)
        self.addCleanup(scanner.close)
        return scanner, moves

    def test_stays_still_until_asked(self):
        scanner, moves = self.build()
        time.sleep(0.4)
        self.assertEqual(moves, [90, "off"])            # centred once, then left alone
        self.assertEqual(scanner.read(1)[0], 2300)

    def test_one_look_then_still_again(self):
        scanner, moves = self.build()
        time.sleep(0.2)
        del moves[:]
        self.assertEqual(scanner.look(timeout_s=2)[40], 400)
        self.assertEqual(scanner.sweep(), [400, 2300, 2300, 2300, 2300, 2300, 2300])
        time.sleep(0.3)
        self.assertEqual(moves, list(sensors.Scanner.LOOK) + ["off"])
        self.assertEqual(scanner.read(1)[0], 2300)      # a side reading is not the way ahead

    def test_mounting_offset_is_corrected(self):
        moves = []
        scanner = sensors.Scanner(lambda: 500, moves.append, settle_s=0, trim=-35)
        self.addCleanup(scanner.close)
        scanner.look((40, 90, 140), timeout_s=2)
        time.sleep(0.2)
        self.assertEqual(set(moves), {5, 55, 105})      # "90" is commanded as 55

    def test_holds_centre_while_driving(self):
        scanner, moves = self.build()
        time.sleep(0.2)
        del moves[:]
        scanner.driving = True
        time.sleep(0.3)
        self.assertEqual(moves, [90])

    def test_failing_sensor_does_not_keep_the_servo_moving(self):
        def broken():
            raise OSError("stuck")
        scanner, moves = self.build(broken)
        time.sleep(0.2)
        self.assertEqual(scanner.look(timeout_s=3), {})
        time.sleep(1.2)
        self.assertLessEqual(len([m for m in moves if m != "off"]), 3)


class Camera(unittest.TestCase):
    def test_takes_the_newest_whole_frame_from_the_stream(self):
        old, new = b"\xff\xd8old\xff\xd9", b"\xff\xd8new\xff\xd9"
        self.assertEqual(vision.last_frame(old + new + b"\xff\xd8ha"), (new, b"\xff\xd8ha"))
        self.assertEqual(vision.last_frame(b"\xff\xd8half"), (None, b"\xff\xd8half"))

    def test_stream_delivers_a_frame_then_reports_silence(self):
        code = "import sys,time; sys.stdout.buffer.write(b'\\xff\\xd8x\\xff\\xd9'); sys.stdout.flush(); time.sleep(5)"
        camera = vision.Camera([sys.executable, "-c", code])
        self.addCleanup(camera.close)
        for _ in range(100):
            if camera.latest():
                break
            time.sleep(0.05)
        self.assertEqual(camera.latest(), b"\xff\xd8x\xff\xd9")
        time.sleep(0.3)
        self.assertIsNone(camera.latest(0.2))

    def test_only_known_codes_and_no_patient_details(self):
        places, patients = {"A": [], "B": []}, {"P001": "Alex"}
        self.assertEqual(vision.parse_code("AURA:DEST:A:P001", places, patients), (["A"], "P001"))
        self.assertEqual(vision.parse_code("AURA:DEST:A+B:P001", places, patients), (["A", "B"], "P001"))
        self.assertEqual(vision.parse_code("AURA:DEST:B", places, patients), (["B"], None))
        for text in (None, "", "A", "AURA:DEST:", "AURA:DEST:Z", "AURA:DEST:A:P999",
                     "AURA:DEST:A+Z", "AURA:DEST:A+A+A+A", "AURA:DEST:A:Alex", "http://x"):
            self.assertIsNone(vision.parse_code(text, places, patients), text)


if __name__ == "__main__":
    unittest.main()
