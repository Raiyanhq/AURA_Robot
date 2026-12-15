#!/bin/sh
# Run a local test script on the robot without saving it there.
# Usage: ./test/run.sh test/move_test.py
# If the robot's IP changes: ROBOT=aura ./test/run.sh test/move_test.py
[ -f "$1" ] || { echo "usage: $0 <script.py>" >&2; exit 1; }
ssh "${ROBOT:-aura}" \
  'PYTHONDONTWRITEBYTECODE=1 timeout 40 ~/pawvigate-env/bin/python -' < "$1"
