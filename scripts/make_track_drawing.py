"""Draw the demo floor layout for the presentation: python3 scripts/make_track_drawing.py

Approximate, traced from measured photos of the track. Turned so that the robot's start
direction points up, the same way round as the route map.
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon

HEIGHT = 900    # of the tracing before it is turned


def turn(x, y):
    """Quarter turn clockwise (screen coordinates), so the start direction points up."""
    return HEIGHT - y, x


FLOOR = [(260, 120), (1072, 120), (1412, 284), (1320, 788), (996, 708), (968, 320), (336, 304),
         (320, 424), (784, 356), (740, 528), (312, 596), (292, 716), (556, 708), (592, 896), (180, 832)]
PATH_A = [(540, 480), (290, 530), (250, 630), (250, 760), (280, 780), (400, 800)]
PATH_B = [(540, 480), (310, 510), (280, 430), (300, 260), (410, 220), (1000, 240), (1140, 390), (1188, 500)]
# (text, x, y) in the tracing: the things that form the walls
LABELS = [("Mattress", 660, 80), ("Bags", 1330, 150), ("Door and blinds", 1420, 660),
          ("White table", 880, 448), ("Toilet-\npaper\npack", 712, 330), ("Gym bag", 730, 640),
          ("Suitcase", 530, 668), ("Bin", 650, 810), ("Shoe boxes", 330, 950),
          ("Monitor box", 115, 180), ("Water bottles", 100, 560)]

figure, axis = plt.subplots(figsize=(7.6, 10.0), dpi=200)
axis.add_patch(Polygon([turn(*p) for p in FLOOR], closed=True, facecolor="#f3e6d3",
                       edgecolor="#8a6d4b", linewidth=2.2))
for path, colour, name in ((PATH_A, "#1f77b4", "Route to A"), (PATH_B, "#d62728", "Route to B")):
    xs, ys = zip(*[turn(*p) for p in path])
    axis.plot(xs, ys, color=colour, linewidth=4.5, label=name, solid_capstyle="round", zorder=3)
for text, x, y in LABELS:
    axis.text(*turn(x, y), text, ha="center", va="center", fontsize=16.5, color="#33291c", zorder=5,
              bbox={"boxstyle": "round,pad=0.25", "facecolor": "white", "edgecolor": "#c9b697"})
for x, y, colour, name, marker in ((540, 480, "#2ca02c", "HOME", "s"), (400, 800, "#1f77b4", "A", "o"),
                                   (1188, 500, "#d62728", "B", "o")):
    px, py = turn(x, y)
    axis.plot(px, py, marker, markersize=19, color=colour, markeredgecolor="black", zorder=4)
    below = name == "HOME"
    axis.annotate(name, (px, py), textcoords="offset points", xytext=(0, -24) if below else (17, -2),
                  ha="center" if below else "left", va="center", fontsize=21, fontweight="bold", zorder=6)
start = turn(540, 480)
axis.annotate("", xy=(start[0], start[1] - 105), xytext=(start[0], start[1] - 20),
              arrowprops={"arrowstyle": "-|>", "color": "black", "linewidth": 2.2,
                          "mutation_scale": 20}, zorder=6)
# 50 cm scale bar
x0, y0 = -150, 1090
axis.plot([x0, x0 + 200], [y0, y0], color="black", linewidth=3)
for x in (x0, x0 + 200):
    axis.plot([x, x], [y0 - 14, y0 + 14], color="black", linewidth=2)
axis.text(x0 + 100, y0 - 32, "about 50 cm", ha="center", va="center", fontsize=16)
axis.set_xlim(-180, 850)
axis.set_ylim(1470, 30)
axis.set_aspect("equal")
axis.axis("off")
axis.legend(loc="upper left", bbox_to_anchor=(-172, 1150), bbox_transform=axis.transData,
            fontsize=15.5, frameon=True, borderaxespad=0)
out = Path(__file__).resolve().parent.parent / "docs" / "presentation" / "images" / "track_layout.png"
figure.savefig(out, bbox_inches="tight", pad_inches=0.08, facecolor="white")
print("wrote", out)
