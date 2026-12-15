"""Build the presentation as a PDF and an editable PowerPoint from one layout.

    pip install reportlab python-pptx pillow
    python3 scripts/make_presentation.py

Writes docs/presentation/AURA_Presentation.pdf and .pptx. The video spaces are empty boxes:
insert the videos into the PowerPoint (a PDF cannot play them reliably).

Uses the Arial fonts that come with macOS. The script stops if any text does not fit its box,
if two pieces of text overlap, or if anything falls off the slide.
"""
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "presentation"
IMAGES = OUT / "images"
FONTS = Path("/System/Library/Fonts/Supplemental")

W, H = 1280, 720            # layout units; 1 unit = 0.75 pt = 9525 EMU

NAVY, TEAL, INK, GREY = "#102a43", "#0e8a8a", "#1f2933", "#5b6b7b"
PALE, LINE, WHITE = "#f2f6f9", "#d3dde6", "#ffffff"
GREEN, BLUE, RED, AMBER = "#2e8b57", "#1f6fb2", "#c0392b", "#b7791f"
TINT = {TEAL: "#e4f4f3", BLUE: "#e6f0f9", GREEN: "#e7f4ec", RED: "#fbeae8", AMBER: "#fbf1de",
        NAVY: "#e8eef5"}

STYLES = {(False, False): "Arial", (True, False): "Arial Bold", (False, True): "Arial Italic",
          (True, True): "Arial Bold Italic"}
for name in STYLES.values():
    pdfmetrics.registerFont(TTFont(name, str(FONTS / f"{name}.ttf")))


def width_of(text, size, bold=False, italic=False):
    return pdfmetrics.stringWidth(text, STYLES[bold, italic], size)


def wrap(text, width, size, bold=False, italic=False):
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split(" "):
            trial = f"{line} {word}" if line else word
            if width_of(trial, size, bold, italic) <= width:
                line = trial
                continue
            if not line or width_of(word, size, bold, italic) > width:
                raise ValueError(f"word too wide for {width}px: {word!r}")
            lines.append(line)
            line = word
        lines.append(line)
    return lines


class Slide:
    """A list of things to draw. Text is wrapped here, so both outputs break lines alike."""

    def __init__(self):
        self.items, self.texts = [], []

    def _inside(self, x, y, w, h, what):
        if x < -0.5 or y < -0.5 or x + w > W + 0.5 or y + h > H + 0.5:
            raise ValueError(f"off the slide: {what} at {x},{y} {w}x{h}")

    def rect(self, x, y, w, h, fill=None, line=None, radius=0, dash=False, weight=1.0):
        self._inside(x, y, w, h, "box")
        self.items.append(("rect", x, y, w, h, fill, line, radius, dash, weight))

    def oval(self, x, y, w, h, fill=None, line=None, weight=1.0):
        self._inside(x, y, w, h, "oval")
        self.items.append(("oval", x, y, w, h, fill, line, weight))

    def line(self, x1, y1, x2, y2, color=GREY, weight=2.0, arrow=False, dash=False):
        self._inside(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1), "line")
        self.items.append(("line", x1, y1, x2, y2, color, weight, arrow, dash))

    def text(self, x, y, w, text, size=18, color=INK, bold=False, italic=False, align="left",
             spacing=1.3, height=None, middle=False):
        """Returns the y just below the text. With height, the text must fit in it."""
        lines = wrap(text, w, size, bold, italic)
        step = size * spacing
        used = step * len(lines)
        if height is not None:
            if used > height + 0.5:
                raise ValueError(f"text needs {used:.0f}px, has {height}: {text[:60]!r}")
            if middle:
                y += (height - used) / 2
        self._inside(x, y, w, used, f"text {text[:40]!r}")
        widest = max(width_of(l, size, bold, italic) for l in lines)
        left = x + {"left": 0, "center": (w - widest) / 2, "right": w - widest}[align]
        box = (left, y + step * 0.08, left + widest, y + used - step * 0.08, text[:40])
        for other in self.texts:
            if box[0] < other[2] - 1 and other[0] < box[2] - 1 and box[1] < other[3] - 1 and other[1] < box[3] - 1:
                raise ValueError(f"text overlaps: {box[4]!r} and {other[4]!r}")
        self.texts.append(box)
        self.items.append(("text", x, y, w, lines, size, color, bold, italic, align, step))
        return y + used

    def image(self, name, x, y, w, h, border=True):
        """Fit the picture inside the box without stretching it. Returns where it landed."""
        path = IMAGES / name
        iw, ih = Image.open(path).size
        scale = min(w / iw, h / ih)
        nw, nh = iw * scale, ih * scale
        nx, ny = x + (w - nw) / 2, y + (h - nh) / 2
        self._inside(nx, ny, nw, nh, name)
        self.items.append(("image", nx, ny, nw, nh, str(path)))
        if border:
            self.rect(nx, ny, nw, nh, line=LINE)
        return nx, ny, nw, nh

    # ---------- building blocks ----------
    def card(self, x, y, w, h, title, body, accent=TEAL, size=16, title_size=19):
        self.rect(x, y, w, h, fill=PALE, radius=10)
        self.rect(x, y + 10, 5, h - 20, fill=accent)
        below = self.text(x + 20, y + 12, w - 36, title, title_size, NAVY, bold=True)
        self.text(x + 20, below + 4, w - 36, body, size, INK, height=y + h - below - 10)

    def bullets(self, x, y, w, items, size=18, gap=10, color=TEAL):
        for item in items:
            self.oval(x, y + size * 0.45, 8, 8, fill=color)
            y = self.text(x + 20, y, w - 20, item, size) + gap
        return y

    def badge(self, x, y, d, label, fill=TEAL, size=15):
        self.oval(x, y, d, d, fill=fill)
        self.text(x, y, d, label, size, WHITE, bold=True, align="center", height=d, middle=True)

    def node(self, x, y, w, h, title, body="", accent=TEAL, size=14, title_size=17):
        self.rect(x, y, w, h, fill=TINT[accent], line=accent, radius=8, weight=1.5)
        if body:
            used = len(wrap(title, w - 16, title_size, True)) * title_size * 1.3
            used += len(wrap(body, w - 16, size)) * size * 1.3
            if used > h - 4:
                raise ValueError(f"box too small for {title!r}")
            top = self.text(x + 8, y + (h - used) / 2, w - 16, title, title_size, NAVY, bold=True, align="center")
            self.text(x + 8, top, w - 16, body, size, INK, align="center")
        else:
            self.text(x + 8, y, w - 16, title, title_size, NAVY, bold=True, align="center",
                      height=h, middle=True)

    def table(self, x, y, widths, rows, size=15, pad=9, head=NAVY, bold_first=True):
        for number, row in enumerate(rows):
            heading = number == 0
            tall = max(len(wrap(cell, w - 2 * pad, size, heading or (bold_first and i == 0)))
                       for i, (cell, w) in enumerate(zip(row, widths))) * size * 1.3 + 2 * pad
            total = sum(widths)
            self.rect(x, y, total, tall, fill=head if heading else (PALE if number % 2 else WHITE))
            left = x
            for i, (cell, w) in enumerate(zip(row, widths)):
                self.text(left + pad, y + pad, w - 2 * pad, cell, size, WHITE if heading else INK,
                          bold=heading or (bold_first and i == 0))
                left += w
            y += tall
            self.line(x, y, x + total, y, LINE, 1)
        return y


