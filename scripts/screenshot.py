#!/usr/bin/env python3
"""Turn a raw 240x320 RGB565 screen dump into a PNG:  screenshot.py shot.raw shot.png"""
import struct
import sys
import zlib

W, H = 240, 320
raw = open(sys.argv[1], "rb").read()
assert len(raw) == W * H * 2, "incomplete screenshot"
# The corner is always the dark background; pick the byte order that makes it dark.
little, big = struct.unpack("<H", raw[:2])[0], struct.unpack(">H", raw[:2])[0]
brightness = lambda p: (p >> 11) * 2 + ((p >> 5) & 63) + (p & 31) * 2
order = "<" if brightness(little) < brightness(big) else ">"
pixels = struct.unpack(f"{order}{W * H}H", raw)
rows = bytearray()
for y in range(H):
    rows.append(0)
    for p in pixels[y * W:(y + 1) * W]:
        r, g, b = p >> 11, (p >> 5) & 63, p & 31
        rows += bytes(((r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)))


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


open(sys.argv[2], "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
                              + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))
