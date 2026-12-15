"""Settings measured on this particular robot. Saved in ~/aura_config.json on the Pi."""
import json
import os

PATH = os.path.expanduser("~/aura_config.json")
DEFAULTS = {
    "servo_trim": -35,          # added to every servo angle so that "90" really is straight ahead
    "camera_height_cm": 12.0,   # lens above the floor
    "horizon": 0.82,            # where level is in the picture, 0 top to 1 bottom (0.5 = level camera)
    "camera_obstacles": False, "imu_port": "GPG3_AD1",
    "use_track": True,          # drive on the map in track.json; False: open floor, places.json
}


def load(path=PATH):
    settings = dict(DEFAULTS)
    try:
        with open(path) as handle:
            settings.update({k: v for k, v in json.load(handle).items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    return settings


def save(settings, path=PATH):
    with open(path, "w") as handle:
        json.dump({k: settings[k] for k in DEFAULTS}, handle, indent=2)
