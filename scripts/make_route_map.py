"""Draw the fixed routes: python3 scripts/make_route_map.py  ->  docs/route_map.png and .svg

The first straights and room A come from aura/track.json. Room B's last three lengths are the
ones the robot measured on its first trip (~/aura_route.json on the Pi, 2026-12-14).
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
MEASURED_B = [89.4, 219.7, 47.2]
TURNS = {"left": -1, "right": 1}
HEADINGS = [(0, 1), (1, 0), (0, -1), (-1, 0)]       # (right, forward): ahead, right, back, left
COLOURS = {"A": "#1f77b4", "B": "#d62728"}


def points(legs, measured=()):
    measured, at, heading, found = list(measured), (0.0, 0.0), 0, [(0.0, 0.0)]
    for leg in legs:
        if leg[0] != "forward":
            heading = (heading + TURNS[leg[0]]) % 4
            continue
        cm = leg[1] if leg[1] is not None else measured.pop(0)
        at = (at[0] + HEADINGS[heading][0] * cm, at[1] + HEADINGS[heading][1] * cm)
        found.append(at)
    return found


rooms = json.loads((ROOT / "aura" / "track.json").read_text())["rooms"]
routes = {"A": points(rooms["A"]["legs"]), "B": points(rooms["B"]["legs"], MEASURED_B)}

def draw(slide):
    """slide=True: square, larger text and no title, for the presentation."""
    big = 1.35 if slide else 1.0
    figure, axes = plt.subplots(figsize=(8, 8.6) if slide else (10, 9))
    for name, path in routes.items():
        shift = 1.8 if name == "B" else -1.8             # keep the shared first straight visible
        axes.plot([x + shift for x, _ in path], [y for _, y in path], color=COLOURS[name], lw=4,
                  label=f"Route to {name}", solid_capstyle="round")
        for start, end in zip(path, path[1:]):
            cm = abs(end[0] - start[0]) + abs(end[1] - start[1])
            middle = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
            if name == "B" and start == (0.0, 0.0):
                continue                                 # already labelled on route A
            along = ((end[0] - start[0]) / cm, (end[1] - start[1]) / cm)
            part = 0.75 if cm >= 60 else 0.08          # clear of the label on short legs
            tail = (start[0] + (end[0] - start[0]) * part + shift, start[1] + (end[1] - start[1]) * part)
            axes.annotate("", xy=(tail[0] + along[0] * 3, tail[1] + along[1] * 3), xytext=tail, zorder=4,
                          arrowprops=dict(arrowstyle="-|>", color="black", lw=1.5, mutation_scale=20))
            axes.text(*middle, f"{cm:.0f} cm", fontsize=10 * big, ha="center", va="center",
                      bbox=dict(boxstyle="round", fc="white", ec=COLOURS[name]))

    def place(at, text, marker, colour, offset):
        axes.plot(*at, marker, ms=18, color=colour, mec="black", zorder=5)
        axes.annotate(text, at, xytext=offset, textcoords="offset points", fontsize=12 * big,
                      fontweight="bold", ha="center", zorder=6)

    place((0, 0), "HOME (start)\nfacing up", "s", "#2ca02c", (0, -48 if slide else -40))
    place(routes["A"][-1], "A", "o", COLOURS["A"], (-22, -5))
    place(routes["B"][-1], "B", "o", COLOURS["B"], (-22, -5))
    for text, at in (("water bottles", routes["A"][1]), ("PAYNTR shoe box", routes["A"][2])):
        axes.annotate(text, at, xytext=(0, 14), textcoords="offset points", fontsize=10 * big, ha="center")

    axes.set_aspect("equal")
    axes.margins(0.18)
    if slide:
        axes.set_xlim(-108, 118)                        # keep the left-hand labels inside
    axes.set_xlabel("cm to the right of the start direction", fontsize=10 * big)
    axes.set_ylabel("cm ahead of the start", fontsize=10 * big)
    axes.tick_params(labelsize=10 * big)
    axes.grid(alpha=0.3)
    axes.legend(loc="lower left", fontsize=11 * big)
    if slide:
        figure.tight_layout()
        out = ROOT / "docs" / "presentation" / "images" / "route_map.png"
        figure.savefig(out, dpi=200, bbox_inches="tight", pad_inches=0.05)
    else:
        axes.set_title("AURA fixed routes (seen from above)", fontsize=15, fontweight="bold")
        figure.text(0.5, 0.01, "Route lengths in cm. Walls are not drawn.", ha="center", fontsize=9)
        figure.tight_layout(rect=(0, 0.025, 1, 1))
        for kind in ("png", "svg"):
            figure.savefig(ROOT / "docs" / f"route_map.{kind}", dpi=160)
    plt.close(figure)


draw(slide=False)
draw(slide=True)
print(routes)
