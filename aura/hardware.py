"""Raspberry Pi devices. Hardware libraries are imported only when a device is created."""
import math
import os
import select
import subprocess
import threading
import time

from . import config, protocol
from .safety import Aborted

SPEAKER = "plughw:CARD=UACDemoV10"
# The speaker is powered from the Pi's USB port. At 100% it browns out: the speaker drops off,
# other USB devices reset and the Pi can reboot. Raise only with a stronger power supply.
VOLUME = os.environ.get("AURA_VOLUME", "50")
MIXER = ["amixer", "-q", "-c", "UACDemoV10", "sset", "PCM", VOLUME + "%", "unmute"]
VOICE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voice")
SCREEN_PORT = "/dev/serial/by-path/platform-3f980000.usb-usb-0:1.2:1.0-port0"
OUT_OF_RANGE = 2300     # VL53L0X reaches 2.3 m; larger raw values (8190) mean nothing in range


class Locked:
    """Serialises calls to a device shared between threads."""

    def __init__(self, device):
        self._device, self._lock = device, threading.Lock()

    def __getattr__(self, name):
        value = getattr(self._device, name)
        if not callable(value):
            return value

        def call(*args, **kwargs):
            with self._lock:
                return value(*args, **kwargs)
        return call


def unstick_distance_sensor(bus="/dev/i2c-1", addresses=(0x2A, 0x29)):
    """Put the range chip back on its normal register page. No power cycle needed.

    Every reading switches register pages and switches back. A restart in the middle leaves the
    chip on the other page: it still answers, but reads as a different device and every open
    fails. Returns True if a chip accepted the writes.
    """
    import fcntl
    i2c_slave = 0x0703
    found = False
    for address in addresses:
        handle = os.open(bus, os.O_RDWR)
        try:
            fcntl.ioctl(handle, i2c_slave, address)
            for register, value in ((0xFF, 0x00), (0x00, 0x01), (0xFF, 0x00), (0x80, 0x00)):
                os.write(handle, bytes((register, value)))
            found = True
        except OSError:
            pass                        # nothing answers at this address
        finally:
            os.close(handle)
    return found


def distance_reader(connect=None, recover=None):
    """Raw single readings. Errors raise (the easy driver silently turns them into 0).

    The sensor is opened on first use and reopened after any error, so a sensor that is missing
    or stuck shows as a fault instead of stopping the program from starting. If it will not
    open, it is put back on its normal register page and tried once more.
    """
    if connect is None:
        def connect():
            from di_sensors.distance_sensor import DistanceSensor
            return DistanceSensor()
        recover = recover or unstick_distance_sensor
    sensor = None

    def open_sensor():
        try:
            return connect()
        except Exception:
            if recover is None or not recover():
                raise
            return connect()

    def read_mm():
        nonlocal sensor
        try:
            if sensor is None:
                sensor = open_sensor()
            try:
                mm = sensor.read_range_single(safe_infinity=False)
            except Exception as glitch:     # reopening takes half a second: try again first
                print("sensor glitch:", type(glitch).__name__, glitch, flush=True)
                if recover:
                    recover()
                mm = sensor.read_range_single(safe_infinity=False)
            return min(mm, OUT_OF_RANGE)
        except Exception:
            sensor = None
            raise
    return read_mm


def center_servo():
    """Point the range sensor straight ahead, then release the servo."""
    import easygopigo3
    servo = easygopigo3.EasyGoPiGo3().init_servo("SERVO1")
    servo.rotate_servo(90 + config.load()["servo_trim"])
    time.sleep(0.6)
    servo.disable_servo()


def imu_reader(port, lock):
    """A function returning the compass-free heading in degrees, or None if the IMU is silent.

    lock is the motor board's lock: the AD ports are reached through the same board.
    """
    from di_sensors import BNO055
    from di_sensors.inertial_measurement_unit import InertialMeasurementUnit
    with lock:
        imu = InertialMeasurementUnit(bus=port)
        imu.BNO055.set_mode(BNO055.OPERATION_MODE_IMUPLUS)  # no magnetometer: motors disturb it
    failures = [0]

    def heading():
        if failures[0] >= 20:
            return None                     # given up: the wheels alone will do
        try:
            with lock:
                value = imu.read_euler()[0]
            failures[0] = 0
            return value
        except Exception:
            failures[0] += 1
            return None
    return heading


