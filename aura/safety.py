"""Obstacle-stop control loop. No hardware imports: inputs and outputs are passed in."""
import threading
import time
from dataclasses import dataclass


@dataclass
class Config:
    stop_mm: int = 300          # stop at or below this distance
    min_valid_mm: int = 30
    max_valid_mm: int = 2300    # sensor range limit; anything farther is invalid, so no motion
    max_age_s: float = 0.25
    read_timeout_s: float = 0.5
    max_run_s: float = 8.0
    period_s: float = 0.05
    startup_readings: int = 3   # clear readings required before the first move


class ReadTimeout(Exception):
    pass


class Aborted(Exception):
    """The operator asked the run to stop."""


class BoundedSensor:
    """Wraps a blocking read function so a hung read cannot delay stopping."""

    def __init__(self, read_mm, clock=time.monotonic):
        self._read_mm = read_mm
        self._clock = clock

    def read(self, timeout_s):
        result = {}
        done = threading.Event()
        started = self._clock()

        def work():
            try:
                result["mm"] = self._read_mm()
            except BaseException as error:
                result["error"] = error
            done.set()

        threading.Thread(target=work, daemon=True).start()
        if not done.wait(timeout_s):
            raise ReadTimeout()
        if "error" in result:
            raise result["error"]
        return result["mm"], started


def problem(mm, age_s, cfg):
    """Return why this reading does not permit motion, or None if it does."""
    if isinstance(mm, bool) or not isinstance(mm, (int, float)):
        return "missing reading"
    if not cfg.min_valid_mm <= mm <= cfg.max_valid_mm:
        return f"invalid reading ({mm} mm)"
    if age_s > cfg.max_age_s:
        return "stale reading"
    if mm <= cfg.stop_mm:
        return f"obstacle at {mm} mm"
    return None


def run(sensor, drive, cfg, notify=lambda state, detail="": None,
        clock=time.monotonic, sleep=time.sleep):
    """Run once. Returns the stop reason. Never resumes: call again for a new run."""
    def tell(state, detail=""):
        try:
            notify(state, detail)
        except Exception as error:      # screen or speaker trouble must not affect motion
            print("notify failed:", error)

    reason = "unknown"
    try:
        clear = 0
        started = None
        while True:
            if started is not None and clock() - started >= cfg.max_run_s:
                reason = "run timer expired"
                break
            mm, read_at = sensor.read(cfg.read_timeout_s)
            why = problem(mm, clock() - read_at, cfg)
            if why:
                reason = why
                break
            clear += 1
            if clear >= cfg.startup_readings:
                if started is None:
                    tell("MOVING", f"{mm} mm clear")
                    started = clock()
                    continue            # take a fresh reading after the announcement
                drive.step()
            sleep(cfg.period_s)
    except ReadTimeout:
        reason = "sensor read timed out"
    except KeyboardInterrupt:
        reason = "operator interrupt"
    except Exception as error:
        reason = f"error: {type(error).__name__}: {error}"
    finally:
        drive.stop()
    tell("STOPPED", reason)
    return reason
