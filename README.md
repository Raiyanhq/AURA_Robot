<div align="center">

# AURA

### Autonomous Unified Routing Assistant

**A small hospital-escort robot: a patient shows a QR code, and AURA leads them to their room, goes around anything in the way, and drives home again.**

![Python](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)
![Raspberry Pi](https://img.shields.io/badge/Raspberry%20Pi-3B-C51A4A?logo=raspberrypi&logoColor=white)
![GoPiGo3](https://img.shields.io/badge/Base-GoPiGo3-yellow)
![Tests](https://img.shields.io/badge/software%20tests-99%20passing-brightgreen)

<table>
  <tr>
    <td align="center"><img src="docs/presentation/images/robot_base.jpg" height="300" alt="AURA's GoPiGo3 base with the Raspberry Pi and camera"><br><sub>The GoPiGo3 base, Raspberry Pi and camera</sub></td>
    <td align="center"><img src="docs/presentation/images/robot_top.jpg" height="300" alt="AURA from above with its touch screen"><br><sub>AURA from above, with its touch screen</sub></td>
  </tr>
</table>

</div>

> Built by Team 9 for **Intro to Robotics, Fall 2026**. It is a classroom demo on a home-made course, not a medical product.

---

## Contents

1. [What AURA does](#what-aura-does)
2. [A patient visit, step by step](#a-patient-visit-step-by-step)
3. [Meet the hardware](#meet-the-hardware)
4. [How it works](#how-it-works)
5. [The track and the routes](#the-track-and-the-routes)
6. [Going around obstacles](#going-around-obstacles)
7. [Safety](#safety)
8. [QR check-in and privacy](#qr-check-in-and-privacy)
9. [Results, and what is not proven yet](#results-and-what-is-not-proven-yet)
10. [Run it yourself](#run-it-yourself)
11. [Project layout](#project-layout)
12. [Limits and future work](#limits-and-future-work)
13. [Team and documents](#team-and-documents)

---

## What AURA does

Patients in a hospital often need help finding a room, and staff lose time walking them there. AURA is a robot that does the walking:

| It can | How |
| --- | --- |
| **Check a patient in** | Reads a QR code with its camera and greets the patient by name |
| **Lead the way** | Drives a fixed route to one or two rooms, slowly enough for a person to follow |
| **Get around things** | Stops for anything in the path, waits a moment for people to move, then goes round what stays |
| **Ask for help** | If no way through exists, it says so and stops instead of pushing on |
| **Come home** | Returns to its start spot and faces the way it did before |
| **Stay safe** | Starts stopped, and a tap on the screen stops it at once |

Everything runs **on the robot itself**. No laptop or WiFi is needed during a visit.

---

## A patient visit, step by step

```mermaid
flowchart LR
    A["1. Sees a person<br/>and says hello"] --> B["2. Patient taps<br/>SCAN on the screen"]
    B --> C["3. Patient shows<br/>a QR code"]
    C --> D{"Known code?"}
    D -- "no" --> R["Refuses, does not move"]
    D -- "yes" --> E["4. Greets by name<br/>and leads the way"]
    E --> F["5. Announces<br/>arrival"]
    F --> G["6. Drives home and<br/>faces the start direction"]
```

With two stops, AURA waits at the first room until the patient taps the screen, then goes on to the second.

What the patient sees on the 240 x 320 touch screen:

<table>
  <tr>
    <td align="center"><img src="docs/presentation/images/screen_ready.png" width="170" alt="Ready screen showing distance ahead"><br><b>Ready</b><br><sub>Waiting to start, live distance ahead</sub></td>
    <td align="center"><img src="docs/presentation/images/screen_hello.png" width="170" alt="Hello screen with a SCAN button"><br><b>Hello</b><br><sub>Someone is close: tap to check in</sub></td>
    <td align="center"><img src="docs/presentation/images/screen_welcome.png" width="170" alt="Welcome screen greeting a patient by name"><br><b>Welcome</b><br><sub>Code accepted, greets by name</sub></td>
  </tr>
</table>

The bottom strip of the screen shows four lights (distance sensor, camera, voice, motors), the speed, the distance driven and the distance to go. It only shows **measured** values. If the robot stops sending data, the screen says `NO SIGNAL`.

---

## Meet the hardware

| Part | What it does for AURA |
| --- | --- |
| **GoPiGo3 + Raspberry Pi 3B** | The wheels, motor control and the on-board computer that runs everything |
| **Wheel encoders** | Measure how far the robot has driven |
| **Dexter IMU** (motion sensor) | Tells the robot which way it is facing, so it can drive straight |
| **Distance sensor on a servo** | One laser distance sensor that can look ahead, left and right |
| **Pi camera** | Reads QR codes and notices people (OpenCV and a NanoDet model) |
| **ESP32 touch screen** (240 x 320) | Shows the status and takes the patient's taps. Flashed with our own firmware |
| **USB speaker** | Speaks pre-recorded lines (a neural voice, recorded in advance on a Mac) |

<details>
<summary><b>Sensor placement map</b> (click to open)</summary>

<img src="docs/sensor_map.png" width="700" alt="Diagram showing where each sensor is mounted on the robot">

The LiDAR, thermal camera, temperature and heart-rate sensors are also fitted or on hand, but are **not used** by this demo.

</details>

---

## How it works

One program, the **AURA service**, starts when the robot boots. It owns every device (sensor, motors, speaker, camera, screen), so two programs can never fight over the motors. It works in four stages, with safety checks able to stop it at any point.

```mermaid
flowchart LR
    subgraph SENSE["Sense"]
      S1["Distance sensor"]
      S2["Wheel encoders"]
      S3["IMU heading"]
      S4["Camera"]
      S5["Touch screen"]
    end
    subgraph UNDERSTAND["Understand"]
      U1["Where am I along the route?"]
      U2["Is something in the way?"]
      U3["Is this a valid QR code?"]
    end
    subgraph DECIDE["Decide"]
      D1["Follow the route"]
      D2["Wait, or go round"]
      D3["Ask for help"]
    end
    subgraph ACT["Act"]
      A1["Wheels"]
      A2["Screen"]
      A3["Speaker"]
    end
    SENSE --> UNDERSTAND --> DECIDE --> ACT
    SAFE["Safety checks:<br/>stop on touch, sensor fault,<br/>blocked wheels, time limit"] -.-> ACT
```

**Driving straight.** The encoders say how far AURA has gone (the two wheel angles are averaged and multiplied by the wheel circumference). The IMU says which way it faces. If the heading drifts, AURA sets one wheel slightly ahead of the other to steer back. It moves in short steps, so if commands stop arriving, the wheels stop too.

---

## The track and the routes

We built a course from everyday items (suitcases, boxes, water bottles) to stand in for a hospital corridor, measured it from phone photos, and drew it to scale.

<table>
  <tr>
    <td align="center"><img src="docs/presentation/images/track_top.jpg" height="330" alt="Photo of the course from above with AURA at the start"><br><sub>The real course from above</sub></td>
    <td align="center"><img src="docs/presentation/images/track_layout.png" height="330" alt="Drawn floor layout of the course with routes to rooms A and B"><br><sub>The same course, drawn</sub></td>
  </tr>
</table>

Both routes start at the same **home** spot. Room A is about 2 m away and room B about 4.7 m. A route is a list of simple legs ("forward 110 cm, turn left, forward 65 cm ...") in [`aura/track.json`](aura/track.json).

<p align="center"><img src="docs/route_map.png" width="520" alt="Route to A in blue and route to B in red, with leg lengths in centimetres"></p>

The way home is the same route in reverse. After a detour around an object, AURA steers for the **next corner** of the route, so a detour does not throw the rest of the trip off.

> **Why fixed routes?** We first tried navigating by a floor map with wall matching. It drifted on the real floor, so we switched to fixed routes plus live obstacle sensing. The map-based code is still in the repository as a fallback (`aura/tracknav.py`), but the demo uses fixed routes (`aura/routenav.py`).

The three long legs of the route to B are **measured on the first clear trip** and saved on the robot, so they do not need to be typed in. Delete `~/aura_route.json` on the robot to measure again.

---

## Going around obstacles

AURA is **not told** where objects are. It finds them while driving: it stops regularly to look ahead and to both sides with the servo-mounted sensor. The servo moves only when needed and is powered off at rest, so it is spared.

```mermaid
flowchart TD
    A["Drive a short step"] --> B{"Something<br/>in the way?"}
    B -- "no" --> A
    B -- "yes" --> C["Stop and wait 2 s<br/>(people usually move)"]
    C --> D{"Gone?"}
    D -- "yes" --> A
    D -- "no" --> E["Look right and left,<br/>pick the roomier side"]
    E --> F{"Room to pass?"}
    F -- "yes" --> G["Step aside, pass it,<br/>rejoin the route"]
    G --> A
    F -- "no, keep trying" --> H{"Still blocked<br/>after about 45 s?"}
    H -- "no" --> E
    H -- "yes" --> I["Say 'please help'<br/>and stop for good"]
```

The camera is used to read QR codes and to notice **people**, not to measure distance. In floor tests, distances guessed from the picture created obstacles that were not there, so we removed that idea.

---

## Safety

| Rule | What happens |
| --- | --- |
| Starts **stopped** | Nothing moves until a patient checks in or staff start a run |
| **Tap the screen** | Stops at once, mid-run |
| Bad or missing distance reading | Stops |
| Wheels blocked | Stops and asks for help |
| No way around an object | Asks for help and stops |
| Run time limit reached | Stops |
| Program crash or restart | Wheels only receive short moves, a separate script halts the motors, and the service restarts **stopped** |
| After any stop | The run stays stopped until someone **starts a new one**. It never resumes by itself |

At power-up, AURA checks its parts and says "All systems are ready", or asks for staff.

---

## QR check-in and privacy

Each check-in code holds only **where to go and an ID number**. The patient's name is looked up on the robot, never stored in the code.

```text
AURA:DEST:A:P001        ->  go to room A, patient P001
AURA:DEST:A+B:P002      ->  go to A, then B, patient P002
AURA:DEST:Z:P999        ->  unknown, refused, the robot does not move
```

<table>
  <tr>
    <td align="center"><img src="docs/codes/P001_Alex_A.png" width="190" alt="Check-in QR code for patient P001, room A"><br><sub>Valid code: <code>P001</code>, room A</sub></td>
    <td align="center"><img src="docs/codes/not_a_patient.png" width="190" alt="QR code AURA should refuse"><br><sub>Unknown code: AURA refuses it</sub></td>
  </tr>
</table>

The patient list is [`aura/patients.json`](aura/patients.json). Use made-up names for demos.

---

## Results, and what is not proven yet

We keep **simulated** and **real-robot** results separate on purpose.

| | Result | Where |
| --- | --- | --- |
| Automated tests | **99 of 99 pass** (`python3 -m unittest discover -s test`) | Simulation |
| One random object on the route | **300 of 300** trips finished with no contact | Simulation |
| Two random objects | **94 of 100** finished cleanly, 3 asked for help, 3 touched an object | Simulation |
| Route to A and back | Completed | Real robot |
| Route to B and back | Completed | Real robot |
| Two-stop visit around obstacles and home | Completed (2026-12-13) | Real robot |
| Turns | Within 1.5 degrees; a 20 cm trip out and back ended within 0.1 cm | Real robot |

> **Honest note:** the simulator is our own small 2D model with round obstacles and an ideal sensor. It tests the decision logic, not how the real robot behaves on the floor. We have **not** yet measured a success rate or the final position error over many real runs.

<details>
<summary><b>Hardware checks, in detail</b></summary>

Observed on the robot:

- [x] Screen flashed (ILI9341) on the Pi's USB port; original firmware kept in `firmware/backup/`
- [x] Service starts by itself after a reboot and feeds the screen
- [x] Check-in code read, patient welcomed, run to A and back
- [x] Range sensor points straight ahead with the `aim -35` correction
- [x] A stuck range sensor recovers in software, without a power cycle
- [x] Camera recognition finds a person in a sample photo on the Pi
- [x] Motion sensor responds on port AD1
- [x] Speaker browns out at 100% volume, stable at 50%
- [x] Turns within 1.5 degrees; 20 cm out and back within 0.1 cm
- [x] Two-stop visit around obstacles and home

Still to do on the floor:

- [ ] Go, arrive, return: record how far from the start it ends
- [ ] Obstacle course: a box, a second box, a person walking across
- [ ] Distance readings against a flat target at 20 cm and 50 cm
- [ ] Wheels-up live test: direction, stop, Ctrl-C, dropped SSH, killed process
- [ ] Obstacle-stop floor test: record speed, threshold, clear distance at rest
- [ ] LiDAR (no data yet): not needed for this demo

</details>

---

## Run it yourself

### 1. Software tests (any computer, no robot needed)

```sh
python3 -m unittest discover -s test
```

This runs the navigation, safety, QR-code and simulator tests with fake inputs. It takes about two minutes and never touches hardware.

### 2. Put the code on the robot

On your computer, add an SSH alias named `aura` to `~/.ssh/config` (kept outside this repository):

```text
Host aura
  HostName <robot address>
  User <robot user>
```

Then copy the code across and (re)start the service:

```sh
./scripts/deploy.sh
```

Once, **on the Pi**, with internet: `scripts/setup_vision.sh` (person and QR recognition) and `sudo scripts/harden_wifi.sh` (WiFi stays on and reconnects).

### 3. Everyday commands

| Command (from your computer) | What it does | Moves? |
| --- | --- | --- |
| `./scripts/deploy.sh` | Copy code to the Pi and restart the service | No (servo sweeps) |
| `./scripts/aura.sh status` | Live readings, working parts, position, screen reply | No |
| `./scripts/aura.sh go A` or `go A+B` | Run to the stop(s) and back | **Yes** |
| `./scripts/aura.sh stop` | Stop a run | No |
| `./scripts/aura.sh look` | Sweep the distance sensor once | Servo only |
| `./scripts/aura.sh aim -35` | Correct where "straight ahead" is for the sensor servo | Servo only |
| `./scripts/aura.sh horizon 0.5` | Where level is in the camera picture (0 top, 1 bottom) | No |
| `./scripts/flash_display.sh` | Load the screen firmware through the Pi | No |

> **Before any command that moves the robot:** make sure the floor is clear and someone can reach the screen (tap to stop) and the power switch.

Starting a visit without a code: staff hold the screen for 3 seconds.

### 4. Adding or changing patients

1. Edit `aura/patients.json` (ID, first name, stops `"A"`, `"B"`, `"A+B"` or `"B+A"`).
2. `python scripts/make_codes.py` makes the QR codes in `docs/codes/` (needs `pip install segno`).
3. `python scripts/make_voice.py <model>` records the spoken greetings (needs a Piper voice model).
4. `./scripts/deploy.sh`.

### 5. The simpler obstacle-stop demo

A separate, minimal program drives straight and stops for good at an obstacle. Stop the service first, on the Pi (`systemctl --user stop aura`), then in `~/aura_robot`:

```sh
~/pawvigate-env/bin/python -m aura.range_check --count 20     # readings only
~/pawvigate-env/bin/python -m aura.run                        # dry run, motors untouched
~/pawvigate-env/bin/python -m aura.run --live                 # drives after you type start
```

Start the service again with `systemctl --user start aura`.

<details>
<summary><b>Setup notes and tips</b></summary>

- **Presentation checklist:** fresh batteries; unplug the unused LiDAR adapter (it draws power); power the robot off and on and wait for "All systems are ready" and four green lights; make sure the room matches the track drawing; put the robot on its start spot facing the door with blinds; keep a code open on a phone at full brightness; rehearse the whole route at least three times.
- **Speaker volume** is 50%. The speaker draws its power from the Pi, and at 100% it drops out and can reboot the robot. With a stronger supply, set `AURA_VOLUME` in the service.
- **`SENSOR ERROR` on the screen:** the robot will not drive. A sensor left stuck by a restart usually recovers by itself. If the error stays, shut the Pi down, switch the robot off for 10 seconds, check the sensor cable, and switch on.
- **Logs:** health and reconnect attempts are written to `~/aura.log` every 10 seconds.
- **Hot Pi:** the Pi can reach about 84 C and slow itself down. A small fan helps.
- **Hardware test scripts** in `test/` (`check_*.py`, `*_test.py`) use the hardware directly. Stop the service first.
- **Screen firmware:** build with `scripts/build_display.sh` (needs `arduino-cli`, the esp32 core and TFT_eSPI). The original program is in `firmware/backup/`.
- **Demo floor:** a hard floor. Wheel-encoder position drifts more on carpet.

</details>

---

## Project layout

```text
aura_robot/
├── aura/                    the robot's code (runs on the Raspberry Pi)
│   ├── service.py           the always-on service: owns every device, runs a visit
│   ├── routenav.py          fixed-route driving and going round obstacles
│   ├── nav.py               shared navigation: waiting, give-up, sensor checks
│   ├── mission.py           one or two stops and the trip home
│   ├── safety.py            obstacle-stop control loop (no hardware imports)
│   ├── hardware.py          motors, sensor, speaker and screen drivers
│   ├── vision.py            camera: QR codes and people
│   ├── odometry.py          position from encoders and IMU heading
│   ├── track.json           the course and the legs of each route
│   ├── patients.json        patient IDs, first names and stops
│   └── voice/               the recorded spoken lines
├── firmware/aura_display/   ESP32 touch-screen sketch (backup of the original in backup/)
├── scripts/                 deploy, control, build and image/voice generators
├── test/                    99 software tests, the 2D simulator (sim.py) and hardware checks
└── docs/                    maps, QR codes, screen captures and the presentation
```

---

## Limits and future work

**Limits we know about**

- There is **one narrow distance sensor**. It can miss black, clear, very low or thin objects (shoes, cables, table legs), and it cannot see behind the robot.
- Encoder position **drifts**, more on carpet. The route assumes the robot starts on its marked spot.
- The simulator is simplified (round obstacles, ideal sensor), so simulation results do not guarantee real-floor results.
- The course is a home-made stand-in, not a real hospital.

**Next steps**

- Set up the **LiDAR** for wider sensing.
- Add **printed markers** (such as AprilTags) at the rooms to confirm arrival and correct drift.
- A **dashboard for staff**, and features we left out, such as medication delivery.

---

## Team and documents

**Team 9 (AURA):** Raiyan, Adnan, Harry, Jagruthi and Ritesh.

| Document | What it is |
| --- | --- |
| [`docs/presentation/AURA_Presentation.pdf`](docs/presentation/AURA_Presentation.pdf) | The 18-slide class presentation |
| [`docs/presentation/AURA_Speech.md`](docs/presentation/AURA_Speech.md) | Who says what, and likely questions |
| [`docs/video_demo.md`](docs/video_demo.md) | Plan for the video demonstration |
| [`CLAUDE.md`](CLAUDE.md) | The project brief and milestones |
