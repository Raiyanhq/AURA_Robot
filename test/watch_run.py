"""On the Pi: start a run through the service and log every state change. MOVES THE ROBOT.

  cd ~/aura_robot && python -B - [cm] < watch_run.py
"""
import json
import socket
import sys
import time


def ask(**request):
    client = socket.socket(socket.AF_UNIX)
    client.settimeout(10)
    client.connect("/tmp/aura.sock")
    with client, client.makefile("rw") as stream:
        stream.write(json.dumps(request) + "\n")
        stream.flush()
        return json.loads(stream.readline())


def line(s, t):
    print(f"{t:6.1f}s  {s['state']:<12} {s['detail']:<26} ahead={s['distance_mm']}mm "
          f"driven={s['run_travel_cm']}cm speed={s['speed_cm_s']}", flush=True)


before = ask(cmd="status")
line(before, 0)
reply = ask(cmd="go", cm=float(sys.argv[1]) if len(sys.argv) > 1 else 150)
print("go:", reply, flush=True)
if reply.get("ok"):
    started, previous, last_print = time.time(), None, 0
    while time.time() - started < 110:
        status = ask(cmd="status")
        t = time.time() - started
        if status["state"] != previous or t - last_print >= 3:
            line(status, t)
            previous, last_print = status["state"], t
        if status["state"] in ("ARRIVED", "STOPPED") and t > 3:
            break
        time.sleep(0.2)
    final = ask(cmd="status")
    print("final:", final["state"], "-", final["detail"], "| battery", final["battery_v"], "V |", final["screen_reply"])