def standard(title, subtitle=""):
    slide = Slide()
    slide.rect(0, 0, W, 8, fill=NAVY)
    slide.rect(56, 40, 6, 44, fill=TEAL)
    slide.text(76, 38, 1140, title, 34, NAVY, bold=True, height=48)
    if subtitle:
        slide.text(76, 88, 1140, subtitle, 17, GREY, height=24)
    slide.line(56, 682, 1224, 682, LINE, 1)
    slide.text(56, 690, 700, "AURA  ·  Team 9  ·  CSC 4120/6120 Introduction to Robotics  ·  Fall 2026", 13, GREY)
    return slide


def video_slide(number, title, subtitle, watch, behind):
    slide = standard(title, subtitle)
    x, y, w, h = 56, 128, 800, 450                  # 16:9
    slide.rect(x, y, w, h, fill=PALE, line=TEAL, radius=12, dash=True, weight=2)
    slide.oval(x + w / 2 - 42, y + 140, 84, 84, fill=TEAL)
    slide.items.append(("play", x + w / 2 - 13, y + 160, 36, 44, WHITE))
    slide.text(x, y + 250, w, f"VIDEO {number}", 30, NAVY, bold=True, align="center")
    slide.text(x, y + 294, w, "Insert video here (16:9, landscape)", 17, GREY, align="center")
    slide.rect(56, 594, 800, 76, fill=TINT[NAVY], radius=8)
    slide.text(72, 600, 100, "Behind it", 15, NAVY, bold=True, height=64, middle=True)
    slide.text(172, 600, 670, behind, 15, INK, height=64, middle=True)
    slide.text(884, 126, 340, "What to watch for", 20, NAVY, bold=True)
    top = 166
    for index, (head, body) in enumerate(watch, 1):
        slide.badge(884, top + 1, 26, str(index), size=14)
        below = slide.text(922, top + 2, 302, head, 16, NAVY, bold=True)
        top = slide.text(922, below + 1, 302, body, 14, INK, spacing=1.28) + 14
    if top > 678:
        raise ValueError(f"too much to watch for on video {number}")
    return slide


# ============================================================ the slides
def title_slide():
    s = Slide()
    s.rect(0, 0, 760, H, fill=NAVY)
    s.rect(72, 96, 90, 6, fill="#35c2c1")
    s.text(72, 118, 640, "AURA", 104, WHITE, bold=True, spacing=1.15)
    s.text(72, 248, 640, "Autonomous Unified Routing Assistant", 30, "#9fe3e2", bold=True)
    s.text(72, 300, 620, "A hospital patient-escort robot: check in with a QR code, then follow AURA "
                         "to your room.", 21, "#e6eef5", spacing=1.4)
    s.text(72, 424, 640, "Team 9  ·  Team AURA", 20, WHITE, bold=True)
    s.text(72, 460, 640, "Md Raiyan Haque  ·  Adnan Sakib  ·  Harry Ahsan\nJagruthi Vadlamudi  ·  Ritesh Dumpala",
           19, "#e6eef5", spacing=1.5)
    s.text(72, 566, 640, "CSC 4120/6120 Introduction to Robotics  ·  Fall 2026\n"
                         "Georgia State University  ·  Instructor: Dr. Yoon Jae Lee", 16, "#b8c9d9", spacing=1.6)
    s.image("robot_base.jpg", 790, 156, 460, 372)
    s.text(790, 544, 460, "The GoPiGo3 base that AURA is built on (early build)", 14, GREY, align="center")
    return s


