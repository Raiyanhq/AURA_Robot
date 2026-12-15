"""The always-on AURA program. It alone owns the sensor, servo, motors, speaker, camera and screen.

  python3 -m aura.service              normal
  python3 -m aura.service --no-motion  never commands the motors

It starts stopped. A run begins only when asked: a patient taps the screen and shows their check-in code,
staff hold the screen for 3 seconds, or 'go' arrives on the local socket (see aura.ctl).
It guides them to each stop on their code, going round whatever is in the way, and returns.
"""
import argparse
import functools
import json
import os
import signal
import socket
import threading
import time
from pathlib import Path

from . import config, hardware, health, mission, nav, odometry, protocol, routenav, safety, status, tracknav, vision
from .track import Track
from .sensors import Scanner

SOCKET = "/tmp/aura.sock"
PATIENTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "patients.json")
SCAN_TIMEOUT_S = 45.0
SHOT = "/tmp/aura_shot.raw"
LOW_BATTERY_V = 7.2
VOICE_FOR = {"LOOKING": "looking", "BLOCKED": "make_way", "HELP": "help"}
REPEAT_S = 9.0              # do not say the same thing again sooner than this
STOP_WAIT_S = 120.0         # at a stop along the way: how long to wait for "next"
PERSON_CHECK_S, DRIVING_CHECK_S = 1.5, 2.0
GREET_EVERY_S = 45.0


def load_patients(path=PATIENTS):
    """{ID: first name}. A missing or damaged list only means nobody is greeted by name."""
    try:
        with open(path) as handle:
            return {str(k): str(v["name"] if isinstance(v, dict) else v)
                    for k, v in json.load(handle).items()}
    except (OSError, ValueError, AttributeError, KeyError, TypeError) as error:
        print("patient list not loaded:", error, flush=True)
        return {}


