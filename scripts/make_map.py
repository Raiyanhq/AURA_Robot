#!/usr/bin/env python3
"""Draw the track and its routes:  python3 scripts/make_map.py  ->  docs/track_map.svg"""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aura.track import Track

t = Track.load()
S, X0, Y0 = 4.0, 260, 90                        # pixels per cm, and where (0, 0) lands
px = lambda p: (X0 + p[0] * S, Y0 + 30 + p[1] * S)
W, H = 1600, 1080


def text(x, y, words, size=20, anchor="middle", weight=400, colour="#1f2933"):
    return (f'<text x="{x:.0f}" y="{y:.0f}" font-family="Helvetica" font-size="{size}" text-anchor="{anchor}" '
            f'font-weight="{weight}" fill="{colour}">{words}</text>')


out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
       f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
       text(W / 2, 40, "AURA track (seen from above, same way round as your first photo)", 28, weight=700),
       '<polygon points="' + " ".join("%.0f,%.0f" % px(p) for p in t.floor)
       + '" fill="#f1e3cc" stroke="#52606d" stroke-width="5" stroke-linejoin="round"/>']

for name, colour in (("A", "#d9480f"), ("B", "#1864ab")):
    path = t.route(t.start, t.rooms[name])
    out.append('<polyline points="' + " ".join("%.0f,%.0f" % px(p) for p in path)
               + f'" fill="none" stroke="{colour}" stroke-width="6" stroke-dasharray="14 9"/>')

for words, at in (("MATTRESS", (100, -7)), ("BAGS", (262, 10)), ("DOOR WITH BLINDS", (305, 130)),
                  ("WHITE TABLE", (155, 82)), ("TOILET PAPER PACK", (70, 58)), ("GYM BAG", (140, 122)),
                  ("SUITCASE", (48, 135)), ("BIN", (96, 172)), ("SHOE BOXES", (35, 204)),
                  ("AOC BOX, WATER", (-42, 80))):
    out.append(text(*px(at), words, 17, colour="#616e7c"))

# the narrow places: perpendicular widths, worked out from the outline
def pinch(a, b, label, dx=0, dy=0):
    (x1, y1), (x2, y2) = px(a), px(b)
    out.append(f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="#c92a2a" stroke-width="3"/>')
    cx, cy = (x1 + x2) / 2 + dx, (y1 + y2) / 2 + dy
    out.append(f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="17" fill="#c92a2a"/>')
    out.append(text(cx, cy + 7, label, 20, weight=700, colour="#ffffff"))
    return math.hypot(a[0] - b[0], a[1] - b[1])


widths = {"1": pinch((105, 0), (105, 47.5), "1"),
          "2": pinch((-8.6, 76), (15, 76), "2", dy=-20),
          "3": pinch((-13.4, 119), (13, 119), "3", dy=-20),
          "4": pinch((100, 63.6), (100, 105.2), "4"),
          "5": pinch((55, 147.5), (55, 190), "5")}

sx, sy = px(t.start)
out.append(f'<circle cx="{sx:.0f}" cy="{sy:.0f}" r="30" fill="#2b8a3e"/>')
out.append(f'<polygon points="{sx + 26:.0f},{sy - 13:.0f} {sx + 52:.0f},{sy:.0f} {sx + 26:.0f},{sy + 13:.0f}" fill="#2b8a3e"/>')
out.append(text(sx, sy + 7, "START", 17, weight=700, colour="#ffffff"))
for name, colour in (("A", "#d9480f"), ("B", "#1864ab")):
    rx, ry = px(t.rooms[name])
    out.append(f'<circle cx="{rx:.0f}" cy="{ry:.0f}" r="30" fill="{colour}"/>')
    out.append(text(rx, ry + 9, name, 28, weight=700, colour="#ffffff"))
    out.append(text(rx, ry + 52, f"Room {name}: {t.names[name]}", 19, weight=700, colour=colour))

y = 1000
out.append(text(60, y, "Red numbers, my estimates of the narrowest widths:", 21, "start", 700))
out.append(text(60, y + 34, "     ".join(f"{k} = {v:.0f} cm" for k, v in widths.items()), 21, "start"))
bar = px((230, 188))
out.append(f'<line x1="{bar[0]}" y1="{bar[1]}" x2="{bar[0] + 50 * S}" y2="{bar[1]}" stroke="#1f2933" stroke-width="4"/>')
out.append(text(bar[0] + 25 * S, bar[1] + 26, "50 cm", 18))
out.append("</svg>")
(ROOT / "docs" / "track_map.svg").write_text("\n".join(out))
for name in "AB":
    path = t.route(t.start, t.rooms[name])
    length = sum(math.dist(a, b) for a, b in zip(path, path[1:]))
    print(name, f"{length:.0f} cm", "tightest", f"{min(t.line_clearance(a, b) for a, b in zip(path, path[1:])):.1f}",
          [tuple(round(c) for c in p) for p in path])
print(widths)