class Drive:
    """Moves in short position steps, so the wheels stop by themselves if commands stop.

    Both wheels are steered from the same starting point, so one that lags catches up instead
    of letting the robot drift off line.
    """

    def __init__(self, speed_dps=110, step_deg=40, gpg=None, abort=None):   # 40 deg is 2.3 cm
        if gpg is None:
            import gopigo3
            gpg = gopigo3.GoPiGo3()
        self.gpg, self.abort = gpg, abort
        self.motors = (self.gpg.MOTOR_LEFT, self.gpg.MOTOR_RIGHT)
        self.step_deg = step_deg
        self.base, self.steer = None, 0.0
        self.gpg.set_motor_limits(sum(self.motors), dps=speed_dps)

    def _encoders(self):
        return [self.gpg.get_motor_encoder(m) for m in self.motors]

    def begin(self):
        """Start a new straight line from here."""
        self.base, self.steer = self._encoders(), 0.0

    def step(self, error_deg=0.0):
        """Advance. error_deg: how far right the robot should turn to be back on line."""
        if self.base is None:
            self.begin()
        progress = sum(now - start for now, start in zip(self._encoders(), self.base)) / 2
        self.steer = max(-45.0, min(45.0, self.steer + 0.25 * error_deg))
        for motor, start, side in zip(self.motors, self.base, (1, -1)):
            self.gpg.set_motor_position(motor, start + progress + self.step_deg + side * self.steer)

    def stop(self):
        self.gpg.set_motor_dps(sum(self.motors), 0)
        self.base = None

    def position_cm(self):
        degrees = sum(self._encoders()) / 2
        return degrees / 360 * math.pi * self.gpg.WHEEL_DIAMETER / 10

    def _move(self, targets, tick, timeout_s):
        """Drive each wheel to its target. Close enough counts when the wheels have settled."""
        for motor, target in zip(self.motors, targets):
            self.gpg.set_motor_position(motor, target)
        began = time.monotonic()
        last, still_since, retried = self._encoders(), began, False
        while True:
            time.sleep(0.04)
            now, positions = time.monotonic(), self._encoders()
            if tick:
                tick()
            if self.abort is not None and self.abort.is_set():
                self.stop()
                raise Aborted()
            short = max(abs(p - t) for p, t in zip(positions, targets))
            if short <= 6:
                break
            if max(abs(p - q) for p, q in zip(positions, last)) > 2:
                last, still_since = positions, now
            elif now - still_since > 0.6:
                if short <= 25:
                    break                       # settled a little short: fine, it gets checked
                if not retried:
                    retried, still_since = True, now
                    for motor, target in zip(self.motors, targets):
                        self.gpg.set_motor_position(motor, target)
            if now - began > timeout_s or (retried and now - still_since > 1.5):
                self.stop()
                if short > 60:
                    raise RuntimeError("wheels would not turn (check the batteries)")
                break
        self.stop()

    def turn(self, degrees, tick=None, timeout_s=8.0):
        """Turn in place; positive is to the right."""
        wheel = degrees * self.gpg.WHEEL_BASE_WIDTH / self.gpg.WHEEL_DIAMETER
        self._move([p + side * wheel for p, side in zip(self._encoders(), (1, -1))], tick, timeout_s)

    def back(self, cm, tick=None, timeout_s=6.0):
        wheel = cm * 10 / (math.pi * self.gpg.WHEEL_DIAMETER) * 360
        self._move([p - wheel for p in self._encoders()], tick, timeout_s)


class DryDrive:
    """Stands in for the motors in a dry run. Sends nothing."""

    def __init__(self):
        self.steps = 0

    def begin(self):
        pass

    def step(self, error_deg=0.0):
        self.steps += 1

    def position_cm(self):
        return self.steps * 0.45        # pretend: about 9 cm/s at 20 steps/s

    def turn(self, degrees, tick=None):
        print(f"dry run: would turn {degrees:.0f} degrees")

    def back(self, cm, tick=None):
        print(f"dry run: would back up {cm:.0f} cm")

    def stop(self):
        print(f"dry run: would have driven for {self.steps} control steps")


