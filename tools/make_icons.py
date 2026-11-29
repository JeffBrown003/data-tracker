"""Draw the app icons (PNG) with the standard library only: python tools/make_icons.py"""
import struct
import zlib
from pathlib import Path

BG, FG, ACC = (27, 100, 190), (255, 255, 255), (130, 200, 255)


def png(path, size, pad_frac, rounded):
    s = size
    px = [[None] * s for _ in range(s)]
    r = s * 0.22 if rounded else 0
    for y in range(s):
        for x in range(s):
            inside = True
            if r:
                cx = min(max(x, r), s - 1 - r); cy = min(max(y, r), s - 1 - r)
                inside = (x - cx) ** 2 + (y - cy) ** 2 <= r * r
            px[y][x] = BG if inside else (0, 0, 0, 0)
    pad = s * pad_frac
    w = s - 2 * pad
    # bars
    bars = [0.35, 0.55, 0.45, 0.75]
    bw = w / (len(bars) * 1.6)
    for i, h in enumerate(bars):
        x0 = pad + i * bw * 1.6 + bw * 0.3
        y0 = pad + w * (1 - h)
        for y in range(int(y0), int(pad + w)):
            for x in range(int(x0), int(x0 + bw)):
                px[y][x] = ACC
    # rising line
    pts = [(pad, pad + w * 0.72), (pad + w * 0.35, pad + w * 0.5), (pad + w * 0.6, pad + w * 0.6), (pad + w, pad + w * 0.12)]
    t = max(2, s * 0.045)
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        n = int(max(abs(x2 - x1), abs(y2 - y1)) * 2)
        for k in range(n + 1):
            cx, cy = x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n
            for y in range(int(cy - t), int(cy + t) + 1):
                for x in range(int(cx - t), int(cx + t) + 1):
                    if 0 <= x < s and 0 <= y < s and (x - cx) ** 2 + (y - cy) ** 2 <= t * t:
                        px[y][x] = FG
    raw = b"".join(b"\0" + b"".join(bytes(p if len(p) == 4 else (*p, 255)) for p in row) for row in px)
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", s, s, 8, 6, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "icons"
    png(out / "icon-192.png", 192, 0.2, True)
    png(out / "icon-512.png", 512, 0.2, True)
    png(out / "maskable-512.png", 512, 0.28, False)