def problem_slide():
    s = standard("The problem and our objective", "Why a hospital escort robot, and what we set out to show")
    s.text(56, 132, 470, "The problem", 22, NAVY, bold=True)
    y = s.bullets(56, 172, 480, [
        "Patients often need help finding rooms and departments.",
        "Staff lose time walking people instead of caring for them.",
        "A sign cannot check who you are, or react to something in the way."], size=18, gap=12)
    s.rect(56, y + 16, 490, 186, fill=TINT[TEAL], radius=12)
    s.text(78, y + 30, 446, "Our objective", 20, TEAL, bold=True)
    s.text(78, y + 66, 446, "Check a patient in by QR code, lead them along a route, get around "
                            "whatever is put in the way, ask for staff help when that is impossible, "
                            "and return for the next patient.", 18, INK, height=132)
    s.text(590, 132, 630, "Goals from our pre-proposal, and where they stand", 22, NAVY, bold=True)
    bottom = s.table(590, 174, [164, 170, 300], [
        ["Goal", "Target", "Where it stands"],
        ["Collision safety", "0 collisions", "Goes round objects; simulation results on slide 15"],
        ["Route completion", "90% or more of runs", "Room A, room B and the return completed; rate over many runs not yet measured"],
        ["Patient check", "Correct demo IDs only", "5 demo codes accepted; unknown codes refused"],
        ["Staff help", "At most 1 per normal route", "Asked for only when AURA cannot get through"],
        ["Arrival record, rounds, medication", "Stretch features", "Not built: future work"]], size=15)
    s.text(590, bottom + 12, 630, "This demo uses made-up patients only. No diagnosis, prescribing or real patient records.",
           14, GREY, italic=True)
    return s


def journey_slide():
    s = standard("A patient visit, step by step", "One always-on program handles the whole visit, from greeting to returning home")
    steps = [
        ("Greet", "The camera spots a person near the robot.", "“Hello, and welcome. I am AURA.”"),
        ("Check in", "Tap the screen and show a QR code to the camera.", "“Hello Alex, welcome. You are checked in.”"),
        ("Escort", "AURA leads the way and the screen shows the distance left.", "“Please step aside, then follow me…”"),
        ("Arrive", "It announces arrival and waits.", "“We have arrived. Please take a seat.”"),
        ("Return", "It drives home and faces forward again.", "“I am back, and ready to help the next patient.”")]
    for i, (head, body, quote) in enumerate(steps):
        x = 56 + i * 236
        s.rect(x, 128, 224, 206, fill=PALE, radius=10)
        s.badge(x + 16, 142, 34, str(i + 1), size=17)
        s.text(x + 60, 147, 150, head, 20, NAVY, bold=True)
        s.text(x + 16, 188, 196, body, 15, INK, height=66)
        s.text(x + 16, 262, 196, quote, 14, TEAL, italic=True, height=66)
    for i, (name, label) in enumerate([("screen_hello.png", "Greeting"), ("screen_welcome.png", "Checked in"),
                                       ("screen_ready.png", "Ready")]):
        x = 56 + i * 188
        s.image(name, x, 350, 172, 292, border=False)
        s.text(x, 648, 172, label, 14, GREY, align="center")
    s.rect(640, 354, 584, 314, fill=WHITE, line=LINE, radius=12)
    s.image("qr_demo.png", 656, 390, 220, 220, border=False)
    s.text(656, 622, 220, "A demo check-in code", 14, GREY, align="center")
    s.text(896, 374, 308, "What is in the code", 20, NAVY, bold=True)
    s.rect(896, 412, 308, 38, fill=PALE, radius=6)
    s.text(896, 412, 308, "AURA:DEST:A+B:P004", 18, INK, bold=True, align="center", height=38, middle=True)
    s.bullets(896, 468, 312, [
        "Only the destinations and an ID number.",
        "The name is looked up on the robot, never stored in the code.",
        "Any other code is refused."], size=15, gap=8)
    return s


def hardware_slide():
    s = standard("Hardware", "A Raspberry Pi reads the sensors and drives the GoPiGo3 base")
    s.node(330, 300, 220, 124, "Raspberry Pi 3B", "1 GB · Debian Linux\nruns all the Python code", NAVY, size=14, title_size=20)
    left = [(146, "Pi Camera 3 Wide", "QR codes and people\nribbon cable"),
            (262, "Distance sensor", "VL53L0X laser, to 2.3 m\nI²C, on a servo (SERVO1)"),
            (378, "Motion sensor (IMU)", "BNO055, heading\nport AD1"),
            (494, "Power", "Rechargeable pack\nfeeds the board and Pi")]
    for y, head, body in left:
        s.node(56, y, 220, 92, head, body, TEAL, size=13, title_size=16)
    right = [(146, "Touch screen", "ESP32, 240×320\nUSB, shows and taps"),
             (262, "Speaker", "Spoken prompts\nUSB, volume 50%"),
             (378, "GoPiGo3 board", "Motor controller\nSPI"),
             (494, "Motors + encoders", "66.5 mm wheels\n117 mm apart")]
    for y, head, body in right:
        s.node(604, y, 220, 92, head, body, BLUE if y < 378 else GREEN, size=13, title_size=16)
    s.line(276, 192, 368, 298, TEAL, arrow=True)
    s.line(276, 308, 328, 340, TEAL, arrow=True)
    s.line(276, 424, 328, 388, TEAL, arrow=True)
    s.line(276, 540, 368, 426, AMBER, arrow=True)
    s.line(512, 298, 604, 192, BLUE, arrow=True)
    s.line(550, 340, 604, 308, BLUE, arrow=True)
    s.line(550, 388, 604, 424, GREEN, arrow=True)
    s.line(714, 470, 714, 494, GREEN, arrow=True)
    s.text(56, 606, 768, "Also on hand but not used in this demo: two-lens LiDAR, thermal and temperature sensors.",
           14, GREY, italic=True)
    s.image("robot_top.jpg", 916, 128, 260, 354)
    s.text(868, 490, 356, "The finished robot, seen from above", 14, GREY, align="center")
    s.card(868, 524, 356, 110, "Layout on the chassis",
           "Distance sensor and servo at the front; screen on top of the speaker at the back.", BLUE,
           size=14, title_size=16)
    return s


