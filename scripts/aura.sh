#!/bin/sh
# Control AURA from the Mac:  scripts/aura.sh go A | stop | status
# 'go' MOVES the robot. Make sure the floor is clear first.
ssh "${ROBOT:-aura}" "cd ~/aura_robot && ~/pawvigate-env/bin/python -B -m aura.ctl $*"