class Service:
    def __init__(self, sensor, gpg, make_drive, screen, speaker, clock=time.monotonic,
                 countdown_s=2.5, dwell_s=10.0, camera=None, eyes=None, patients=None,
                 imu=None, settings=None, stop_wait_s=STOP_WAIT_S, track=None,
                 route_memory=None):
        self.sensor, self.gpg, self.screen, self.speaker, self.clock = sensor, gpg, screen, speaker, clock
        self.make_drive, self.countdown_s, self.dwell_s = make_drive, countdown_s, dwell_s
        self.motion, self.pose = status.MotionDetector(), odometry.Pose()
        self.route_pose = odometry.Pose()   # kept by the navigator; the IMU learns it once
        self.imu = imu                      # heading in degrees, or None
        self.settings = dict(config.DEFAULTS) if settings is None else settings
        self.stop_wait_s = stop_wait_s
        self.navigator = None
        self.track = track          # the mapped floor, measured from the start; None: open floor
        self.places = track.rooms if track else mission.DESTINATIONS
        self.route_memory = route_memory    # file for the distances measured on a first trip
        self.next_stop = threading.Event()
        self.stops, self.leg = ["A"], 0
        self.spoken = {}                    # line -> when last said
        self.abort = threading.Event()
        self.lock = threading.Lock()
        self.encoders = (0, 0)
        self.trip = None            # the active Mission
        self.phase = None
        self.goal = "Point A"
        self.last = None            # (reason, finished_at)
        self.run_start_travel = self.run_travel = 0.0
        self.moved_at = -1e9
        self.battery_v, self.wifi, self.slow_at = -1.0, -1, -1e9
        self.state, self.detail = "STARTING", ""
        self.camera, self.eyes = camera, eyes
        self.patients = load_patients() if patients is None else patients
        self.patient = None         # ID of whoever checked in for this run
        self.scan_until = None      # set while the camera is on the screen
        self.scanned = None         # last frame checked for a code
        self.announce = "moving"
        self.checking = False       # startup self-check
        self.motor_ok = False
        self.person_at = self.greeted_at = self.person_checked_at = -1e9
        self.unknown_code_at = self.refused_at = -1e9
        self.shot_request = None

    # ---------- commands ----------
    def go(self, name="A", announce="moving", patient=None):
        with self.lock:
            if self.phase is not None:
                return {"ok": False, "error": "a run is already active"}
            stops = name.split("+") if isinstance(name, str) else list(name)
            if not stops or any(stop not in self.places for stop in stops):
                return {"ok": False, "error": f"unknown destination {name!r}"}
            mm, age, error = self.sensor.latest()
            if error is not None or age > 1 or not isinstance(mm, int) or mm < 30:
                return {"ok": False, "error": "distance sensor is not giving good readings"}
            if 0 <= self.battery_v < LOW_BATTERY_V:
                return {"ok": False, "error": f"battery low ({self.battery_v:.1f} V)"}
            if self.motion.kind:
                return {"ok": False, "error": "the wheels are already turning"}
            self.abort.clear()
            self.announce, self.patient, self.scan_until = announce, patient, None
            self.stops, self.leg, self.spoken = stops, 0, {}
            self.next_stop.clear()
            self.phase, self.last, self.goal = "STARTING", None, f"Point {stops[0]}"
            self.sensor.driving = True
            self.run_start_travel, self.run_travel = self.motion.travel_cm, 0.0
        threading.Thread(target=self._run, args=(stops,), daemon=True).start()
        return {"ok": True}

    def survey(self):
        with self.lock:
            if self.phase is not None:
                return {"ok": False, "error": "a run is already active"}
            if not self.track:
                return {"ok": False, "error": "no track map is in use"}
            self.abort.clear()
            self.patient, self.scan_until, self.announce, self.spoken = None, None, "moving", {}
            self.phase, self.last, self.sensor.driving = "LOOKING", None, True
        threading.Thread(target=self._survey, daemon=True).start()
        return {"ok": True}

    def _survey(self):
        reason, drive = "stopped by operator", None
        try:
            drive = self.make_drive(self.abort)
            navigator = tracknav.TrackNavigator(
                self.sensor, drive, self.route_pose, self._sync, self._notify, clock=self.clock,
                aborted=self.abort.is_set, track=self.track)
            navigator.sync()
            navigator.pose.reset()
            readings, _ = navigator.look_around((0, 90, 180, -90))
            navigator.face(0.0)
            print("survey:", " ".join(f"{t:.0f},{b:.0f},{cm:.0f}" for t, b, cm in readings), flush=True)
            reason = "survey done"
        except Exception as error:
            reason = f"survey failed: {type(error).__name__}: {error}"
        finally:
            print("run ended:", reason, flush=True)
            if drive is not None:
                drive.stop()
            self.sensor.driving, self.phase = False, None

    def request(self, name="A", announce="moving", patient=None):
        """go(), and tell the person in front of the robot if it cannot."""
        reply = self.go(name, announce, patient)
        error = reply.get("error", "")
        if not reply["ok"] and "already active" not in error and self.clock() - self.refused_at > 8:
            self.refused_at = self.clock()
            self.speaker.play("low_battery" if "battery" in error else "cannot_start")
        return reply

    # ---------- check-in ----------
    def open_scan(self):
        if self.phase is not None:
            return
        if self.eyes is None or self.camera is None or self.camera.latest(3.0) is None:
            self.speaker.play("cannot_start")
            return
        self.scan_until, self.last, self.scanned = self.clock() + SCAN_TIMEOUT_S, None, None
        self.speaker.play("scan")

    def tap(self):
        if self.phase == "AT_STOP":
            self.next_stop.set()                # "take me to my next stop"
        elif self.scan_until is None:
            self.open_scan()
        else:
            self.scan_until = None              # a second tap cancels

    def handle_code(self, text):
        if self.phase is not None or self.scan_until is None:
            return
        found = vision.parse_code(text, self.places, self.patients)
        if found:
            stops, patient = found
            self.scan_until = None
            line = f"welcome_{patient}" if patient else "checked_in"
            print("check-in", patient or "", stops, self.request(stops, line, patient), flush=True)
        elif self.clock() - self.unknown_code_at > 8:
            self.unknown_code_at = self.clock()
            print("unknown code refused", flush=True)
            self.speaker.play("unknown_code")

    def parts(self):
        """Which parts are working right now."""
        _, age, error = self.sensor.latest()
        return {"sensor": error is None and age <= 1,
                "camera": self.camera is not None and self.camera.latest(3.0) is not None,
                "voice": bool(self.speaker.ok),
                "motors": self.motor_ok}

    def problems(self):
        found = [name for name, ok in self.parts().items() if not ok]
        if self.clock() - self.screen.last_ack > 6:
            found.append("screen")
        if 0 <= self.battery_v < LOW_BATTERY_V:
            found.append("battery")
        return found

    def self_check(self, closing, timeout_s=30.0):
        """At startup: wait for every part to report, then say whether the robot is ready."""
        self.checking = True
        deadline = self.clock() + timeout_s
        closing.wait(2)
        while self.problems() and self.clock() < deadline and not closing.wait(0.5):
            pass
        found = self.problems()
        self.checking = False
        print("self-check:", "all parts working" if not found else "not working: " + ", ".join(found),
              flush=True)
        if not closing.is_set() and self.phase is None:
            self.speaker.play("ready" if not found else
                              "low_battery" if found == ["battery"] else "problem")

    def stop(self):
        self.scan_until = None
        self.abort.set()
        return {"ok": True}

    def report(self):
        mm, age, error = self.sensor.latest()
        return {"ok": True, "state": self.state, "detail": self.detail, "distance_mm": mm,
                "reading_age_s": round(age, 2), "sensor_error": str(error) if error else None,
                "sweep_mm": self.sensor.sweep(), "speed_cm_s": round(self.motion.speed_cm_s, 1),
                "run_travel_cm": round(self.run_travel), "working": self.parts(),
                "person_seen_s_ago": round(min(self.clock() - self.person_at, 9999), 1),
                "position_cm": [round(self.route_pose.x), round(self.route_pose.y),
                                round(self.route_pose.heading)],
                "motion_sensor": self.imu() if self.imu else None,
                "mapped_cells": len(self.navigator.map.points()) if self.navigator else 0,
                "battery_v": round(self.battery_v, 2), "wifi_pct": self.wifi,
                "camera_frames_shown": getattr(self.screen, "frames_shown", 0),
                "screen_reply": self.screen.ack,
                "screen_reply_age_s": round(self.clock() - self.screen.last_ack, 1)}

    # ---------- a run ----------
    def person_near(self):
        return self.clock() - self.person_at < 10

    def say(self, line):
        if self.clock() - self.spoken.get(line, -1e9) >= REPEAT_S:
            self.spoken[line] = self.clock()
            self.speaker.play(line)

    def _notify(self, state, detail=""):
        if state in ("ARRIVED", "STOPPED"):
            return
        before, self.phase = self.phase, state
        if state == before:
            return
        print(f"[{state}] {detail}", flush=True)
        moving = state in ("MOVING", "DETOUR", "RETURNING")
        if state == "AT_DESTINATION":
            self.say(f"arrived_{self.patient}" if self.patient else "arrived")
        elif state == "AT_STOP":
            self.say(f"stop_{detail}")
        elif state == "WAITING" and detail == "person":
            self.say("waiting")                     # "excuse me": only said to people
        elif before == "WAITING" and moving:
            self.say("thanks")                      # the way cleared
        elif before == "AT_STOP" and moving:
            self.leg += 1
            self.goal = f"Point {self.stops[min(self.leg, len(self.stops) - 1)]}"
            self.say("returning" if state == "RETURNING" else "next")
        elif before == "AT_DESTINATION" and state == "RETURNING":
            self.say("returning")
        elif state in VOICE_FOR and detail != "start":     # the first look is not a problem
            self.say(VOICE_FOR[state])

    def wait_for_next(self):
        """At a stop along the way: True when the patient taps, False if nobody does."""
        self.next_stop.clear()
        until = self.clock() + self.stop_wait_s
        while self.clock() < until:
            if self.abort.is_set():
                raise safety.Aborted()
            if self.next_stop.wait(0.1):
                return True
        return False

    def _trace(self):
        """Once a second during a run: where it thinks it is and what it sees."""
        now = self.clock()
        if self.phase is None or now - getattr(self, "traced_at", -1e9) < 1:
            return
        self.traced_at = now
        pose, mm = self.route_pose, self.sensor.latest()[0]
        togo = self.trip.togo_cm if self.trip else 0
        print(f"trace {time.strftime('%T')} {self.phase} x={pose.x:.0f} y={pose.y:.0f} "
              f"heading={pose.heading:.0f} ahead={mm} togo={togo:.0f} "
              f"imu={self.imu() if self.imu else None} person={int(self.person_near())}", flush=True)

    def _sync(self):
        self.route_pose.update(*self._read_encoders(), self.imu() if self.imu else None)

    def _run(self, stops):
        reason = "stopped by operator"
        drive = None
        try:
            began = self.clock()
            self.speaker.play(self.announce)
            self.speaker.wait(self.abort, 15)       # finish speaking before moving
            if not self.abort.wait(max(0.5, self.countdown_s - (self.clock() - began))):
                drive = self.make_drive(self.abort)
                make = nav.Navigator
                if self.track and all(stop in self.track.legs for stop in stops):
                    routes = {tuple(self.places[name]): legs for name, legs in self.track.legs.items()}
                    make = functools.partial(routenav.RouteNavigator, routes=routes,
                                             memory=self.route_memory)
                elif self.track:
                    make = functools.partial(tracknav.TrackNavigator, track=self.track)
                self.navigator = make(
                    self.sensor, drive, self.route_pose, self._sync, self._notify, clock=self.clock,
                    aborted=self.abort.is_set, person_near=self.person_near)
                self.trip = mission.Mission(
                    self.navigator, self._notify, aborted=self.abort.is_set,
                    wait_to_continue=self.wait_for_next, clock=self.clock, dwell_s=self.dwell_s,
                    places=self.places)
                reason = self.trip.run(stops)
        except Exception as error:
            reason = f"error: {type(error).__name__}: {error}"
        finally:
            print("run ended:", reason, flush=True)
            if drive is not None:
                drive.stop()
            self.trip = self.navigator = None
            self.sensor.driving = False
            self.last, self.phase = (reason, self.clock()), None
            key = {"home": "home", "arrived": "arrived"}.get(reason) or ("problem" if "sensor" in reason else "help" if "help" in reason else "stopped")
            self.speaker.play(key)

    def _read_encoders(self):
        return (self.gpg.get_motor_encoder(self.gpg.MOTOR_LEFT),
                self.gpg.get_motor_encoder(self.gpg.MOTOR_RIGHT))

    # ---------- the screen ----------
    def tick(self):
        self._trace()
        now = self.clock()
        try:
            self.encoders = self._read_encoders()
            self.motion.update(now, *self.encoders)
            if now - self.slow_at >= 2:
                self.slow_at = now
                self.battery_v = self.gpg.get_voltage_battery()
                self.wifi = health.wifi_level()[0]
            self.motor_ok = True
        except Exception as error:
            self.motor_ok = False
            print("motor board:", error, flush=True)
        if self.motion.kind:
            self.moved_at = now
        for button in self._take_buttons():
            print("screen button:", button, flush=True)
            if button == "tap":
                self.tap()
            elif button == "hold":
                print(self.request(), flush=True)       # staff start, no code
            elif button == "stop":
                self.stop()
        if self.scan_until is not None and now > self.scan_until:
            self.scan_until = None
            self.speaker.play("scan_timeout")
        mm, age, error = self.sensor.latest()
        fault = None
        if error is not None:
            fault = "distance sensor not responding"
        elif age > 1:
            fault = "no new distance readings"
        if self.phase is not None:
            self.run_travel = self.motion.travel_cm - self.run_start_travel
        self.state, self.detail = status.display_state(
            now, self.motion.kind, self.phase, goal=self.goal, last=self.last, fault=fault,
            moved_at=self.moved_at)
        if self.state == "WAITING" and self.person_near():
            self.detail = "a person is in the way"
        name = self.patients.get(self.patient)
        if self.phase is None and self.scan_until is not None:
            self.state = "SCAN"
            self.detail = ("I don't know that code" if now - self.unknown_code_at < 4
                           else "hold your code in the box")
        elif self.state == "STARTING" and self.phase is not None and self.announce != "moving":
            self.state, self.detail = "WELCOME", name or "you are checked in"
        elif self.state == "ARRIVED" and name:
            self.detail = f"{name}, please take a seat"
        elif self.state == "READY":
            if self.checking:
                self.state, self.detail = "STARTING", "checking my systems"
            elif self.person_near():
                self.state, self.detail = "HELLO", "tap to scan your check-in code"
        togo = -1
        trip = self.trip
        if trip is not None:
            togo = trip.togo_cm
        elif self.state in ("ARRIVED", "HOME"):
            togo = 0
        if self.phase == "AT_STOP":
            flags_run = 0                       # a tap means "next", not "stop"
        else:
            flags_run = int(self.phase is not None)
        flags = flags_run + 2 * self.person_near() + sum(
            bit for bit, ok in zip((8, 16, 32, 64), self.parts().values()) if ok)
        sweep = self.sensor.sweep()[::-1]       # low angles point right; screen draws left first
        self.screen.send(protocol.encode(
            self.state, self.detail, -1 if fault or mm is None else mm, self.motion.speed_cm_s,
            self.run_travel, togo, self.battery_v, self.wifi, sweep, flags))

    def _take_buttons(self):
        buttons = self.screen.buttons
        taken = list(buttons)
        del buttons[:len(taken)]
        return taken

    # ---------- camera ----------
    def see(self):
        """Read codes while scanning; spot people; during a run, put what it sees on the map."""
        scanning = self.phase is None and self.scan_until is not None
        driving = self.navigator is not None and self.phase not in (None, "AT_STOP", "AT_DESTINATION")
        if not scanning:
            mm = self.sensor.latest()[0]
            near = isinstance(mm, int) and 30 <= mm < 2000
            wait = DRIVING_CHECK_S if driving else PERSON_CHECK_S * (2 if self.person_near() else 1)
            if not (driving or near) or self.clock() - self.person_checked_at < wait:
                return
        jpeg = self.camera.latest()
        if jpeg is None or (scanning and jpeg is self.scanned):
            return
        image = self.eyes.decode(jpeg)
        if scanning:
            self.scanned = jpeg
            text = self.eyes.qr_text(image)
            if text:
                self.handle_code(text)
            return
        self.person_checked_at = self.clock()
        objects = self.eyes.objects(image)
        navigator = self.navigator
        if driving and navigator is not None and self.settings.get("camera_obstacles"):
            navigator.camera_saw(vision.floor_positions(
                objects, self.settings["camera_height_cm"], self.settings["horizon"]))
        if any(found[0] == vision.PERSON for found in objects):
            if (not self.person_near() and self.phase is None and not self.speaker.speaking()
                    and self.clock() - self.greeted_at > GREET_EVERY_S):
                self.greeted_at = self.clock()
                self.speaker.play("hello")
            self.person_at = self.clock()

    def vision_loop(self, closing):
        while not closing.wait(0.15 if self.scan_until is not None else 0.3):
            try:
                self.see()
            except Exception as error:
                print("vision:", type(error).__name__, error, flush=True)
                closing.wait(3)

    # ---------- local socket ----------
    def handle(self, request):
        command = request.get("cmd")
        if command == "go":
            return self.request(str(request.get("to", "A")).upper().replace(",", "+"))
        if command == "stop":
            return self.stop()
        if command == "scan":                   # the same as tapping the screen
            self.tap()
            return {"ok": True, "scanning": self.scan_until is not None}
        if command == "look":
            if self.phase is not None:
                return {"ok": False, "error": "not during a run"}
            done = self.sensor.look()
            return {"ok": done, "sweep_mm": self.sensor.sweep()}
        if command in ("aim", "horizon"):       # adjust the sensor's centre, or camera level
            if self.phase is not None:
                return {"ok": False, "error": "not during a run"}
            key, cast = ("servo_trim", int) if command == "aim" else ("horizon", float)
            if request.get("value") is not None:
                self.settings[key] = cast(request["value"])
                config.save(self.settings)
                if command == "aim":
                    self.sensor.recentre(self.settings[key])
            return {"ok": True, key: self.settings[key]}
        if command == "survey":             # turn on the spot and measure all round; no driving
            return self.survey()
        if command == "status":
            return self.report()
        if command == "shot":
            if self.phase is not None:
                return {"ok": False, "error": "not during a run"}
            done = threading.Event()
            self.shot_request = result = {"done": done}
            done.wait(60)
            return result.get("reply", {"ok": False, "error": "timed out"})
        return {"ok": False, "error": "unknown command"}

    def show_camera(self):
        """While scanning, keep the screen showing what the camera sees."""
        self.screen.poll()
        if not self.screen.frame_ready():
            return
        jpeg = self.camera.latest()
        if jpeg is not None:
            self.screen.send_frame(self.eyes.preview(jpeg))

    def screen_loop(self, closing):
        next_tick = 0.0
        while not closing.is_set():
            if self.shot_request is not None:
                request, self.shot_request = self.shot_request, None
                try:
                    request["reply"] = {"ok": True, "bytes": self.screen.screenshot(SHOT)}
                except OSError as error:
                    request["reply"] = {"ok": False, "error": str(error)}
                request["done"].set()
            scanning = self.scan_until is not None
            try:
                if time.monotonic() >= next_tick:
                    next_tick = time.monotonic() + 0.1
                    self.tick()
                if scanning and self.phase is None:
                    self.show_camera()
            except Exception as error:
                print("tick:", type(error).__name__, error, flush=True)
            closing.wait(0.02 if scanning else 0.1)