def software_slide():
    s = standard("Software architecture", "Sense, understand, decide, act: Python on the Pi, plus a small screen sketch on the ESP32")
    columns = [
        ("Sense", TEAL, [("sensors.py", "one thread owns the distance sensor"), ("Camera", "live pictures"),
                         ("Encoders and IMU", "wheel angle and heading"), ("Touch screen", "tap and hold")]),
        ("Understand", BLUE, [("vision.py", "reads QR codes (OpenCV), finds people (NanoDet)"),
                              ("odometry.py", "where the robot is and which way it faces"),
                              ("status.py", "what the screen should say")]),
        ("Decide", NAVY, [("service.py", "check-in, voice and run state"),
                          ("mission.py", "stops in order, then home"),
                          ("routenav.py", "fixed routes and going round objects")]),
        ("Act", GREEN, [("hardware.py", "motors, servo and speaker"), ("Piper voice", "lines generated in advance"),
                        ("ESP32 firmware", "draws the screen")])]
    for i, (head, accent, boxes) in enumerate(columns):
        x = 56 + i * 298
        s.rect(x, 128, 274, 44, fill=accent, radius=8)
        s.text(x, 128, 274, head, 20, WHITE, bold=True, align="center", height=44, middle=True)
        for j, (name, what) in enumerate(boxes):
            s.node(x, 186 + j * 88, 274, 76, name, what, accent, size=13, title_size=16)
        if i < 3:
            s.line(x + 277, 150, x + 295, 150, GREY, 3, arrow=True)
    s.rect(56, 548, 1168, 56, fill=TINT[RED], radius=8)
    s.text(76, 548, 200, "Safety, always on", 17, RED, bold=True, height=56, middle=True)
    s.text(280, 548, 924, "Screen tap stops  ·  bad sensor reading stops  ·  blocked wheels stop  ·  time limit  ·  motors halted if the program exits",
           15, INK, height=56, middle=True)
    s.text(56, 626, 1168, "A single always-running service (systemd) owns every device, so two programs can never "
                          "fight over the motors. The tests run on a laptop with no robot attached.", 16, GREY)
    return s


def track_slide():
    s = standard("The demo track", "A hard-floor course built from everyday items stands in for a hospital corridor")
    s.image("track_top.jpg", 56, 122, 362, 456)
    s.text(56, 590, 362, "1. Start area from above", 17, NAVY, bold=True)
    s.text(56, 616, 362, "The robot with its screen lit. Suitcases, bags, boxes and bottles form the walls.", 14, INK, height=60)
    s.image("measure_a.jpg", 440, 122, 336, 456)
    s.text(440, 590, 336, "2. Measured with a phone", 17, NAVY, bold=True)
    s.text(440, 616, 336, "Corridors were measured from photos. This one is the branch to room A.", 14, INK, height=60)
    s.image("track_layout.png", 798, 116, 426, 468)
    s.text(838, 590, 386, "3. Floor layout (approximate)", 17, NAVY, bold=True)
    s.text(838, 616, 386, "Home in the middle, room A down a short branch, room B at the end of a long corridor.", 14, INK, height=60)
    return s


def route_slide():
    s = standard("Route map", "Two fixed routes from one start point; the way home is the same route reversed")
    s.image("route_map.png", 56, 126, 440, 548, border=False)
    s.table(536, 132, [92, 476, 120], [
        ["Route", "Legs, in order", "Length"],
        ["To A", "110 cm ahead, turn left, 65 cm, turn left, 25 cm", "2.0 m"],
        ["To B", "110 cm ahead, turn right, 89 cm, turn right, 220 cm, turn right, 47 cm", "4.7 m"]], size=16, pad=11)
    s.card(536, 300, 688, 106, "Fixed corner points",
           "Every corner is worked out from the leg lengths. After going round something, AURA steers for the "
           "next corner instead of repeating a distance.", TEAL, size=15, title_size=18)
    s.card(536, 420, 688, 106, "Room B is learned on the first trip",
           "Its last three legs end at walls. AURA measured them once with the way clear (89, 220 and 47 cm) "
           "and saved them for later runs.", BLUE, size=15, title_size=18)
    s.card(536, 540, 688, 106, "Two-stop patients",
           "For A then B, AURA goes back to the shared junction and carries on to B. It waits at each stop for "
           "a tap before moving on.", GREEN, size=15, title_size=18)
    return s


