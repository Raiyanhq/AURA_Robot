"""Talk to the running service:  python3 -m aura.ctl go [A or A+B] | stop | survey | status | scan | look | shot | aim [N] | horizon [F]"""
import json
import socket
import sys

from .service import SOCKET


def main(argv):
    if not argv or argv[0] not in ("go", "stop", "status", "scan", "look", "shot", "aim", "horizon", "survey"):
        sys.exit(__doc__)
    request = {"cmd": argv[0]}
    if argv[0] == "go":
        request["to"] = argv[1] if len(argv) > 1 else "A"
    elif argv[0] in ("aim", "horizon") and len(argv) > 1:
        request["value"] = float(argv[1])
    client = socket.socket(socket.AF_UNIX)
    client.settimeout(65)
    try:
        client.connect(SOCKET)
    except OSError:
        sys.exit("AURA service is not running")
    with client, client.makefile("rw") as stream:
        stream.write(json.dumps(request) + "\n")
        stream.flush()
        reply = json.loads(stream.readline())
    print(json.dumps(reply, indent=2))
    sys.exit(0 if reply.get("ok") else 1)


if __name__ == "__main__":
    main(sys.argv[1:])
