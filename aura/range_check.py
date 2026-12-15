"""Stationary range diagnostic: timestamped readings in mm. Motors are never touched.

  python3 -m aura.range_check --count 20
"""
import argparse
import datetime
import time

from . import hardware, safety


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--interval", type=float, default=0.2)
    args = parser.parse_args()
    cfg = safety.Config()
    sensor = safety.BoundedSensor(hardware.distance_reader())
    for _ in range(max(1, min(args.count, 500))):
        stamp = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        try:
            mm, read_at = sensor.read(cfg.read_timeout_s)
        except safety.ReadTimeout:
            print(stamp, "READ TIMEOUT")
            break
        age = time.monotonic() - read_at
        print(f"{stamp}  {mm} mm  age {age * 1000:.0f} ms  {safety.problem(mm, age, cfg) or 'clear'}")
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
