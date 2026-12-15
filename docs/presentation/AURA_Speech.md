# AURA presentation script

| Speaker | Slides |
| --- | --- |
| Raiyan | 1, 2 (intro), 8, 9 |
| Jagruthi | 3, 10, 11 |
| Adnan | 4, 5, 15 |
| Harry | 6, 7, 14, 16 |
| Ritesh | 12, 13, 17, 18 |

## Raiyan

**Slide 1: AURA**
Hello everyone. We are Team 9, Team AURA: Raiyan, Adnan, Harry, Jagruthi and Ritesh. AURA stands for Autonomous Unified Routing Assistant. It is a hospital escort robot: you check in with a QR code, and it leads you to your room.

**Slide 2: The problem and our objective**
Patients often need help finding rooms, and staff lose time walking them there. Our goal was a robot that checks a patient in, leads them along a route, gets around things in the way, asks for help when it can't, and comes back. The table compares this with our pre-proposal. Some features, such as medication delivery, are left for future work. Jagruthi will show you a visit.

## Jagruthi

**Slide 3: A patient visit**
A visit has five steps. AURA greets the person it sees. The patient taps the screen and shows a QR code. AURA says their name and leads the way. It announces the arrival, then drives home. The code holds only the destination and an ID number, never the patient's name. Adnan will explain how it is built.

## Adnan

**Slide 4: Hardware**
The base is a GoPiGo3 with a Raspberry Pi 3B. A camera reads QR codes and spots people. A laser distance sensor on a servo finds obstacles. A motion sensor gives the heading, and wheel encoders measure distance. A touch screen and a speaker talk to the patient.

**Slide 5: Software**
The software is written in Python and works in four stages: sense, understand, decide and act. One service runs all the time and owns every device, so two programs never fight over the motors. Safety checks can stop it at any point. Harry will show our track.

## Harry

**Slide 6: The demo track**
We built a course from everyday items, such as suitcases, boxes and water bottles, to act as a hospital corridor. We measured it from phone photos and drew the floor layout on the right.

**Slide 7: Route map**
Both routes start at the same home point. Room A is about 2 metres away and room B about 4.7. After going around an object, AURA steers for the next corner, so the detour doesn't throw off the route. The way home is the same route in reverse. Raiyan will explain how it drives.

## Raiyan

**Slide 8: Staying on course**
The wheel encoders tell AURA how far it has gone, and the motion sensor tells it which way it faces. If it drifts, it pushes one wheel slightly ahead to correct. It moves in short steps, so if the commands stop, the wheels stop too. It is slow on purpose, so a patient can follow.

**Slide 9: Going round objects**
AURA isn't told where objects are. About every 20 centimetres it stops and sweeps the sensor. If something is in the way, it waits two seconds, checks right and left, takes the roomier side and returns to the route. If there is no way through, it asks for staff help. Now let's see it.

## Jagruthi

**Slide 10: Video 1**
This is a full visit: check-in, the drive to room A, and the trip back home.
*Play the video.*

**Slide 11: Video 2**
Here we put an object in the way. Watch it stop, check both sides and go around.
*Play the video.*

## Ritesh

**Slide 12: Video 3**
Now the robot is boxed in. It tries to find a way, and when it can't, it asks for staff help and stops.
*Play the video.*

**Slide 13: Video 4**
This is a recap with two stops: the greeting, room A, room B and home.
*Play the video.* Harry will talk about safety.

## Harry

**Slide 14: Safety**
AURA starts stopped, and a tap on the screen stops it during a run. It also stops if the distance sensor gives a bad reading or the wheels are blocked. A stopped run stays stopped until someone starts a new one. Adnan has our results.

## Adnan

**Slide 15: Testing and results**
All 99 software tests pass. In simulation, all 300 trips with one random object finished without contact. With two objects, 94 out of 100 did; three asked for help and three touched an object. On the real robot, both routes reached the room and came back. We have not yet measured a success rate over many real runs.

## Harry

**Slide 16: Challenges**
The real floor taught us the most. Navigating by a floor map drifted, so we switched to fixed routes. The robot hit a wide suitcase, so now it keeps stepping out until the way is open. The narrow sensor beam missed things, so it now sweeps left and right.

## Ritesh

**Slide 17: Limits and future work**
AURA still has limits. One narrow sensor can miss black, clear or very low objects, and it can't see behind itself. Next, we would add LiDAR, printed markers to correct drift, and a dashboard for staff.

**Slide 18: Thank you**
Thank you for listening. We are happy to take questions. Raiyan and Adnan will take the technical ones.

## Likely questions (Raiyan and Adnan)

**Why not use the camera to detect obstacles?**
Its distance estimates created objects that weren't there, so the laser sensor handles distance.

**Why didn't you use the LiDAR?**
We didn't set it up for this demo. It is our first item of future work.

**How does it know how far it has driven?**
It averages the two wheel encoder angles and multiplies by the wheel circumference. The wheels are 66.5 mm across.

**What happens if the program crashes?**
The wheels only get short movements, a separate script stops the motors, and the service restarts in a stopped state.

**Is it mapping the room?**
No. It follows fixed routes. We tried navigating by a floor map, but it did not work well on the real floor.
