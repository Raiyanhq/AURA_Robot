"""One patient visit: guide to each stop in turn, then come back and face as before."""
import json
import math
import time
from pathlib import Path

from . import odometry, safety
from .nav import GiveUp



def load_places(path=Path(__file__).with_name("places.json")):
    """(destinations, checkpoints) in cm from home, as (ahead, to the right).

    A place may list checkpoints to pass on the way: {"ahead": 300, "right": 0, "via": [[150, 80]]}
    """
    places = json.loads(Path(path).read_text())
    spots = {name: (place["ahead"], place["right"]) for name, place in places.items()}
    via = {name: [(a, r) for a, r in place.get("via", [])] for name, place in places.items()}
    return spots, via


DESTINATIONS, CHECKPOINTS = load_places()


class Mission:
    def __init__(self, navigator, notify, aborted=lambda: False, wait_to_continue=lambda: True,
                 clock=time.monotonic, sleep=time.sleep, dwell_s=8.0, places=None):
        self.navigator, self.notify, self.aborted = navigator, notify, aborted
        self.wait_to_continue = wait_to_continue    # True when the patient asks for the next stop
        self.clock, self.sleep, self.dwell_s = clock, sleep, dwell_s
        self.places, self.via = (places, {}) if places else (DESTINATIONS, CHECKPOINTS)
        self.heading_home, self.later_cm = False, 0.0
        navigator.notify = self._relay

    @property
    def togo_cm(self):
        return self.navigator.remaining_cm + self.later_cm

    def _relay(self, state, detail=""):
        if state == "MOVING" and self.heading_home:
            state = "RETURNING"
        self.notify(state, detail)

    def _pause(self):
        until = self.clock() + self.dwell_s
        while self.clock() < until:
            if self.aborted():
                raise safety.Aborted()
            self.sleep(0.1)

    def _travel(self, points):
        """Go through each point in turn. 'arrived', or why not."""
        reason = "arrived"
        for point in points:
            reason = self.navigator.go(point)
            if reason != "arrived":
                break
        self.navigator.remaining_cm = 0.0
        return reason

    def run(self, stops, come_back=True):
        """stops: e.g. ["A", "B"]. Returns 'home', 'arrived' or the reason it stopped."""
        nav = self.navigator
        nav.sync()
        nav.pose.reset()
        points = [(0, 0)] + [self.places[s] for s in stops]
        between = getattr(nav, "distance_to", math.dist)
        legs = [between(a, b) for a, b in zip(points, points[1:])]
        try:
            self.heading_home = False
            if hasattr(nav, "prepare"):
                nav.prepare()
            for index, stop in enumerate(stops):
                self.later_cm = sum(legs[index + 1:])
                reason = self._travel(self.via.get(stop, []) + [self.places[stop]])
                if reason != "arrived":
                    return reason
                if index < len(stops) - 1:
                    self.notify("AT_STOP", stop)
                    if not self.wait_to_continue():
                        break                       # nobody asked for the next stop: go home
                else:
                    self.notify("AT_DESTINATION", stop)
                    self._pause()
            self.later_cm = 0.0
            if not come_back:
                return "arrived"
            self.heading_home = True
            self.notify("RETURNING", "going back to start")
            # back past the same checkpoints, newest first
            back = [p for stop in reversed(stops[:index + 1]) for p in reversed(self.via.get(stop, []))]
            reason = self._travel(back + [(0, 0)])
            if reason != "arrived":
                return reason
            if hasattr(nav, "settle"):
                nav.settle()                        # exactly home, ready for the next trip
            nav.face(0.0)                           # stand as it did at the start
            return "home"
        except safety.Aborted:
            return "stopped by operator"
        except safety.ReadTimeout:
            return "distance sensor timed out, please help"
        except GiveUp as stop:
            return str(stop)
        except Exception as error:
            return f"error: {type(error).__name__}: {error}"
        finally:
            nav.drive.stop()
            nav.remaining_cm = self.later_cm = 0.0