def motion_slide():
    s = standard("Staying on course", "Distance comes from the wheel encoders, heading from the motion sensor")
    flow = [("Encoders", "how far have I gone?", TEAL), ("IMU", "which way am I facing?", TEAL),
            ("Compare", "with the leg’s heading", BLUE), ("Correct", "push one wheel ahead", NAVY),
            ("Short step", "40° of wheel, about 2.3 cm", GREEN)]
    for i, (head, body, accent) in enumerate(flow):
        x = 56 + i * 240
        s.node(x, 136, 208, 82, head, body, accent, size=14, title_size=18)
        if i < 4:
            s.line(x + 212, 177, x + 236, 177, GREY, 3, arrow=True)
    s.line(1120, 220, 1120, 248, GREY, 2)
    s.line(160, 248, 1120, 248, GREY, 2)
    s.line(160, 248, 160, 222, GREY, 2, arrow=True)
    s.text(440, 254, 400, "repeated many times a second", 14, GREY, italic=True, align="center")
    s.text(56, 296, 560, "The two key calculations", 22, NAVY, bold=True)
    s.rect(56, 336, 560, 116, fill=PALE, radius=10)
    s.text(76, 348, 520, "Distance driven", 16, TEAL, bold=True)
    s.text(76, 374, 520, "d = (left° + right°) ÷ 2 ÷ 360 × π × 66.5 mm", 21, INK, bold=True)
    s.text(76, 412, 520, "Average of the two wheel angles times the wheel circumference.", 14, GREY)
    s.rect(56, 466, 560, 116, fill=PALE, radius=10)
    s.text(76, 478, 520, "Steering correction", 16, TEAL, bold=True)
    s.text(76, 504, 520, "steer = steer + 0.25 × heading error", 21, INK, bold=True)
    s.text(76, 542, 520, "Limited to ±45° of wheel angle, added to one wheel, taken from the other.", 14, GREY)
    s.text(660, 296, 564, "Design choices", 22, NAVY, bold=True)
    s.bullets(660, 338, 564, [
        "Wheels get short position targets. If the program freezes, they stop by themselves.",
        "Both wheels are steered from one starting point, so a lagging wheel catches up.",
        "The IMU runs without its compass, because the motors disturb it.",
        "Slow on purpose: 110° of wheel per second, about 6 cm/s, so a patient can follow."], size=17, gap=12)
    s.rect(660, 590, 564, 72, fill=TINT[GREEN], radius=10)
    s.text(678, 590, 528, "Bench check on the robot: in turns of 30° and 60°, wheels and motion sensor agreed within 1.5°.",
           17, GREEN, bold=True, height=72, middle=True)
    return s


def avoidance_slide():
    s = standard("Finding and going round objects", "The robot is not told where objects are: it keeps checking the whole time it drives")
    steps = [("Look", "Every 20 cm it stops and sweeps the sensor 24° each side. It also stops for anything close ahead while driving."),
             ("Wait", "It gives the object 2 seconds to move. A person hears “Excuse me please.”"),
             ("Make room", "It comes closer or backs off until there is space to turn."),
             ("Check both sides", "It turns right and measures, turns left and measures, and picks the roomier side."),
             ("Go round", "It steps 20 cm aside, then 12 cm more at a time until the way past is open (56 cm at most)."),
             ("Return", "It drives past, checking beside it, then comes back to the route."),
             ("No way through", "It looks again. After about 45 s it asks for staff help and stops.")]
    y = 126
    for i, (head, body) in enumerate(steps):
        accent = RED if i == 6 else TEAL
        s.rect(56, y, 690, 72, fill=TINT[accent], radius=8)
        s.badge(68, y + 20, 32, str(i + 1), fill=accent, size=16)
        s.text(114, y, 170, head, 17, NAVY, bold=True, height=72, middle=True)
        s.text(290, y, 446, body, 14, INK, height=72, middle=True)
        y += 79
    # a picture of one detour, seen from above
    s.rect(780, 126, 444, 546, fill=WHITE, line=LINE, radius=12)
    s.text(780, 140, 444, "One detour, seen from above", 18, NAVY, bold=True, align="center")
    cx = 920
    s.line(cx, 614, cx, 192, GREY, 2, dash=True)
    s.text(792, 224, 116, "planned\nroute", 14, GREY, align="right")
    s.rect(874, 368, 92, 66, fill="#c9a57b", line="#8a6d4b", radius=6)
    s.text(874, 368, 92, "object", 15, INK, bold=True, align="center", height=66, middle=True)
    path = [(cx, 614), (cx, 492), (1070, 492), (1070, 292), (cx, 292), (cx, 200)]
    for number, (a, b) in enumerate(zip(path, path[1:])):
        s.line(a[0], a[1], b[0], b[1], TEAL, 5, arrow=number == len(path) - 2)
    s.oval(cx - 17, 606, 34, 34, fill=GREEN)
    s.text(944, 612, 120, "AURA", 15, GREEN, bold=True)
    s.text(936, 500, 130, "stop, look,\nstep aside", 14, TEAL, bold=True, align="center")
    s.text(1084, 372, 130, "drive past,\nchecking\nbeside", 14, TEAL, bold=True)
    s.text(936, 260, 130, "come back", 14, TEAL, bold=True, align="center")
    return s


