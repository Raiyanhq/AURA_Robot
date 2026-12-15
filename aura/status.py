"""What is really happening, decided from measurements. No hardware imports."""
import math
from collections import deque


class MotionDetector:
    """Turns wheel encoder samples into speed, direction and distance travelled."""

    def __init__(self, wheel_diameter_mm=66.5, window_s=0.35, threshold_dps=8.0):
        self.cm_per_degree = math.pi * wheel_diameter_mm / 10 / 360
        self.window_s, self.threshold_dps = window_s, threshold_dps
        self.samples = deque()
        self.previous = None
        self.travel_cm = 0.0
        self.kind, self.speed_cm_s = None, 0.0

    def update(self, now, left_deg, right_deg):
        if self.previous:
            self.travel_cm += (abs(left_deg - self.previous[0]) + abs(right_deg - self.previous[1])) / 2 \
                * self.cm_per_degree
        self.previous = (left_deg, right_deg)
        self.samples.append((now, left_deg, right_deg))
        while len(self.samples) > 2 and now - self.samples[1][0] >= self.window_s:
            self.samples.popleft()
        start, left0, right0 = self.samples[0]
        elapsed = now - start
        self.kind, self.speed_cm_s = None, 0.0
        if elapsed > 0.05:
            left, right = (left_deg - left0) / elapsed, (right_deg - right0) / elapsed
            if max(abs(left), abs(right)) >= self.threshold_dps:
                self.speed_cm_s = (abs(left) + abs(right)) / 2 * self.cm_per_degree
                if left * right < 0:
                    self.kind = "turning"
                else:
                    self.kind = "forward" if left + right > 0 else "backward"
        return self.kind


def display_state(now, motion, phase=None, goal="Point A", last=None, fault=None,
                  moved_at=-1e9, hold_s=0.4, result_s=12.0):
    """Return (STATE, detail).

    motion: MotionDetector.kind. phase: None when no run is active, else the run's current
    phase. last: (reason, finished_at) of the previous run. MOVING is shown only when the
    wheels are measurably turning (plus a short hold to stop flicker between steps).
    """
    if motion:
        if phase == "LOOKING" and motion == "turning":
            return "LOOKING", "finding another way"
        if phase is None:
            return "MOVING", "wheels turning"
        if phase == "RETURNING":
            goal = "start"
        if motion == "turning":
            return "TURNING", "steering around"
        return "MOVING", "going around" if phase == "DETOUR" else f"to {goal}"
    if fault:
        return "SENSOR ERROR", fault
    if phase is not None:
        if phase == "WAITING":
            return "WAITING", "something is in the way"
        if phase == "BLOCKED":
            return "WAITING", "please clear a little room"
        if phase == "HELP":
            return "WAITING", "please ask a staff member"
        if phase == "LOOKING":
            return "LOOKING", "finding another way"
        if phase == "AT_STOP":
            return "NEXT", "tap when ready for your next stop"
        if phase == "AT_DESTINATION":
            return "ARRIVED", f"at {goal}, returning soon"
        if phase == "RETURNING":
            return "RETURNING", "going back to start"
        if now - moved_at < hold_s:
            return "MOVING", f"to {goal}"
        return "STARTING", "stand clear"
    if last and now - last[1] < result_s:
        if last[0] == "home":
            return "HOME", "back where I started"
        if last[0] == "arrived":
            return "ARRIVED", f"you have reached {goal}"
        return "STOPPED", last[0]
    return "READY", "tap the screen to check in"
