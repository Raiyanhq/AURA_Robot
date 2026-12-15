"""One log line every few seconds, so a dropped connection or power dip leaves evidence."""
import os
import subprocess
import sys
import time


def wifi_level(path="/proc/net/wireless"):
    """(quality percent, signal dBm) or (-1, None) when not associated."""
    try:
        with open(path) as handle:
            for line in handle:
                if line.strip().startswith("wlan0"):
                    parts = line.split()
                    return (min(100, max(0, round(float(parts[2].rstrip(".")) / 70 * 100))),
                            int(float(parts[3].rstrip("."))))
    except (OSError, ValueError, IndexError):
        pass
    return -1, None


def _run(*command):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def save():
    """Force the log onto the SD card, so it survives a sudden loss of power."""
    try:
        sys.stdout.flush()
        os.fsync(sys.stdout.fileno())
    except (OSError, ValueError):
        pass                    # a terminal or pipe has nothing to sync


def watch(closing, describe, period_s=10):
    """Log health, and ask NetworkManager to rejoin WiFi whenever it has dropped."""
    while not closing.wait(period_s):
        quality, dbm = wifi_level()
        state = _run("nmcli", "-t", "-g", "GENERAL.STATE", "device", "show", "wlan0")
        throttled = _run("vcgencmd", "get_throttled").partition("=")[2]
        print(f"{time.strftime('%H:%M:%S')} health wifi={quality}% {dbm}dBm '{state}' "
              f"power={throttled} {describe()}", flush=True)
        if state.split(" ")[0] in ("30", "120"):        # disconnected or failed, not mid-connect
            print("wifi: reconnecting", _run("nmcli", "device", "connect", "wlan0"), flush=True)
        save()