def serve(service, closing, path=SOCKET):
    if os.path.exists(path):
        probe = socket.socket(socket.AF_UNIX)
        try:
            probe.connect(path)
            raise SystemExit("AURA service is already running")
        except ConnectionRefusedError:
            os.unlink(path)
        finally:
            probe.close()
    server = socket.socket(socket.AF_UNIX)
    server.bind(path)
    os.chmod(path, 0o600)
    server.listen()
    server.settimeout(0.5)

    def client(connection):
        with connection, connection.makefile("rw") as stream:
            try:
                reply = service.handle(json.loads(stream.readline()))
            except Exception as error:
                reply = {"ok": False, "error": str(error)}
            stream.write(json.dumps(reply) + "\n")

    try:
        while not closing.is_set():
            try:
                connection, _ = server.accept()
            except socket.timeout:
                continue
            threading.Thread(target=client, args=(connection,), daemon=True).start()
    finally:
        server.close()
        os.unlink(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-motion", action="store_true")
    args = parser.parse_args()

    import easygopigo3
    board = easygopigo3.EasyGoPiGo3()
    gpg = hardware.Locked(board)
    gpg.set_motor_dps(gpg.MOTOR_LEFT + gpg.MOTOR_RIGHT, 0)
    servo = easygopigo3.Servo("SERVO1", board)      # the library insists on a real board object
    servo.gpg = gpg                                 # then share the lock with everything else

    def make_drive(abort):
        return hardware.DryDrive() if args.no_motion else hardware.Drive(gpg=gpg, abort=abort)

    settings = config.load()
    sensor = Scanner(hardware.distance_reader(), servo.rotate_servo, servo.disable_servo,
                     trim=settings["servo_trim"])
    try:
        imu = hardware.imu_reader(settings["imu_port"], gpg._lock)
        print("motion sensor ready on", settings["imu_port"], flush=True)
    except Exception as error:
        imu = None
        print("motion sensor not available, steering by the wheels:", error, flush=True)
    camera, eyes = vision.Camera(), vision.Vision()
    service = Service(sensor, gpg, make_drive, hardware.Screen(), hardware.Speaker(), camera=camera,
                      eyes=eyes if eyes.available else None, imu=imu, settings=settings,
                      track=Track.load().home() if settings.get("use_track") else None,
                      route_memory=Path.home() / "aura_route.json")
    closing = threading.Event()

    def shutdown(*_):
        service.abort.set()
        closing.set()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    threads = [(service.screen_loop, (closing,)), (service.self_check, (closing,)),
               (health.watch, (closing, lambda: f"state={service.state} batt={service.battery_v:.2f}V"))]
    if eyes.available:
        threads.append((service.vision_loop, (closing,)))
    else:
        print("camera recognition off:", eyes.reason)
    for target, arguments in threads:
        threading.Thread(target=target, args=arguments, daemon=True).start()
    with open("/proc/uptime") as uptime:
        print(f"{time.strftime('%F %T')} AURA service ready, computer up "
              f"{float(uptime.read().split()[0]):.0f} s", flush=True)
    health.save()
    try:
        serve(service, closing)
    finally:
        service.abort.set()
        closing.set()
        for _ in range(60):
            if service.phase is None:
                break
            time.sleep(0.1)
        gpg.set_motor_dps(gpg.MOTOR_LEFT + gpg.MOTOR_RIGHT, 0)
        sensor.close()
        camera.close()
        try:
            servo.disable_servo()
        except Exception:
            pass


if __name__ == "__main__":
    main()
