"""The command socket and the screen cable, exercised with stand-ins on this computer."""
import contextlib
import io
import json
import os
import pty
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aura import ctl, hardware, service  # noqa: E402


class CommandSocket(unittest.TestCase):
    def test_ctl_reaches_service(self):
        class Fake:
            def handle(self, request):
                return {"ok": True, "got": request}

        path = tempfile.mktemp(prefix="aura", dir="/tmp")
        closing = threading.Event()
        server = threading.Thread(target=service.serve, args=(Fake(), closing, path))
        server.start()
        old, ctl.SOCKET = ctl.SOCKET, path
        try:
            for _ in range(50):
                if os.path.exists(path):
                    break
                time.sleep(0.02)
            out = io.StringIO()
            with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as done:
                ctl.main(["go", "A"])
            self.assertEqual(done.exception.code, 0)
            self.assertEqual(json.loads(out.getvalue())["got"], {"cmd": "go", "to": "A"})
        finally:
            ctl.SOCKET = old
            closing.set()
            server.join()


class ScreenCable(unittest.TestCase):
    def test_send_reply_and_screenshot(self):
        master, slave = pty.openpty()
        screen = hardware.Screen(os.ttyname(slave))
        screen.send(b"A1|x\n")
        self.assertEqual(os.read(master, 100), b"A1|x\n")
        os.write(master, b"ACK|2|5|200000|READY\n")
        time.sleep(0.05)
        screen.send(b"A1|y\n")
        self.assertEqual(screen.ack, "ACK|2|5|200000|READY")

        pixels = (b"\x08\x41" * 240) * 320      # dark, high byte first

        def device():
            seen = b""
            while b"SHOT\n" not in seen:
                seen += os.read(master, 200)
            data = b"ACK|2|6|1|READY\nSHOT 240 320\n" + pixels
            while data:
                data = data[os.write(master, data[:4096]):]

        threading.Thread(target=device, daemon=True).start()
        with tempfile.TemporaryDirectory() as folder:
            raw, png = os.path.join(folder, "s.raw"), os.path.join(folder, "s.png")
            self.assertEqual(screen.screenshot(raw, timeout_s=10), 240 * 320 * 2)
            self.assertEqual(Path(raw).read_bytes(), pixels)
            subprocess.run([sys.executable, "-B", str(ROOT / "scripts/screenshot.py"), raw, png], check=True)
            self.assertEqual(Path(png).read_bytes()[:4], b"\x89PNG")
        screen._close()
        os.close(master)
        os.close(slave)

    def test_camera_frames_arrive_whole_and_wait_for_the_screen(self):
        master, slave = pty.openpty()
        screen = hardware.Screen(os.ttyname(slave))
        screen.send(b"x\n")
        self.assertEqual(os.read(master, 100), b"x\n")
        picture, got = os.urandom(12000), []
        expected = b"J|12000\n" + picture

        def device():
            data = b""
            while len(data) < len(expected):
                data += os.read(master, 4096)
            got.append(data)

        reader = threading.Thread(target=device, daemon=True)
        reader.start()
        screen.send_frame(picture)
        reader.join(5)
        self.assertEqual(got, [expected])
        self.assertFalse(screen.frame_ready())          # still drawing
        os.write(master, b"FR\nBTN|tap\n")
        time.sleep(0.05)
        screen.poll()
        self.assertTrue(screen.frame_ready())
        self.assertEqual(screen.buttons, ["tap"])
        screen._close()
        os.close(master)
        os.close(slave)

    def test_missing_screen_is_harmless(self):
        screen = hardware.Screen("/dev/does-not-exist")
        screen.send(b"A1|x\n")
        self.assertIsNone(screen.fd)


class SensorReconnect(unittest.TestCase):
    def test_missing_or_stuck_sensor_is_reported_then_reopened(self):
        opened = []

        class Chip:
            def read_range_single(self, safe_infinity):
                if len(opened) == 2:
                    raise OSError("stuck")
                return 8190

        def connect():
            opened.append(1)
            if len(opened) == 1:
                raise OSError("not there")
            return Chip()

        read = hardware.distance_reader(connect)
        self.assertRaises(OSError, read)        # could not open
        self.assertRaises(OSError, read)        # opened, but stuck
        self.assertEqual(read(), 2300)          # reopened and working
        self.assertEqual(read(), 2300)
        self.assertEqual(len(opened), 3)

    def test_chip_left_on_the_wrong_page_is_recovered_without_a_power_cycle(self):
        page = {"wrong": True}

        class Chip:
            def read_range_single(self, safe_infinity):
                return 640

        def connect():
            if page["wrong"]:
                raise OSError("reads as a different device")
            return Chip()

        def recover():
            page["wrong"] = False
            return True

        self.assertEqual(hardware.distance_reader(connect, recover)(), 640)

    def test_one_glitch_is_retried_without_reopening(self):
        opened, reads = [], []

        class Chip:
            def read_range_single(self, safe_infinity):
                reads.append(1)
                if len(reads) == 1:
                    raise OSError("glitch")
                return 500

        read = hardware.distance_reader(lambda: opened.append(1) or Chip())
        self.assertEqual(read(), 500)
        self.assertEqual(len(opened), 1)

    def test_absent_chip_still_reports_a_fault(self):
        def connect():
            raise OSError("not there")

        self.assertRaises(OSError, hardware.distance_reader(connect, lambda: False))


if __name__ == "__main__":
    unittest.main()
