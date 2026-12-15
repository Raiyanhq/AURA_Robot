# AURA video demonstration

Target: show every feature, several test scenarios, and why it was built this way.

## Before filming

- Fresh batteries. A small fan on the Pi: it slows down when hot.
- Room laid out as in `docs/track_map.png`. A is the box corner, B the far room. Tape the start spot
  and put a sign on each room so viewers can see where it is going.
- A visit to both rooms takes about 6 minutes: record it whole and speed up the driving when editing,
  saying so on screen.
- Codes from `docs/codes/` on a phone at full brightness.
- Film in landscape, steady, from a corner high enough to see the whole floor. Film the screen
  close up separately. Keep the room quiet so the voice records clearly.
- Rehearse each scene once. A scene that goes wrong is filmed again from the start mark.

## Scenes

| # | Do this | The viewer sees |
| --- | --- | --- |
| 1 | Switch the robot on | It starts by itself, checks its parts and says it is ready; four green lights |
| 2 | Walk up to it | It greets you and shows SCAN |
| 3 | Scan `not_a_patient.png` | It refuses the code and does not move |
| 4 | Scan Raiyan's code (empty course) | Welcome by name, drive to A, wait for a tap, drive to B, return, face the same way |
| 5 | Scan Raiyan's code with a small box (under 20 cm) against one side of the long corridor | It goes round the box without leaving the corridor |
| 6 | Step into its path while it drives, then step away | It stops, says "Excuse me", thanks you, carries on |
| 7 | Scan Adnan's code | The same robot, a different patient and order: B first, then A |
| 8 | Tap the screen while it drives | It stops at once and stays stopped |

## Design decisions to say on camera

- **The code holds no name.** Only the stops and an ID; the name is looked up on the robot.
- **Range sensor on a servo.** One sensor covers the front and both sides. It moves only when
  needed, to spare the servo.
- **A floor plan plus live sensing.** Walls are known from the map; anything the map does not
  explain is treated as an obstacle and avoided, and people are waited for.
- **It checks where it is against the walls** every few tens of centimetres, so errors do not build up.
- **Motion sensor plus wheel encoders.** Encoders measure distance; the motion sensor checks the
  heading, because wheels slip.
- **The camera reads codes and finds people, not distances.** In floor tests, distances guessed
  from the picture created obstacles that were not there, so we removed them from the map.
- **Safety first.** It starts stopped, any touch stops it, and a sensor fault stops it for good.
- **Runs on its own.** Everything runs on the Raspberry Pi; no WiFi or laptop is needed.

## Honest limits (worth one sentence in the video)

It has one narrow range sensor, so very low or thin things can be missed. It relies on the room
matching its map, and the narrowest gaps leave only a few centimetres on each side.
