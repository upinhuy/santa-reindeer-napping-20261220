#!/usr/bin/env python3
"""One Image: Santa's Reindeer Caught Napping on the Job.

A program that draws one wordless, funny Christmas Eve picture with pure
Python 3 standard library only (no PIL, no network): a big reindeer fast
asleep on the job, harness half on, the sleigh waiting, a little alarm
clock ringing unheard beside its hoof. Writes /output/entry.png
(1024x1024, PNG, <= 1 MiB). No text anywhere in the picture.
"""

import math
import os
import random
import struct
import zlib

W = 1024
H = 1024


# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 3)

    def set(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i:i + 3] = bytes(c)

    def blend(self, x, y, c, a):
        """Blend colour c over pixel (x, y) with alpha a (0..1)."""
        if 0 <= x < self.w and 0 <= y < self.h and 0.0 < a <= 1.0:
            i = (y * self.w + x) * 3
            self.px[i] = int(self.px[i] * (1 - a) + c[0] * a)
            self.px[i + 1] = int(self.px[i + 1] * (1 - a) + c[1] * a)
            self.px[i + 2] = int(self.px[i + 2] * (1 - a) + c[2] * a)

    def hline(self, x0, x1, y, c):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(x0))
        x1 = min(self.w - 1, int(x1))
        if x1 < x0:
            return
        row = bytes(c) * (x1 - x0 + 1)
        i = (y * self.w + x0) * 3
        self.px[i:i + len(row)] = row

    def vgrad(self, y0, y1, c0, c1):
        """Vertical gradient between rows y0..y1."""
        y0 = max(0, y0)
        y1 = min(self.h - 1, y1)
        for y in range(y0, y1 + 1):
            t = (y - y0) / max(1, y1 - y0)
            c = tuple(int(c0[k] + (c1[k] - c0[k]) * t) for k in range(3))
            self.hline(0, self.w - 1, y, c)

    def disc(self, cx, cy, r, c, alpha=1.0):
        """Filled disc with a 1px soft edge."""
        r = float(r)
        for y in range(int(cy - r - 1), int(cy + r + 2)):
            dy = y - cy
            if abs(dy) > r + 1:
                continue
            half = math.sqrt(max(0.0, r * r - dy * dy))
            x0 = int(math.ceil(cx - half))
            x1 = int(math.floor(cx + half))
            if alpha >= 1.0:
                self.hline(x0, x1, y, c)
            else:
                for x in range(x0, x1 + 1):
                    self.blend(x, y, c, alpha)
            # soften the rim by one pixel
            for x in (int(cx - half) - 1, int(cx + half) + 1):
                d = math.hypot(x - cx, dy)
                if r < d <= r + 1:
                    self.blend(x, y, c, alpha * (r + 1 - d))

    def ellipse(self, cx, cy, rx, ry, c, alpha=1.0):
        for y in range(int(cy - ry - 1), int(cy + ry + 2)):
            dy = (y - cy) / ry
            if abs(dy) > 1.0:
                continue
            half = rx * math.sqrt(max(0.0, 1.0 - dy * dy))
            x0 = int(math.ceil(cx - half))
            x1 = int(math.floor(cx + half))
            if alpha >= 1.0:
                self.hline(x0, x1, y, c)
            else:
                for x in range(x0, x1 + 1):
                    self.blend(x, y, c, alpha)

    def poly(self, pts, c, alpha=1.0):
        """Filled polygon (scanline)."""
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        for y in range(max(0, int(min(ys))), min(self.h - 1, int(max(ys)) + 1)):
            xs = []
            n = len(pts)
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                if alpha >= 1.0:
                    self.hline(xs[k], xs[k + 1], y, c)
                else:
                    for x in range(int(xs[k]), int(xs[k + 1]) + 1):
                        self.blend(x, y, c, alpha)

    def thick_line(self, x0, y0, x1, y1, w, c, alpha=1.0):
        """A line drawn as a thick rounded segment (polygon + caps)."""
        dx, dy = x1 - x0, y1 - y0
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln * w / 2.0, dx / ln * w / 2.0
        self.poly([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                   (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], c, alpha)
        self.disc(x0, y0, w / 2.0, c, alpha)
        self.disc(x1, y1, w / 2.0, c, alpha)

    def arc(self, cx, cy, r, a0, a1, w, c, alpha=1.0, steps=48):
        pts = []
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        for i in range(len(pts) - 1):
            self.thick_line(pts[i][0], pts[i][1], pts[i + 1][0],
                            pts[i + 1][1], w, c, alpha)

    def radial_glow(self, cx, cy, r, c, peak=0.55):
        """Soft warm glow: alpha falls off with distance."""
        x0 = max(0, int(cx - r))
        x1 = min(self.w - 1, int(cx + r))
        y0 = max(0, int(cy - r))
        y1 = min(self.h - 1, int(cy + r))
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                d = math.hypot(x - cx, y - cy) / r
                if d < 1.0:
                    self.blend(x, y, c, peak * (1.0 - d) * (1.0 - d))


# ---------------------------------------------------------------- palette
SKY_TOP = (13, 24, 58)
SKY_HOR = (52, 82, 128)
SNOW_TOP = (226, 236, 248)
SNOW_BOT = (196, 212, 236)
MOON = (248, 240, 210)
BROWN = (138, 90, 51)
BROWN_DK = (94, 58, 32)
BROWN_LT = (172, 122, 74)
TAN = (196, 152, 104)
CREAM = (238, 220, 190)
RED = (176, 58, 46)
RED_DK = (138, 40, 32)
GOLD = (212, 164, 60)
GREEN_DK = (24, 52, 44)
WHITE = (255, 255, 255)


def draw_background(cv, rng):
    # Night sky.
    cv.vgrad(0, 700, SKY_TOP, SKY_HOR)
    # Stars.
    for _ in range(110):
        x = rng.randint(8, W - 8)
        y = rng.randint(8, 620)
        r = rng.choice([1, 1, 1, 2, 2])
        a = rng.uniform(0.35, 0.95)
        cv.disc(x, y, r, (255, 250, 225), alpha=a)
    # Moon with halo.
    cv.radial_glow(215, 175, 190, (250, 240, 200), peak=0.35)
    cv.disc(215, 175, 86, MOON)
    cv.disc(190, 150, 14, (228, 218, 185))
    cv.disc(240, 200, 10, (228, 218, 185))
    cv.disc(232, 140, 7, (232, 222, 190))
    # Distant pines on the horizon.
    for (x, hgt, wd) in [(60, 120, 70), (150, 90, 56), (330, 130, 76),
                         (900, 110, 64), (985, 140, 80), (700, 80, 50)]:
        cv.poly([(x - wd // 2, 700), (x, 700 - hgt), (x + wd // 2, 700)],
                (16, 34, 52))
        cv.poly([(x - wd // 2 + 8, 700), (x, 700 - hgt + 26),
                 (x + wd // 2 - 8, 700)], (16, 34, 52))
    # Snow ground.
    cv.vgrad(690, H - 1, SNOW_TOP, SNOW_BOT)
    # Soft snow drifts.
    cv.ellipse(180, 760, 260, 34, (240, 246, 252), alpha=0.8)
    cv.ellipse(760, 980, 320, 40, (240, 246, 252), alpha=0.8)
    cv.ellipse(520, 720, 300, 26, (235, 242, 250), alpha=0.7)
    # Gentle shadow where the reindeer and sleigh sit.
    cv.ellipse(430, 905, 330, 42, (150, 168, 200), alpha=0.35)
    cv.ellipse(830, 905, 190, 34, (150, 168, 200), alpha=0.30)


def draw_reindeer(cv):
    # ---- body: big curled mass, lying on the snow, facing left ----
    cv.ellipse(440, 705, 255, 132, BROWN)
    cv.ellipse(470, 730, 210, 105, BROWN_LT)          # belly highlight
    cv.ellipse(600, 660, 130, 95, BROWN)             # haunch
    cv.ellipse(640, 640, 70, 55, (110, 72, 40), alpha=0.55)  # rear shading
    # tail tuft
    cv.poly([(678, 640), (712, 622), (706, 660), (682, 668)], BROWN_DK)
    # ---- hind leg tucked under ----
    cv.thick_line(600, 790, 700, 830, 46, BROWN_DK)
    cv.disc(706, 832, 24, (52, 34, 20))              # hind hoof
    # ---- front legs folded forward under the head ----
    cv.thick_line(300, 790, 190, 845, 44, BROWN)
    cv.thick_line(330, 800, 215, 858, 40, BROWN_LT)
    cv.disc(188, 848, 22, (52, 34, 20))              # front hoof
    cv.disc(212, 860, 20, (52, 34, 20))
    # ---- neck dipping down to the resting head ----
    cv.thick_line(300, 700, 235, 780, 110, BROWN)
    # ---- head resting on the forelegs ----
    cv.ellipse(205, 800, 98, 66, BROWN)
    cv.ellipse(160, 822, 52, 38, TAN)                # muzzle
    cv.ellipse(150, 830, 30, 20, CREAM)              # chin
    # drooping ear
    cv.ellipse(255, 752, 34, 16, BROWN_DK)
    # closed eye: a heavy downward curve = fast asleep
    cv.arc(215, 782, 22, 0.15 * math.pi, 0.85 * math.pi, 7, (40, 24, 14))
    # ---- antlers, drooping backwards from the head ----
    for (bx, by, tipx, tipy) in [(185, 742, 130, 648), (228, 738, 185, 632)]:
        cv.thick_line(bx, by, tipx, tipy, 13, BROWN_DK)
        cv.thick_line(tipx, tipy, tipx - 30, tipy - 30, 9, BROWN_DK)
        cv.thick_line(tipx, tipy, tipx - 38, tipy + 10, 9, BROWN_DK)
        cv.thick_line((bx + tipx) // 2, (by + tipy) // 2,
                      (bx + tipx) // 2 - 28, (by + tipy) // 2 - 26,
                      8, BROWN_DK)
    # ---- glowing red nose (Rudolph, mid-snore) ----
    cv.radial_glow(128, 824, 42, (220, 60, 40), peak=0.5)
    cv.disc(128, 824, 15, (205, 45, 35))
    cv.disc(124, 820, 5, (255, 120, 100))
    # ---- sleep breath: soft puffs drifting from the muzzle ----
    cv.disc(96, 838, 12, WHITE, alpha=0.55)
    cv.disc(72, 852, 9, WHITE, alpha=0.40)
    cv.disc(52, 866, 6, WHITE, alpha=0.28)
    # ---- harness: HALF ON ----
    # strap one: looped over the shoulder, hugging the body's curve
    cv.arc(410, 715, 145, 1.12 * math.pi, 1.82 * math.pi, 20, RED)
    cv.disc(300, 600, 10, GOLD)                      # bell on the strap
    cv.disc(420, 578, 10, GOLD)
    # strap two: slipped off, dangling loose onto the snow
    cv.arc(380, 800, 90, 0.05 * math.pi, 0.55 * math.pi, 16, RED_DK)
    cv.thick_line(455, 862, 470, 905, 14, RED_DK)
    # open buckle lying in the snow
    cv.poly([(462, 902), (492, 902), (492, 924), (462, 924)], GOLD)
    cv.poly([(470, 908), (484, 908), (484, 918), (470, 918)], SNOW_TOP)


def draw_sleigh(cv):
    # Warm lantern glow behind the sleigh (festive warmth).
    cv.radial_glow(830, 600, 260, (255, 190, 110), peak=0.30)
    # ---- runners: shallow curved blades with struts ----
    cv.arc(830, 830, 90, 0.15 * math.pi, 0.85 * math.pi, 12, (60, 40, 26))
    cv.thick_line(762, 838, 758, 872, 10, (60, 40, 26))
    cv.thick_line(898, 838, 902, 872, 10, (60, 40, 26))
    # ---- sleigh body ----
    cv.poly([(730, 700), (960, 700), (945, 835), (745, 835)], RED)
    cv.poly([(730, 700), (960, 700), (955, 740), (735, 740)], RED_DK)
    cv.thick_line(745, 835, 945, 835, 8, GOLD)       # gold trim
    # curved dash at the front
    cv.arc(745, 700, 46, 0.9 * math.pi, 1.7 * math.pi, 12, RED_DK)
    # ---- pile of gifts ----
    gifts = [
        (790, 640, 62, 58, (46, 130, 110), GOLD),
        (862, 628, 70, 70, (198, 148, 40), RED),
        (800, 560, 54, 50, (90, 140, 70), (240, 230, 200)),
        (880, 548, 48, 44, (110, 70, 140), GOLD),
    ]
    for (gx, gy, gw, gh, col, rib) in gifts:
        cv.poly([(gx, gy), (gx + gw, gy), (gx + gw, gy + gh), (gx, gy + gh)],
                col)
        cv.thick_line(gx + gw // 2, gy, gx + gw // 2, gy + gh, 7, rib)
        cv.thick_line(gx, gy + gh // 2, gx + gw, gy + gh // 2, 7, rib)
        cv.disc(gx + gw // 2, gy, 9, rib)
    # ---- Santa's hat draped over the rail (Santa himself is waiting) ----
    cv.poly([(905, 700), (955, 700), (928, 640)], RED)
    cv.disc(930, 636, 12, WHITE)
    cv.thick_line(905, 700, 955, 700, 12, WHITE)
    # ---- slack reins: nobody holding them ----
    cv.arc(660, 780, 120, 0.35 * math.pi, 1.15 * math.pi, 9, BROWN_DK)
    # ---- one gift tipped over on the snow ----
    cv.poly([(672, 884), (716, 872), (728, 912), (684, 924)], (90, 140, 70))
    cv.thick_line(694, 878, 706, 918, 6, (240, 230, 200))


def draw_clock(cv):
    # Little alarm clock by the front hoof, ringing unheard.
    # No numerals, tick marks only — the picture stays wordless.
    cx, cy = 300, 922
    cv.thick_line(cx - 16, cy + 30, cx - 26, cy + 44, 8, (40, 40, 50))
    cv.thick_line(cx + 16, cy + 30, cx + 26, cy + 44, 8, (40, 40, 50))
    # bells, tilted as if mid-ring
    cv.disc(cx - 26, cy - 34, 14, GOLD)
    cv.disc(cx + 28, cy - 30, 14, GOLD)
    cv.thick_line(cx - 26, cy - 34, cx - 38, cy - 48, 6, GOLD)
    cv.thick_line(cx + 28, cy - 30, cx + 42, cy - 42, 6, GOLD)
    # face
    cv.disc(cx, cy, 36, (52, 48, 62))
    cv.disc(cx, cy, 31, (245, 238, 220))
    for k in range(12):
        a = k * math.pi / 6
        x0 = cx + 24 * math.sin(a)
        y0 = cy - 24 * math.cos(a)
        x1 = cx + 28 * math.sin(a)
        y1 = cy - 28 * math.cos(a)
        cv.thick_line(x0, y0, x1, y1, 3, (60, 55, 70))
    # hands at midnight: the biggest night of the year
    cv.thick_line(cx, cy, cx, cy - 20, 5, (40, 40, 50))
    cv.thick_line(cx, cy, cx + 13, cy - 13, 5, (40, 40, 50))
    cv.disc(cx, cy, 4, (176, 58, 46))
    # ringing vibration arcs
    cv.arc(cx - 44, cy - 6, 14, 0.7 * math.pi, 1.3 * math.pi, 4,
           (120, 130, 150), alpha=0.8)
    cv.arc(cx + 46, cy - 2, 14, 1.7 * math.pi, 2.3 * math.pi, 4,
           (120, 130, 150), alpha=0.8)


def draw_snowfall(cv, rng):
    for _ in range(70):
        x = rng.randint(8, W - 8)
        y = rng.randint(8, 1000)
        r = rng.choice([1, 2, 2, 3])
        cv.disc(x, y, r, WHITE, alpha=rng.uniform(0.25, 0.7))


# ------------------------------------------------------------------- png
def write_png(cv, path):
    raw = bytearray()
    for y in range(cv.h):
        raw.append(0)  # filter: none
        raw += cv.px[y * cv.w * 3:(y + 1) * cv.w * 3]
    comp = zlib.compress(bytes(raw), 9)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", cv.w, cv.h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", comp)
    png += chunk(b"IEND", b"")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    rng = random.Random(20261220)
    cv = Canvas(W, H)
    draw_background(cv, rng)
    draw_reindeer(cv)
    draw_sleigh(cv)
    draw_clock(cv)
    draw_snowfall(cv, rng)
    out = os.environ.get("ENTRY_OUT", "/output/entry.png")
    size = write_png(cv, out)
    print(f"wrote {out} {W}x{H} {size} bytes")


if __name__ == "__main__":
    main()
