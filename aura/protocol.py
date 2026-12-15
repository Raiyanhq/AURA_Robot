"""One line per screen update:
'A2|state|detail|dist_mm|speed_x10|travel_cm|togo_cm|batt_mv|wifi_pct|sweep|flags*XX'.

sweep is seven comma-separated distances (servo 30..150 degrees). flags: 1 run active,
2 person seen, and which parts are working: 8 distance sensor, 16 camera,
32 speaker, 64 motor board.

Every line carries the whole picture, so a restarted screen recovers at once.
Unknown values are -1. The screen shows them as a dash; nothing is ever invented.
"""


def _clean(text):
    return "".join(c for c in str(text) if " " <= c <= "~" and c not in "|*")[:38]


def checksum(body):
    value = 0
    for byte in body.encode("ascii"):
        value ^= byte
    return value


def encode(state, detail="", dist_mm=-1, speed_cm_s=-1.0, travel_cm=-1, togo_cm=-1,
           battery_v=-1.0, wifi_pct=-1, sweep=(), flags=0):
    body = "|".join(["A2", _clean(state), _clean(detail)] + [str(int(round(v))) for v in (
        dist_mm, speed_cm_s * 10 if speed_cm_s >= 0 else -1, travel_cm, togo_cm,
        battery_v * 1000 if battery_v >= 0 else -1, wifi_pct)]
        + [",".join(str(int(v)) for v in sweep), str(int(flags))])
    return f"{body}*{checksum(body):02X}\n".encode("ascii")
