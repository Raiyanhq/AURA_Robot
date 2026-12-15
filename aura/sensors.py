"""One thread owns the range sensor, so the screen and the run loop share live readings."""
import threading
import time

from .safety import ReadTimeout


class LiveSensor:
    def __init__(self, read_mm, clock=time.monotonic, period_s=0.02):
        self._read_mm, self._clock, self._period = read_mm, clock, period_s
        self._latest = (None, -1e9, None)       # mm, read started at, error
        self._fresh = threading.Condition()
        self._closed = False
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        failed = 0
        while not self._closed:
            started = self._clock()
            mm = error = None
            try:
                mm = self._read_mm()
            except Exception as problem:
                error = problem
            with self._fresh:
                self._latest = (mm, started, error)
                self._fresh.notify_all()
            failed = 0 if error is None else failed + 1
            if failed in (1, 4):
                print("sensor read failed:", type(error).__name__, error, flush=True)
            time.sleep(self._period if failed == 0 else 0.05 if failed < 4 else 0.5)

    def read(self, timeout_s):
        """A reading that started after this call. Raises if none arrives in time."""
        asked = self._clock()
        with self._fresh:
            if not self._fresh.wait_for(lambda: self._latest[1] >= asked, timeout_s):
                raise ReadTimeout()
            mm, started, error = self._latest
        if error:
            raise error
        return mm, started

    def latest(self):
        """(mm or None, age in seconds, error or None) without waiting."""
        with self._fresh:
            mm, started, error = self._latest
        return mm, self._clock() - started, error

    def close(self):
        self._closed = True


class Scanner(LiveSensor):
    """The range sensor on its servo. It stays pointed straight ahead and moves only for a look().

    To spare the servo it is also powered off once it has settled, except while driving, when it
    holds centre so vibration cannot turn it. Angles are nominal: 90 is straight ahead and lower
    angles point to the robot's right. trim corrects how this servo is mounted.
    """
    ANGLES = (40, 55, 70, 90, 110, 125, 140)
    LOOK = (70, 55, 40, 90, 110, 125, 140, 90)      # one pass, checking ahead again halfway

    def __init__(self, read_mm, point, release=lambda: None, clock=time.monotonic,
                 settle_s=0.11, rest_s=0.5, trim=0):
        self._point, self._release, self._raw = point, release, read_mm
        self._settle, self._rest = settle_s, rest_s
        self.trim, self.driving = trim, False
        self.seen = {}                  # angle -> (mm, time)
        self._queue, self._looked, self._found = [], threading.Event(), {}
        self._angle, self._powered, self._moved_at = None, False, 0.0
        super().__init__(self._sample, clock)

    def look(self, angles=LOOK, timeout_s=6.0):
        """Point at each angle and come back. Returns {angle: mm}. Only while standing still."""
        self._looked.clear()
        self._found = found = {}
        self._queue = list(angles)
        self._looked.wait(timeout_s)
        return dict(found)

    def recentre(self, trim):
        self.trim, self._angle = trim, None

    def _move(self, angle):
        travel = 50 if self._angle is None else abs(angle - self._angle)
        self._point(max(0, min(180, angle + self.trim)))
        time.sleep(self._settle * min(2.0, travel / 25))
        self._angle, self._powered, self._moved_at = angle, True, self._clock()

    def _sample(self):
        looking = bool(self._queue)
        if looking:
            self._move(self._queue[0])
        elif self._angle != 90 or (self.driving and not self._powered):
            self._move(90)
        elif self._powered and not self.driving and self._clock() - self._moved_at >= self._rest:
            self._release()
            self._powered = False
        try:
            mm = self._raw()
        except Exception:
            if looking:                 # give up the look rather than keep moving
                self._queue = []
                self._looked.set()
            raise
        now = self._clock()
        self.seen[self._angle] = (mm, now)
        if looking:
            self._found[self._angle] = mm
            self._queue.pop(0)
            if not self._queue:
                self._looked.set()
        ahead = self.seen.get(90)       # side readings are never reported as the way ahead
        return ahead[0] if ahead and now - ahead[1] <= 1.5 else None

    def sweep(self, max_age_s=8.0):
        now = self._clock()
        return [self.seen[a][0] if a in self.seen and now - self.seen[a][1] <= max_age_s else -1
                for a in self.ANGLES]
