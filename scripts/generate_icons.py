#!/usr/bin/env python3
"""Generate crisp Android PWA PNG icons (192x192, 512x512, maskable 512x512) using pure stdlib."""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent.parent / "site" / "icons"


def write_png(path: Path, width: int, height: int, rgba_rows: list[bytes]) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)

    raw = b"".join(b"\x00" + row for row in rgba_rows)
    ihdr = struct.pack("!IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, level=6))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(png)


def rounded_rect_sdf(px: float, py: float, cx: float, cy: float, hw: float, hh: float, r: float) -> float:
    dx = abs(px - cx) - hw + r
    dy = abs(py - cy) - hh + r
    outside = math.hypot(max(dx, 0.0), max(dy, 0.0))
    inside = min(max(dx, dy), 0.0)
    return outside + inside - r


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * max(0.0, min(1.0, t))


def render_icon(size: int, maskable: bool = False) -> list[bytes]:
    rows: list[bytes] = []
    # 4-quadrant workbench emblem
    pad = 0.24 if maskable else 0.16
    gap = 0.045
    cell = (1.0 - 2 * pad - gap) / 2.0
    radius = cell * 0.28

    # Quadrant centers (normalized 0..1)
    q1 = (pad + cell / 2, pad + cell / 2)
    q2 = (pad + cell + gap + cell / 2, pad + cell / 2)
    q3 = (pad + cell / 2, pad + cell + gap + cell / 2)
    q4 = (pad + cell + gap + cell / 2, pad + cell + gap + cell / 2)

    # Colors: News (cyan-blue), Twitter (indigo-violet), Slot3 & Slot4 (translucent slate)
    quads = [
        (q1, (56, 189, 248), (14, 165, 233), True),   # Top-left: News
        (q2, (129, 140, 248), (99, 102, 241), True),  # Top-right: Twitter
        (q3, (51, 65, 85), (30, 41, 59), False),      # Bottom-left: Reserved 3
        (q4, (51, 65, 85), (30, 41, 59), False),      # Bottom-right: Reserved 4
    ]

    bg_radius = 0.0 if maskable else 0.22
    aa = 1.5 / size

    for y in range(size):
        ny = (y + 0.5) / size
        row = bytearray(size * 4)
        for x in range(size):
            nx = (x + 0.5) / size
            # Subtle diagonal navy/obsidian background gradient
            gt = (nx * 0.4 + ny * 0.6)
            br = lerp(11, 20, gt)
            bg = lerp(17, 29, gt)
            bb = lerp(32, 52, gt)
            ba = 255.0

            if not maskable:
                bg_d = rounded_rect_sdf(nx, ny, 0.5, 0.5, 0.49, 0.49, bg_radius)
                if bg_d > aa:
                    ba = 0.0
                elif bg_d > -aa:
                    ba = 255.0 * (0.5 - bg_d / (2 * aa))

            r, g, b = br, bg, bb

            if ba > 0:
                for (qx, qy), c_top, c_bot, active in quads:
                    d = rounded_rect_sdf(nx, ny, qx, qy, cell / 2, cell / 2, radius)
                    if d < aa:
                        alpha = 1.0 if d < -aa else (0.5 - d / (2 * aa))
                        lt = max(0.0, min(1.0, (ny - (qy - cell / 2)) / cell))
                        cr = lerp(c_top[0], c_bot[0], lt)
                        cg = lerp(c_top[1], c_bot[1], lt)
                        cb = lerp(c_top[2], c_bot[2], lt)

                        if not active:
                            # Draw subtle dashed-look inner cutout for reserved slots
                            inner_d = rounded_rect_sdf(nx, ny, qx, qy, cell / 2 - 0.022, cell / 2 - 0.022, max(radius - 0.018, 0.01))
                            if inner_d < 0:
                                cr = lerp(br, cr, 0.35)
                                cg = lerp(bg, cg, 0.35)
                                cb = lerp(bb, cb, 0.35)
                        else:
                            # Tiny bright status dot in top-right corner of active tiles
                            dot_dist = math.hypot(nx - (qx + cell * 0.24), ny - (qy - cell * 0.24))
                            if dot_dist < 0.028:
                                cr, cg, cb = 248, 250, 252

                        r = lerp(r, cr, alpha)
                        g = lerp(g, cg, alpha)
                        b = lerp(b, cb, alpha)

            idx = x * 4
            row[idx] = int(max(0, min(255, round(r))))
            row[idx + 1] = int(max(0, min(255, round(g))))
            row[idx + 2] = int(max(0, min(255, round(b))))
            row[idx + 3] = int(max(0, min(255, round(ba))))
        rows.append(bytes(row))
    return rows


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for size, name, maskable in [
        (192, "icon-192.png", False),
        (512, "icon-512.png", False),
        (512, "icon-maskable-512.png", True),
    ]:
        rows = render_icon(size, maskable=maskable)
        write_png(OUT_DIR / name, size, size, rows)
        print(f"[icons] Generated {name} ({size}x{size})")

    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0b1120"/>
      <stop offset="100%" stop-color="#141d34"/>
    </linearGradient>
    <linearGradient id="q1" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="100%" stop-color="#0ea5e9"/>
    </linearGradient>
    <linearGradient id="q2" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#818cf8"/>
      <stop offset="100%" stop-color="#6366f1"/>
    </linearGradient>
  </defs>
  <rect width="128" height="128" rx="28" fill="url(#bg)"/>
  <rect x="20" y="20" width="40" height="40" rx="11" fill="url(#q1)"/>
  <circle cx="50" cy="30" r="3.5" fill="#f8fafc"/>
  <rect x="68" y="20" width="40" height="40" rx="11" fill="url(#q2)"/>
  <circle cx="98" cy="30" r="3.5" fill="#f8fafc"/>
  <rect x="20" y="68" width="40" height="40" rx="11" fill="#1e293b" stroke="#475569" stroke-width="2.5" stroke-dasharray="6 4"/>
  <rect x="68" y="68" width="40" height="40" rx="11" fill="#1e293b" stroke="#475569" stroke-width="2.5" stroke-dasharray="6 4"/>
</svg>
"""
    (OUT_DIR / "favicon.svg").write_text(svg, encoding="utf-8")
    print("[icons] Generated favicon.svg")


if __name__ == "__main__":
    main()
