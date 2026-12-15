# Aura Robot

## Current milestone

Bring up Aura's hardware and build a supervised obstacle-stop demo. Aura should drive forward slowly on a short test course, stop before a cardboard obstacle, and remain stopped until a new run is explicitly started. Hospital wayfinding, AprilTags, mapping, and staff handoff come after this milestone.

## Starting point

- Aura uses a Raspberry Pi and GoPiGo3. The owner flashed the robot, connected over SSH, and verified that the motors respond. Treat this as owner-reported evidence. The application and peripheral readings have yet to be verified.
- Run hardware code on the Raspberry Pi. The Mac or agent workspace can run software tests with fake inputs. Use the owner's existing SSH command or alias when available. Keep credentials and host-specific addresses out of the repository.
- Inspect the current repository, setup instructions, Python environment, and git status before editing. Preserve existing work and reuse installed drivers and working commands. Use Python for the bring-up unless the repository already has an established approach. Keep hardware imports out of tests that run without the Pi.

## Hardware inventory

| Part | Expected connection or first check |
| --- | --- |
| GoPiGo3 motors and encoders | Existing GoPiGo3 Python environment. On a bench stand, verify each wheel direction and encoder change. |
| Servo-mounted front range sensor | The diagram shows I²C for ranging and SERVO1 for the servo. Verify the range sensor model. For a Dexter GoPiGo distance sensor, try `EasyGoPiGo3().init_distance_sensor().read_mm()`. |
| Pi camera | Ribbon cable. Test camera detection and capture a still. Raspberry Pi OS Bookworm and later use `rpicam-hello --list-cameras` and `rpicam-still -n -o /tmp/aura-camera.jpg`. |
| Dexter IMU | Expected on I²C. Identify the installed driver and verify readings change with a slow rotation of the chassis. |
| Two-lens LiDAR | Expected through a USB-to-TTL adapter. Identify the module, voltage and signal levels, baud rate, and frame format from its documentation. Adapter enumeration alone leaves ranging unverified. |
| USB speaker and ESP32 display | Verify a short sound and a `Ready` message. Confirm the display model and data connection before implementing its driver. |
| MLX90640, MLX90632, and pulse module | Optional bench diagnostics. The diagram marks the MLX90640 as 3.3 V only and gives a tentative AD1 connection for the pulse module. Verify exact breakout voltage, logic levels, and pinout before powering questionable wiring. Power down and disconnect power before changing wiring. |

## Work sequence

1. **Read-only inventory.** Identify the Pi OS, Python version, installed GoPiGo3 and camera tooling, USB devices, and available I²C buses. Avoid reinstalling the OS or replacing the working environment. Document any dependency actually needed.
2. **Stationary range diagnostic.** Implement a repeatable command that prints a bounded series of readings with timestamps and units. Keep the servo forward and the wheels stationary. Compare a flat target around 20 cm and 50 cm and record the observed readings. Confirm how the exact driver reports out-of-range, invalid values, and read timeouts before those values can enable motion.
3. **Camera and bench motion checks.** Capture one photo. With a person present and the wheels lifted on a stable stand, verify a small servo movement and short motor commands, check the encoders, and confirm the stop command. Bring up the IMU, LiDAR, and user interface independently as time permits. The first demo only requires the drive base and one verified forward range sensor.
4. **Implement the obstacle-stop demo.** Use the verified fixed-forward sensor while moving. Default to dry run, require an explicit live-motion option, and start in a stopped state. Keep low speed, maximum run duration, reading freshness, and stopping distance explicit and configurable. Keep the control loop on the Pi.
5. **Run software tests, then supervised hardware checks.** If the Pi is unavailable, complete the fake-input tests and document the exact remaining checks. A reachable SSH session permits diagnostics. Before any live motion test, confirm with the person physically present that Aura is on a stable stand or in a clear test area and that they can cut motor power promptly.

## Motion behavior

- Require a valid, fresh forward reading before issuing any movement command. Use a monotonic clock for elapsed time and reading age.
- Stop and latch the run on an obstacle, invalid or stale data, a read timeout, a sensor exception, operator interrupt, or expiration of the run timer. Record the stop reason. Clearing the obstacle requires a fresh run.
- Bound sensor I/O so a hung read cannot indefinitely delay stopping. Use bounded movement commands and verify how the controller behaves if commands stop arriving. A Python cleanup handler can request a stop on normal exit and handled errors. Verify process-loss behavior separately on a bench stand before a floor test.
- For the first floor run, use a clear, level, closed course and a cardboard box. Choose a conservative stopping threshold using observed latency and stopping distance at the test speed. Keep a manual power cutoff within reach.

## Tests and handoff

| Test | Expected result |
| --- | --- |
| Dry run with fake inputs | Hardware drivers need no initialization and the motors receive no commands. |
| Clear readings followed by a near reading | Motion is permitted only during the clear portion of an explicitly enabled run. Stop is requested when the obstacle appears. |
| Obstacle present at startup | The robot stays stopped. |
| Missing, invalid, stale, timed-out, or failed reading | The robot stays stopped or stops and latches immediately. |
| Timer expires or operator interrupts | A stop is requested and the run ends. |
| Clear reading after a stop | The robot stays stopped until a new run is started. |
| Supervised bench and floor checks | Verify the stop command on the stand. On the floor, Aura stops before the box and stays stopped. Record speed, threshold, clear distance at rest, and any failures. |

Add or update the repo's run instructions with exact setup, dry-run, and live-test commands. In the handoff, report the files changed, commands run, test results, measured readings, and hardware checks still pending. Distinguish simulated results from observed Pi and floor results.

## Agent coordination

If work is split across agents, assign distinct files to the diagnostics, control logic, and tests or documentation. One agent owns integration and coordinates all commands against the physical robot. Run hardware checks serially so two processes cannot contend for the same bus or issue conflicting motor commands.

## Next milestone: QR check-in and escort to point A

Added 2026-12-13. Starts only after the obstacle-stop demo above passes its floor test.

Demo: a patient shows a QR code to the camera, Aura confirms it on the screen and speaker, drives from the start to point A (well away from the start), goes around obstacles, waits for or avoids moving ones, and announces arrival. Specific rooms come later.

| Stage | Build | Done when |
| --- | --- | --- |
| A. Scan | Decode a QR code from the Pi camera. The code holds only a destination such as `AURA:DEST:A`, never patient details. Unknown codes are refused. | Correct code is accepted and shown; anything else causes no motion. |
| B. Go to A | Drive a set route using encoders, with the IMU for heading once it responds. A printed marker (AprilTag) at A confirms arrival and corrects drift. | Repeated runs end within a measured distance of A. |
| C. Obstacles | Stop, wait a few seconds for a moving obstacle to leave. If it stays, look left and right with the servo range sensor, go around, and rejoin the route. | Passes a box and a person walking across, without contact. |
| D. Full demo | Scan, escort, arrive, announce, then wait for the next scan. | Several complete runs in a row. |

Motion rules for this milestone: an obstacle pauses the run and it may resume once the path is verified clear. Sensor faults, stale readings, operator stop and the run timer still stop and latch. Give up and ask for help if no clear path is found.

Limits: one narrow forward range sensor can miss low, thin or side obstacles. Encoder position drifts, more on carpet. A working LiDAR would improve stage C.

Demo floor: hard floor, not carpet. Screen: 240x320, confirmed by the owner from the back of the board. Confirm the driver chip before configuring the sketch.