def safety_slide():
    s = standard("Safety", "A robot near patients must stop whenever it is unsure")
    cards = [("Starts stopped", "Nothing moves until a valid code is scanned, or staff hold the screen for 3 seconds."),
             ("Tap to stop", "Touching the screen during a run ends it at once."),
             ("No reading, no motion", "A missing, invalid, slow or timed-out distance reading ends the run."),
             ("Blocked wheels", "If the wheels make no progress for 3 seconds, the run stops."),
             ("Time limit", "Each leg of a route is limited to 300 seconds."),
             ("Short steps", "Wheels only get about 2.3 cm of travel at a time, so they stop if commands stop."),
             ("Halt on exit", "A separate script stops the motors whenever the service exits, for any reason."),
             ("Battery check", "No new run starts if the battery is below 7.2 V.")]
    for i, (head, body) in enumerate(cards):
        x, y = 56 + (i % 2) * 596, 130 + (i // 2) * 126
        s.card(x, y, 572, 110, head, body, RED if i < 4 else TEAL, size=16, title_size=19)
    s.text(56, 640, 1168, "A stopped run stays stopped: clearing the way does not restart it. A new check-in or a staff start is needed.",
           17, NAVY, bold=True, align="center")
    return s


def results_slide(sim):
    s = standard("Testing and results", "Software tests and simulation first, then the real floor")
    s.rect(56, 126, 572, 40, fill=BLUE, radius=8)
    s.text(56, 126, 572, "IN SOFTWARE (no robot)", 17, WHITE, bold=True, align="center", height=40, middle=True)
    big = [("99 / 99", "automated tests pass: sensors, stopping rules, codes, routes and service"),
           (f"{sim['one_ok']} / {sim['one']}", f"simulated round trips with one random object finished with no contact{sim['one_note']}"),
           (f"{sim['two_ok']} / {sim['two']}", f"with two random objects{sim['two_note']}")]
    for i, (number, body) in enumerate(big):
        y = 180 + i * 122
        s.rect(56, y, 572, 108, fill=TINT[BLUE], radius=10)
        s.text(72, y, 230, number, 40, BLUE, bold=True, height=108, middle=True)
        s.text(312, y, 300, body, 15, INK, height=108, middle=True)
    s.rect(652, 126, 572, 40, fill=GREEN, radius=8)
    s.text(652, 126, 572, "ON THE REAL ROBOT", 17, WHITE, bold=True, align="center", height=40, middle=True)
    real = [("1.5°", "bench turns: wheels and motion sensor agreed this closely"),
            ("20.3 cm", "wheel reading on a short drive; the distance sensor read 22.1 cm"),
            ("A and B", "both routes driven to the room and back home on the floor")]
    for i, (number, body) in enumerate(real):
        y = 180 + i * 122
        s.rect(652, y, 572, 108, fill=TINT[GREEN], radius=10)
        s.text(668, y, 230, number, 40, GREEN, bold=True, height=108, middle=True)
        s.text(908, y, 300, body, 15, INK, height=108, middle=True)
    s.rect(56, 560, 1168, 104, fill=PALE, radius=10)
    s.text(76, 570, 1128, "Reading these numbers", 16, NAVY, bold=True)
    s.text(76, 596, 1128, "A simulator checks the decision logic, not real floors, lighting or odd shapes. On the floor we have "
                          "not yet measured a success rate over many runs, or how far from the start a trip ends.",
           15, INK, height=62)
    return s


def challenges_slide():
    s = standard("Challenges and what we changed", "Most of the learning came from the difference between simulation and the real floor")
    s.table(56, 130, [580, 588], [
        ["What went wrong", "What we changed"],
        ["Navigating by a floor map drifted on the real floor, and the robot kept going straight.",
         "Fixed routes made of legs and corners, with heading held by the motion sensor."],
        ["An object in the way left the robot waiting instead of moving round it.",
         "Wait 2 seconds only, then look both ways and go round."],
        ["A fixed side-step was too small for a wide suitcase, and the robot hit it.",
         "Step out until the way is really open, and keep checking beside while passing."],
        ["The thin sensor beam missed objects that were off centre.",
         "Stop every 20 cm and sweep the sensor left and right."],
        ["Distances guessed from the camera created objects that were not there.",
         "The camera only reads codes and finds people; distance comes from the laser sensor."],
        ["A compass is unreliable right next to electric motors.",
         "Use the motion sensor without its compass."],
        ["The speaker browned out at full volume.",
         "Run it at 50% and process the voice to sound louder."]], size=17, pad=13, bold_first=False)
    return s


def future_slide():
    s = standard("Limits and future work", "What AURA cannot do yet, and where we would take it next")
    s.text(56, 132, 560, "Limits today", 22, RED, bold=True)
    s.bullets(56, 176, 560, [
        "One narrow laser sensor can miss black, clear, very low or thin things.",
        "It cannot see behind itself when it backs up.",
        "Routes are fixed to this course, and small errors build up with distance.",
        "The camera recognises people and QR codes, not other objects.",
        "The Raspberry Pi 3B runs hot under load and slows down."], size=18, gap=16, color=RED)
    s.text(664, 132, 560, "Future work", 22, TEAL, bold=True)
    s.bullets(664, 176, 560, [
        "Add the LiDAR for a wider, more reliable view of obstacles.",
        "Place printed markers (AprilTags) to correct drift and confirm each room.",
        "Staff dashboard with arrival and help records.",
        "Routine rounds and carrying small items between rooms.",
        "Vital-sign check-in, only with a privacy and safety review."], size=18, gap=16)
    s.rect(56, 548, 1168, 112, fill=NAVY, radius=12)
    s.text(84, 548, 1112, "AURA checks a patient in, leads the way, goes round what is in front of it, asks for help when it "
                          "cannot, and comes back ready for the next person.", 22, WHITE, bold=True, align="center",
           height=112, middle=True)
    return s


def thanks_slide():
    s = Slide()
    s.rect(0, 0, W, H, fill=NAVY)
    s.rect(595, 190, 90, 6, fill="#35c2c1")
    s.text(0, 216, W, "Thank you", 72, WHITE, bold=True, align="center")
    s.text(0, 320, W, "Questions?", 34, "#9fe3e2", bold=True, align="center")
    s.text(0, 430, W, "Team 9  ·  Team AURA", 20, WHITE, bold=True, align="center")
    s.text(0, 468, W, "Md Raiyan Haque  ·  Adnan Sakib  ·  Harry Ahsan  ·  Jagruthi Vadlamudi  ·  Ritesh Dumpala",
           18, "#e6eef5", align="center")
    return s


# Simulator runs of the final navigation code (round trips, random objects on the routes).
SIM = {"one_ok": 300, "one": 300, "one_note": "", "two_ok": 94, "two": 100,
       "two_note": " finished cleanly; 3 asked for help and 3 touched an object"}


def videos():
    one = video_slide(1, "Demo 1: Home to room A and back", "The full visit for one patient, start to finish", [
        ("Check-in", "Tap the screen and show Alex’s code (room A)."),
        ("Welcome", "“Hello Alex, welcome. You are checked in…”"),
        ("Drive to A", "110 cm, left, 65 cm, left, 25 cm."),
        ("Arrival", "“We have arrived, Alex. Please take a seat.” It waits about 10 seconds."),
        ("Home", "It reverses the route and ends facing the way it started.")],
        "Encoders measure each leg, the motion sensor holds the heading, and the screen shows the distance "
        "ahead, the speed and how far is left.")
    two = video_slide(2, "Demo 2: Detecting and avoiding an object", "An object is put in the robot’s way while it drives", [
        ("Detect", "It stops short of the object."),
        ("Wait", "Two seconds, in case the object moves."),
        ("Check sides", "It turns right and left to measure the free space."),
        ("Go round", "It takes the roomier side and drives past."),
        ("Rejoin", "It comes back to the route and carries on to the room.")],
        "The distance sensor finds the object and the free side. The camera only recognises people, who are "
        "asked “Excuse me please. May I get through?”")
    three = video_slide(3, "Demo 3: Boxed in, asking for help", "The robot is shut in on all sides", [
        ("Boxed in", "Objects close off the front and both sides."),
        ("Tries", "It looks right and left and finds no way through."),
        ("Tries again", "It keeps re-checking in case the way opens."),
        ("Asks for help", "“I am sorry, I cannot get through. Please ask a member of staff for help.”"),
        ("Stops", "The screen shows STOPPED and the run is over.")],
        "A deliberate fail-safe: after about 45 seconds with no way past, AURA ends the run instead of pushing "
        "through. Only a new check-in or staff start moves it again.")
    four = video_slide(4, "Demo 4: Recap, both rooms and home", "A two-stop patient: greeting, room A, room B, home", [
        ("Greeting", "“Hello, and welcome. I am AURA…”"),
        ("Check-in", "Raiyan’s code: room A, then room B."),
        ("Room A", "“We have arrived at point A.” Tap the screen to continue."),
        ("Room B", "“We have arrived, Raiyan. Please take a seat.”"),
        ("Home", "“I am back, and ready to help the next patient.”")],
        "One scan gives both destinations. The mission logic visits them in order, waits for a tap at A, and "
        "returns home after B.")
    return [one, two, three, four]


def deck():
    return ([title_slide(), problem_slide(), journey_slide(), hardware_slide(), software_slide(), track_slide(),
             route_slide(), motion_slide(), avoidance_slide()] + videos()
            + [safety_slide(), results_slide(SIM), challenges_slide(), future_slide(), thanks_slide()])


NOTITLE = {0, 17}


def numbered(slides):
    for number, slide in enumerate(slides, 1):
        if number - 1 not in NOTITLE:
            slide.text(1150, 690, 74, str(number), 13, GREY, align="right")
    return slides


# ============================================================ PDF
def write_pdf(slides, path):
    K = 0.75
    page = canvas.Canvas(str(path), pagesize=(W * K, H * K))
    page.setTitle("AURA: hospital patient-escort robot (Team 9)")
    page.setAuthor("Team AURA")

    def Y(y):
        return (H - y) * K

    def paint(fill, line, weight, dash):
        if fill:
            page.setFillColor(HexColor(fill))
        if line:
            page.setStrokeColor(HexColor(line))
            page.setLineWidth(weight * K)
            page.setDash([8 * K, 6 * K] if dash else [])
        return {"fill": 1 if fill else 0, "stroke": 1 if line else 0}

    for slide in slides:
        page.setFillColor(HexColor(WHITE))
        page.rect(0, 0, W * K, H * K, fill=1, stroke=0)
        for item in slide.items:
            kind = item[0]
            if kind == "rect":
                _, x, y, w, h, fill, line, radius, dash, weight = item
                how = paint(fill, line, weight, dash)
                if radius:
                    page.roundRect(x * K, Y(y + h), w * K, h * K, radius * K, **how)
                else:
                    page.rect(x * K, Y(y + h), w * K, h * K, **how)
            elif kind == "oval":
                _, x, y, w, h, fill, line, weight = item
                page.ellipse(x * K, Y(y + h), (x + w) * K, Y(y), **paint(fill, line, weight, False))
            elif kind == "play":
                _, x, y, w, h, color = item
                page.setFillColor(HexColor(color))
                shape = page.beginPath()
                shape.moveTo(x * K, Y(y))
                shape.lineTo((x + w) * K, Y(y + h / 2))
                shape.lineTo(x * K, Y(y + h))
                shape.close()
                page.drawPath(shape, fill=1, stroke=0)
            elif kind == "line":
                _, x1, y1, x2, y2, color, weight, arrow, dash = item
                paint(None, color, weight, dash)
                length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
                ux, uy = (x2 - x1) / length, (y2 - y1) / length
                head = 5 + weight * 2
                ex, ey = (x2 - ux * head * 0.8, y2 - uy * head * 0.8) if arrow else (x2, y2)
                page.line(x1 * K, Y(y1), ex * K, Y(ey))
                if arrow:
                    page.setFillColor(HexColor(color))
                    shape = page.beginPath()
                    shape.moveTo(x2 * K, Y(y2))
                    for side in (1, -1):
                        shape.lineTo((x2 - ux * head - uy * side * head * 0.55) * K,
                                     Y(y2 - uy * head + ux * side * head * 0.55))
                    shape.close()
                    page.drawPath(shape, fill=1, stroke=0)
            elif kind == "image":
                _, x, y, w, h, source = item
                page.drawImage(ImageReader(source), x * K, Y(y + h), w * K, h * K, mask="auto")
            elif kind == "text":
                _, x, y, w, lines, size, color, bold, italic, align, step = item
                page.setFillColor(HexColor(color))
                page.setFont(STYLES[bold, italic], size * K)
                for i, line in enumerate(lines):
                    base = y + i * step + (step - size) / 2 + size * 0.82
                    if align == "center":
                        page.drawCentredString((x + w / 2) * K, Y(base), line)
                    elif align == "right":
                        page.drawRightString((x + w) * K, Y(base), line)
                    else:
                        page.drawString(x * K, Y(base), line)
        page.showPage()
    page.save()


# ============================================================ PowerPoint
def rgb(color):
    return RGBColor.from_string(color[1:].upper())


def emu(v):
    return Emu(int(round(v * 9525)))


def write_pptx(slides, path):
    show = Presentation()
    show.slide_width, show.slide_height = emu(W), emu(H)
    show.core_properties.title = "AURA: hospital patient-escort robot (Team 9)"
    show.core_properties.author = "Team AURA"

    def style(shape, fill, line, weight, dash):
        shape.shadow.inherit = False
        if fill:
            shape.fill.solid()
            shape.fill.fore_color.rgb = rgb(fill)
        else:
            shape.fill.background()
        if line:
            shape.line.color.rgb = rgb(line)
            shape.line.width = emu(weight)
            if dash:
                shape.line.dash_style = MSO_LINE.DASH
        else:
            shape.line.fill.background()

    for slide in slides:
        page = show.slides.add_slide(show.slide_layouts[6])
        for item in slide.items:
            kind = item[0]
            if kind == "rect":
                _, x, y, w, h, fill, line, radius, dash, weight = item
                shape = page.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
                                              emu(x), emu(y), emu(w), emu(h))
                if radius:
                    shape.adjustments[0] = min(0.5, radius / min(w, h))
                style(shape, fill, line, weight, dash)
            elif kind == "oval":
                _, x, y, w, h, fill, line, weight = item
                style(page.shapes.add_shape(MSO_SHAPE.OVAL, emu(x), emu(y), emu(w), emu(h)),
                      fill, line, weight, False)
            elif kind == "play":
                _, x, y, w, h, color = item
                # a triangle pointing right: an upright one, turned a quarter
                shape = page.shapes.add_shape(MSO_SHAPE.ISOSCELES_TRIANGLE, emu(x + (w - h) / 2),
                                              emu(y + (h - w) / 2), emu(h), emu(w))
                shape.rotation = 90
                style(shape, color, None, 0, False)
            elif kind == "line":
                _, x1, y1, x2, y2, color, weight, arrow, dash = item
                shape = page.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, emu(x1), emu(y1), emu(x2), emu(y2))
                shape.shadow.inherit = False
                shape.line.color.rgb = rgb(color)
                shape.line.width = emu(weight)
                if dash:
                    shape.line.dash_style = MSO_LINE.DASH
                if arrow:
                    outline = shape.line._get_or_add_ln()
                    tip = outline.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"})
                    outline.append(tip)
            elif kind == "image":
                _, x, y, w, h, source = item
                page.shapes.add_picture(source, emu(x), emu(y), emu(w), emu(h))
            elif kind == "text":
                _, x, y, w, lines, size, color, bold, italic, align, step = item
                slack = 24                      # room for tiny font differences, so nothing rewraps
                left = x - {"left": 0, "center": slack / 2, "right": slack}[align]
                left, wide = max(0, left), min(w + slack, W - max(0, left))
                box = page.shapes.add_textbox(emu(left), emu(y), emu(wide), emu(step * len(lines)))
                frame = box.text_frame
                frame.word_wrap = False
                frame.auto_size = None
                frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
                frame.vertical_anchor = MSO_ANCHOR.TOP
                for i, line in enumerate(lines):
                    paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
                    paragraph.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER,
                                           "right": PP_ALIGN.RIGHT}[align]
                    paragraph.line_spacing = Pt(step * 0.75)
                    run = paragraph.add_run()
                    run.text = line
                    font = run.font
                    font.name, font.size = "Arial", Pt(size * 0.75)
                    font.bold, font.italic = bold, italic
                    font.color.rgb = rgb(color)
    show.save(str(path))


def main():
    if not SIM["one"]:
        raise SystemExit("fill in SIM with the simulator results first")
    OUT.mkdir(parents=True, exist_ok=True)
    slides = numbered(deck())
    write_pdf(slides, OUT / "AURA_Presentation.pdf")
    write_pptx(slides, OUT / "AURA_Presentation.pptx")
    print(f"wrote {len(slides)} slides to {OUT}")


if __name__ == "__main__":
    main()
