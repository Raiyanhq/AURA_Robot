"""Obstacle-stop demo.

  python3 -m aura.run --fake 800,600,450,250    no hardware at all
  python3 -m aura.run                           dry run: real sensor, motors never touched
  python3 -m aura.run --live                    drives, after you type 'start'
"""
import argparse
import signal
import sys

from . import hardware, safety

VOICE = {"READY": "ready", "MOVING": "moving", "STOPPED": "stopped"}


def interrupt(*_):
    raise KeyboardInterrupt


def main(argv=None):
    cfg = safety.Config()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="really drive")
    mode.add_argument("--fake", metavar="MM,MM,...", help="simulated readings")
    parser.add_argument("--stop-mm", type=int, default=cfg.stop_mm)
    parser.add_argument("--max-run", type=float, default=cfg.max_run_s, help="seconds")
    parser.add_argument("--max-age", type=float, default=cfg.max_age_s, help="seconds")
    parser.add_argument("--speed", type=int, default=90, help="wheel degrees per second")
    parser.add_argument("--quiet", action="store_true", help="no sound")
    args = parser.parse_args(argv)
    if not (cfg.min_valid_mm < args.stop_mm < cfg.max_valid_mm and 0 < args.max_run <= 30
            and 0 < args.speed <= 200 and 0 < args.max_age <= 1):
        parser.error("stop-mm, max-run (<=30), speed (<=200) or max-age (<=1) is out of range")
    cfg.stop_mm, cfg.max_run_s, cfg.max_age_s = args.stop_mm, args.max_run, args.max_age

    speaker = None
    if args.fake:
        values = iter(int(v) for v in args.fake.split(","))
        read_mm = lambda: next(values, None)
    else:
        read_mm = hardware.distance_reader()
        if not args.quiet:
            speaker = hardware.Speaker()

    def notify(state, detail=""):
        print(f"[{state}] {detail}")
        if speaker:
            speaker.play(VOICE.get(state, "stopped"))

    if args.live:
        if not sys.stdin.isatty():
            sys.exit("Live mode needs a person at the keyboard (use ssh -t).")
        hardware.center_servo()

    notify("READY", "LIVE" if args.live else "dry run")
    if args.live and input("Area clear and hand near the power switch? Type start: ").strip() != "start":
        print("Not started.")
        return 1

    for name in ("SIGTERM", "SIGHUP"):
        signal.signal(getattr(signal, name), interrupt)
    drive = hardware.Drive(args.speed) if args.live else hardware.DryDrive()
    print("stop reason:", safety.run(safety.BoundedSensor(read_mm), drive, cfg, notify))
    return 0


if __name__ == "__main__":
    sys.exit(main())