class Speaker:
    """Plays the recorded voice lines in aura/voice. play() returns at once."""

    def __init__(self, device=SPEAKER, mixer=MIXER):
        self.device, self.mixer, self.playing = device, mixer, None
        self.ok = self._set_volume()

    def _set_volume(self):
        """A speaker that resets comes back quiet, so this is repeated before every line."""
        try:
            return subprocess.run(self.mixer, capture_output=True, timeout=5).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def speaking(self):
        return bool(self.playing) and self.playing.poll() is None

    def wait(self, abort, timeout_s=10.0):
        """Let the current sentence finish, unless stopped."""
        deadline = time.monotonic() + timeout_s
        while self.speaking() and time.monotonic() < deadline:
            if abort.wait(0.05):
                return

    def play(self, key):
        path = os.path.join(VOICE_DIR, f"{key}.wav")
        if not os.path.exists(path):
            return
        if self.speaking():
            self.playing.terminate()
            self.playing.wait()
        self.ok = self._set_volume()
        self.playing = subprocess.Popen(["aplay", "-q", "-D", self.device, path])


class Screen:
    """The ESP32 screen over USB serial. Unplugging it never disturbs the robot."""

    def __init__(self, port=SCREEN_PORT):
        self.port, self.fd, self.buffer = port, None, b""
        self.retry_at = self.last_ack = -1e9
        self.ack = ""
        self.buttons = []
        self.frame_done, self.frame_sent_at = True, -1e9
        self.frames_shown = 0

    def _open(self):
        import termios
        if time.monotonic() < self.retry_at:
            return
        self.retry_at = time.monotonic() + 3
        try:
            fd = os.open(self.port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
            attrs = termios.tcgetattr(fd)
            attrs[0] = attrs[1] = attrs[3] = 0
            attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
            attrs[4] = attrs[5] = getattr(termios, "B460800", termios.B115200)
            termios.tcsetattr(fd, termios.TCSANOW, attrs)
            self.fd, self.buffer = fd, b""
        except OSError:
            pass

    def _close(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None

    def _write(self, data):
        view, deadline = memoryview(data), time.monotonic() + 0.6
        while view:
            try:
                view = view[os.write(self.fd, view):]
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise
                select.select([], [self.fd], [], 0.05)

    def frame_ready(self):
        """True once the screen has drawn the last picture (or clearly never will)."""
        return self.frame_done or time.monotonic() - self.frame_sent_at > 1.0

    def send_frame(self, jpeg):
        self.frame_done, self.frame_sent_at = False, time.monotonic()
        self.send(b"J|%d\n" % len(jpeg) + jpeg)

    def poll(self):
        if self.fd is not None:
            try:
                self._listen()
            except OSError:
                self._close()

    def send(self, data):
        if self.fd is None:
            self._open()
        if self.fd is None:
            return
        try:
            self._write(data)
            self._listen()
        except BlockingIOError:
            pass
        except OSError:
            self._close()

    def _listen(self):
        try:
            self.buffer = (self.buffer + os.read(self.fd, 512))[-1024:]
        except BlockingIOError:
            return
        *lines, self.buffer = self.buffer.split(b"\n")
        for line in lines:
            if line.strip() == b"FR":
                self.frame_done = True
                self.frames_shown += 1
            elif line.startswith(b"BTN|"):
                self.buttons.append(line[4:].decode("ascii", "replace").strip())
            elif line.startswith(b"ACK|"):
                self.ack, self.last_ack = line.decode("ascii", "replace").strip(), time.monotonic()

    def screenshot(self, path, timeout_s=45):
        """Ask the screen for its pixels (RGB565) and save them. Returns the byte count."""
        if self.fd is None:
            raise OSError("screen not connected")
        import termios
        termios.tcflush(self.fd, termios.TCIFLUSH)
        os.write(self.fd, b"SHOT\n")
        termios.tcdrain(self.fd)
        fast = termios.tcgetattr(self.fd)
        slow = fast[:4] + [termios.B115200, termios.B115200] + fast[6:]
        termios.tcsetattr(self.fd, termios.TCSANOW, slow)    # the screen replies at this speed
        try:
            return self._read_shot(path, timeout_s)
        finally:
            termios.tcsetattr(self.fd, termios.TCSANOW, fast)

    def _read_shot(self, path, timeout_s):
        data, deadline = b"", time.monotonic() + timeout_s
        size = None
        while time.monotonic() < deadline:
            try:
                data += os.read(self.fd, 8192)
            except BlockingIOError:
                time.sleep(0.01)
                continue
            if size is None:
                start = data.find(b"SHOT 240 320\n")
                if start >= 0:
                    data, size = data[start + 13:], 240 * 320 * 2
            if size is not None and len(data) >= size:
                with open(path, "wb") as out:
                    out.write(data[:size])
                return size
        raise OSError(f"screen sent only {len(data)} bytes")
