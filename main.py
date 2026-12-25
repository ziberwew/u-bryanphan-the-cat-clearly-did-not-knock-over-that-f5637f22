#!/usr/bin/env python3
"""The cat clearly did not knock over that mug.

Pure-stdlib procedural illustration: a hand-written rasterizer
(framebuffer, scanline polygon/ellipse fills, thick strokes, alpha
blending, 2x supersampling) plus a zlib/struct PNG encoder.
No third-party imports. Deterministic output, 1024x1024.
"""
import math
import os
import random
import struct
import zlib

SS = 2                      # supersample factor
W = H = 1024                # final size (design space)
IW, IH = W * SS, H * SS     # internal framebuffer size


def C(hexstr):
    h = hexstr.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


# ---------------------------------------------------------------- palette
INK      = C("3a2a22")   # warm outline brown
WALL_T   = C("f9e7c8")
WALL_B   = C("eec493")
WALL_D   = C("ddaa72")
WINDOW   = C("bfe3ea")
WINDOW_D = C("8fc3d4")
SUN      = C("fff3b0")
WOOD     = C("a96a3f")
WOOD_D   = C("8a512c")
WOOD_L   = C("c07f4e")
CLOTH    = C("f3e2c2")
CLOTH_D  = C("e3c491")
CAT      = C("8d939e")   # blue-grey tabby
CAT_D    = C("6e747f")
CAT_DD   = C("565c66")
CAT_L    = C("a9aeb8")
CREAM    = C("f6ead6")
PINK     = C("e79aa4")
PINK_D   = C("cf7684")
EYE      = C("2c2c34")
MUG      = C("d64541")   # coral red mug
MUG_D    = C("b0332f")
MUG_L    = C("ef7a6d")
COFFEE   = C("4a2a16")
COFFEE_L = C("7a4a24")
CREMA    = C("c98d54")
LEAF     = C("5d9c59")
LEAF_D   = C("437a41")
POT      = C("c46b45")
WHITE    = C("ffffff")
SUGAR    = C("fdfaf2")
STEEL    = C("c9ccd4")
STEEL_D  = C("9aa0ab")


class FB:
    """RGB framebuffer with design-space (1024) drawing primitives."""

    def __init__(self):
        self.d = bytearray(IW * IH * 3)

    # -- low level -----------------------------------------------------
    def span(self, y, x0, x1, col, a=255):
        """Horizontal span in internal pixels."""
        if y < 0 or y >= IH:
            return
        if x0 < 0:
            x0 = 0
        if x1 >= IW:
            x1 = IW - 1
        if x1 < x0:
            return
        base = (y * IW + x0) * 3
        n = x1 - x0 + 1
        if a >= 255:
            self.d[base:base + n * 3] = bytes(col) * n
        else:
            ia = 255 - a
            r, g, b = col
            d = self.d
            i = base
            for _ in range(n):
                d[i]     = (r * a + d[i] * ia) // 255
                d[i + 1] = (g * a + d[i + 1] * ia) // 255
                d[i + 2] = (b * a + d[i + 2] * ia) // 255
                i += 3

    def vgrad(self, y0, y1, top, bot, x0=0, x1=W - 1):
        for yy in range(int(y0), int(y1) + 1):
            t = (yy - y0) / max(1.0, (y1 - y0))
            col = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            for s in range(SS):
                self.span(yy * SS + s, int(x0) * SS, int(x1) * SS + SS - 1, col)

    def rect(self, x, y, w, h, col, a=255):
        for yy in range(int(y * SS), int((y + h) * SS)):
            self.span(yy, int(x * SS), int((x + w) * SS) - 1, col, a)

    def ellipse(self, cx, cy, rx, ry, col, a=255):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        y0, y1 = int(cy - ry), int(cy + ry)
        for y in range(y0, y1 + 1):
            t = (y - cy) / ry
            if t < -1 or t > 1:
                continue
            dx = rx * math.sqrt(1.0 - t * t)
            self.span(y, int(cx - dx), int(cx + dx), col, a)

    def circle(self, cx, cy, r, col, a=255):
        self.ellipse(cx, cy, r, r, col, a)

    def poly(self, pts, col, a=255):
        p = [(x * SS, y * SS) for x, y in pts]
        ys = [q[1] for q in p]
        y0, y1 = int(min(ys)), int(max(ys))
        n = len(p)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, yy1 = p[i]
                x2, yy2 = p[(i + 1) % n]
                if (yy1 <= y < yy2) or (yy2 <= y < yy1):
                    xs.append(x1 + (y - yy1) * (x2 - x1) / (yy2 - yy1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.span(y, int(xs[i]), int(xs[i + 1]), col, a)

    def rrect(self, x, y, w, h, r, col, a=255):
        x, y, w, h, r = x * SS, y * SS, w * SS, h * SS, r * SS
        for yy in range(int(y), int(y + h)):
            dy = 0.0
            if yy < y + r:
                dy = (y + r) - yy
            elif yy > y + h - r:
                dy = yy - (y + h - r)
            inset = 0.0
            if dy > 0:
                inset = r - math.sqrt(max(0.0, r * r - dy * dy))
            self.span(yy, int(x + inset), int(x + w - inset), col, a)

    def line(self, x1, y1, x2, y2, w, col, a=255):
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(2, int(dist / max(1.0, w * 0.35)))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, w / 2, col, a)

    def bezier(self, p0, p1, p2, p3, w, col, a=255, w_end=None):
        steps = 60
        prev = None
        for i in range(steps + 1):
            t = i / steps
            mt = 1 - t
            x = mt**3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t**3 * p3[0]
            y = mt**3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t**3 * p3[1]
            ww = w if w_end is None else w + (w_end - w) * t
            if prev is not None:
                self.line(prev[0], prev[1], x, y, ww, col, a)
            prev = (x, y)

    def arc(self, cx, cy, rx, ry, a0, a1, w, col, a=255):
        steps = max(8, int(abs(a1 - a0) * max(rx, ry) / max(2.0, w * 0.4)))
        prev = None
        for i in range(steps + 1):
            t = a0 + (a1 - a0) * i / steps
            x, y = cx + rx * math.cos(t), cy + ry * math.sin(t)
            if prev is not None:
                self.line(prev[0], prev[1], x, y, w, col, a)
            prev = (x, y)

    def outline_ellipse(self, cx, cy, rx, ry, col, fill, lw=5):
        self.ellipse(cx, cy, rx + lw, ry + lw, col)
        self.ellipse(cx, cy, rx, ry, fill)

    # -- output --------------------------------------------------------
    def downscale(self):
        out = bytearray(W * H * 3)
        d = self.d
        row = IW * 3
        for y in range(H):
            r0 = (2 * y) * row
            r1 = r0 + row
            o = y * W * 3
            for x in range(W):
                i = r0 + x * 6
                j = r1 + x * 6
                out[o]     = (d[i] + d[i + 3] + d[j] + d[j + 3]) >> 2
                out[o + 1] = (d[i + 1] + d[i + 4] + d[j + 1] + d[j + 4]) >> 2
                out[o + 2] = (d[i + 2] + d[i + 5] + d[j + 2] + d[j + 5]) >> 2
                o += 3
        return bytes(out)


def png_bytes(rgb, w, h):
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + chunk(b"IEND", b""))


# ------------------------------------------------------------------ scene
def draw(f):
    rng = random.Random(20261225)

    # ---- wall ---------------------------------------------------------
    f.vgrad(0, 712, WALL_T, WALL_B)
    # subtle wallpaper dots
    for _ in range(260):
        x, y = rng.uniform(0, 1024), rng.uniform(0, 700)
        f.circle(x, y, rng.uniform(2.5, 4.5), WALL_D, 46)

    # ---- window (top-left) with morning light -------------------------
    f.rrect(56, 48, 316, 384, 22, INK)
    f.rrect(68, 60, 292, 360, 16, WINDOW)
    f.vgrad(60, 420, C("d8f0f2"), WINDOW_D, 68, 359)
    f.circle(150, 148, 44, SUN)                      # sun
    f.circle(150, 148, 58, SUN, 70)
    f.ellipse(268, 150, 62, 24, WHITE, 200)          # clouds
    f.ellipse(232, 132, 40, 20, WHITE, 200)
    f.ellipse(150, 300, 66, 24, WHITE, 150)
    f.ellipse(300, 330, 56, 20, WHITE, 130)
    # distant rooftops
    f.poly([(68, 420), (68, 356), (150, 316), (232, 356), (232, 420)], C("9db8c4"))
    f.poly([(210, 420), (210, 372), (290, 336), (360, 372), (360, 420)], C("87a9ba"))
    f.rect(204, 60, 12, 360, C("fff6e0"))            # mullions
    f.rect(68, 228, 292, 12, C("fff6e0"))
    f.rrect(44, 424, 340, 22, 8, C("fff6e0"))        # sill
    f.rrect(44, 424, 340, 22, 8, INK, 0)
    # light shaft across the room
    f.poly([(90, 430), (370, 430), (820, 760), (430, 760)], SUN, 52)
    f.poly([(90, 430), (240, 430), (620, 760), (430, 760)], SUN, 40)

    # ---- shelf with jars + hanging plant (top-right) ------------------
    f.rrect(640, 196, 330, 20, 8, WOOD_D)
    f.rrect(640, 190, 330, 14, 7, WOOD_L)
    for jx, jh, jc in [(672, 92, C("e8b04b")), (748, 72, C("b5654d")), (818, 100, C("7fa6a3"))]:
        f.rrect(jx, 190 - jh, 56, jh, 12, jc)
        f.rrect(jx - 3, 190 - jh - 14, 62, 18, 7, WOOD_D)
        f.rrect(jx + 8, 190 - jh + 12, 12, jh - 30, 6, WHITE, 90)
    # little clock
    f.outline_ellipse(928, 128, 46, 46, INK, CREAM, 5)
    f.line(928, 128, 928, 98, 7, INK)
    f.line(928, 128, 950, 140, 7, INK)
    f.circle(928, 128, 6, MUG)
    # framed picture (the cat, obviously innocent, in a portrait)
    f.rrect(452, 120, 132, 160, 8, WOOD_D)
    f.rrect(464, 132, 108, 136, 5, C("fdeeda"))
    f.circle(518, 196, 34, CAT)
    f.poly([(492, 176), (488, 142), (516, 164)], CAT)
    f.poly([(544, 176), (548, 142), (520, 164)], CAT)
    f.circle(506, 194, 4.5, EYE); f.circle(530, 194, 4.5, EYE)
    f.poly([(513, 206), (523, 206), (518, 213)], PINK_D)
    f.arc(518, 214, 12, 8, 0.15 * math.pi, 0.85 * math.pi, 3.5, INK)

    # hanging plant
    f.line(602, 0, 602, 84, 4, WOOD_D)
    f.poly([(558, 84), (646, 84), (630, 150), (574, 150)], POT)
    f.rrect(552, 76, 100, 18, 8, C("a85538"))
    for dx, ln in [(-78, 118), (-42, 158), (0, 172), (44, 150), (80, 112)]:
        ex, ey = 602 + dx, 92 + ln
        f.bezier((602, 92), (602 + dx * 0.25, 92 + ln * 0.35),
                 (ex, ey - 30), (ex, ey), 7, LEAF_D)
        for k in range(4):
            t = 0.35 + k * 0.2
            lx = 602 + (ex - 602) * t
            ly = 92 + (ey - 92) * t
            f.ellipse(lx + (14 if k % 2 else -14), ly, 17, 9, LEAF if k % 2 else LEAF_D)

    # ---- table ---------------------------------------------------------
    f.vgrad(706, 1023, WOOD_L, WOOD)
    f.rect(0, 700, 1024, 12, WOOD_D)
    for i, py in enumerate([770, 846, 922]):
        f.rect(0, py, 1024, 5, WOOD_D, 150)
    for _ in range(90):                              # wood grain
        gx, gy = rng.uniform(0, 1000), rng.uniform(720, 1010)
        f.line(gx, gy, gx + rng.uniform(30, 110), gy + rng.uniform(-3, 3),
               2.5, WOOD_D, 60)
    # woven runner under the scene
    f.rrect(120, 792, 800, 178, 26, CLOTH)
    f.rrect(120, 792, 800, 178, 26, CLOTH_D, 0)
    for sx in range(150, 900, 46):
        f.rect(sx, 800, 10, 162, CLOTH_D, 62)
    f.rrect(120, 792, 800, 16, 8, MUG, 170)          # runner stripes
    f.rrect(120, 946, 800, 16, 8, MUG, 170)

    # soft contact shadows
    f.ellipse(392, 934, 238, 44, C("5e3a1e"), 110)
    f.ellipse(788, 918, 150, 34, C("5e3a1e"), 110)

    # ===================================================================
    # THE SPILL (drawn before mug/cat so paws overlap it)
    # ===================================================================
    spill = [(618, 892), (688, 850), (788, 844), (874, 860), (920, 898),
             (900, 944), (818, 972), (706, 968), (634, 940), (602, 914)]
    f.poly(spill, COFFEE)
    inner = [(656, 894), (724, 864), (804, 862), (864, 884), (876, 914),
             (830, 948), (736, 948), (674, 928)]
    f.poly(inner, COFFEE_L)
    for bx, by, brx, bry in [(648, 916, 52, 30), (724, 952, 84, 28),
                             (846, 938, 66, 30), (896, 902, 40, 34),
                             (760, 858, 90, 24)]:
        f.ellipse(bx, by, brx, bry, COFFEE)
    f.ellipse(758, 892, 66, 20, CREMA, 150)          # crema sheen
    f.arc(742, 908, 74, 24, math.pi * 0.15, math.pi * 0.8, 6, CREMA, 130)
    f.arc(800, 884, 52, 17, math.pi * 1.1, math.pi * 1.75, 5, CREMA, 110)
    f.ellipse(736, 886, 34, 10, C("e8bc82"), 170)
    # drips running off the runner edge
    f.bezier((758, 964), (762, 988), (756, 1004), (760, 1020), 12, COFFEE, w_end=7)
    f.circle(760, 1021, 7, COFFEE)
    # splash droplets + star splats
    for dx, dy, dr in [(606, 862, 9), (588, 896, 7), (622, 934, 8), (934, 852, 8),
                       (952, 902, 6), (916, 948, 9), (700, 972, 7), (790, 982, 6),
                       (648, 830, 6), (884, 820, 7)]:
        f.circle(dx, dy, dr, COFFEE)
        f.circle(dx - dr * 0.3, dy - dr * 0.3, dr * 0.35, COFFEE_L)
    # coffee paw-print trail: from the spill, straight to the cat.
    # (The cat has never been near it. The prints are a mystery.)
    def pawprint(x, y, s, ang, col=COFFEE, a=225):
        ca, sa = math.cos(ang), math.sin(ang)
        def rot(dx, dy):
            return x + (dx * ca - dy * sa) * s, y + (dx * sa + dy * ca) * s
        px, py = rot(0, 6)
        f.ellipse(px, py, 13 * s, 10 * s, col, a)
        for dx, dy in [(-15, -6), (-5, -12), (5, -12), (15, -6)]:
            tx, ty = rot(dx, dy)
            f.ellipse(tx, ty, 5.5 * s, 7 * s, col, a)
    # (paw-print trail is stamped in the foreground, after the cat)

    # ===================================================================
    # THE CAT — sitting very still, very calm, nowhere near the mug
    # ===================================================================
    cx = 386                                        # cat centre x
    # tail curled neatly around the front, tip tucked (so tidy, so innocent)
    f.bezier((520, 872), (640, 880), (660, 952), (540, 968), 46, INK)
    f.bezier((520, 872), (640, 880), (660, 952), (540, 968), 36, CAT_D)
    f.bezier((300, 958), (420, 986), (520, 978), (560, 962), 46, INK)
    f.bezier((300, 958), (420, 986), (520, 978), (560, 962), 36, CAT)
    for tx in (352, 412, 472):                       # tail stripes
        f.line(tx, 946, tx + 6, 982, 13, CAT_DD)
    f.circle(566, 958, 21, CREAM)                    # tail tip
    f.arc(566, 958, 21, 21, 0, 2 * math.pi, 4, INK)

    # body (sitting loaf-pear)
    f.outline_ellipse(cx, 760, 168, 196, INK, CAT, 6)
    f.ellipse(cx - 96, 806, 78, 128, CAT_D, 120)     # side shading
    f.ellipse(cx + 108, 796, 62, 118, CAT_L, 110)    # rim light side
    # haunches
    f.outline_ellipse(cx - 138, 884, 66, 78, INK, CAT, 5)
    f.outline_ellipse(cx + 138, 884, 66, 78, INK, CAT, 5)
    f.ellipse(cx - 138, 884, 44, 56, CAT_D, 90)
    # cream chest bib
    f.ellipse(cx, 782, 92, 140, CREAM)
    f.ellipse(cx, 700, 70, 66, CREAM)
    # body stripes
    for sx, sy, ln in [(-150, 700, 44), (-158, 756, 48), (150, 700, 44), (158, 756, 48)]:
        f.line(cx + sx, sy, cx + sx * 0.82, sy + 12, 13, CAT_DD, 200)
    # front legs down to neat paws
    f.rrect(cx - 74, 812, 52, 128, 24, INK)
    f.rrect(cx - 68, 812, 40, 122, 20, CAT)
    f.rrect(cx + 22, 812, 52, 128, 24, INK)
    f.rrect(cx + 28, 812, 40, 122, 20, CAT)
    for px in (cx - 48, cx + 48):                    # front paws + toe lines
        f.outline_ellipse(px, 944, 40, 24, INK, CREAM, 5)
        f.line(px - 13, 930, px - 13, 950, 4, CAT_DD)
        f.line(px + 13, 930, px + 13, 950, 4, CAT_DD)
    for px in (cx - 150, cx + 150):                  # hind paws peeking out
        f.outline_ellipse(px, 952, 46, 22, INK, CREAM, 5)
        f.line(px - 15, 940, px - 15, 958, 4, CAT_DD)
        f.line(px + 15, 940, px + 15, 958, 4, CAT_DD)

    # ---- raised innocent paw (right side, "who, me?") ------------------
    f.bezier((cx + 140, 720), (cx + 216, 700), (cx + 232, 624), (cx + 222, 566),
             58, INK)
    f.bezier((cx + 140, 720), (cx + 216, 700), (cx + 232, 624), (cx + 222, 566),
             46, CAT)
    f.outline_ellipse(cx + 220, 540, 44, 50, INK, CAT, 5)   # raised paw
    f.ellipse(cx + 220, 556, 24, 20, PINK)                  # main pad
    for dx, dy in [(-26, 516), (-9, 506), (9, 506), (26, 516)]:
        f.ellipse(cx + dx + 220, dy, 9, 12, PINK)           # toe beans
    f.line(cx + 196, 640, cx + 238, 632, 12, CAT_DD, 200)   # arm stripe

    # ---- head ----------------------------------------------------------
    hx, hy = cx - 6, 452
    # ears (relaxed, upright — zero guilt detected)
    f.poly([(hx - 118, hy - 66), (hx - 138, hy - 196), (hx - 34, hy - 128)], INK)
    f.poly([(hx - 112, hy - 76), (hx - 128, hy - 182), (hx - 42, hy - 124)], CAT)
    f.poly([(hx - 104, hy - 92), (hx - 114, hy - 158), (hx - 58, hy - 118)], PINK)
    f.poly([(hx + 118, hy - 66), (hx + 138, hy - 196), (hx + 34, hy - 128)], INK)
    f.poly([(hx + 112, hy - 76), (hx + 128, hy - 182), (hx + 42, hy - 124)], CAT)
    f.poly([(hx + 104, hy - 92), (hx + 114, hy - 158), (hx + 58, hy - 118)], PINK)
    # ear tufts
    f.line(hx - 132, hy - 190, hx - 148, hy - 216, 6, CAT_DD)
    f.line(hx + 132, hy - 190, hx + 148, hy - 216, 6, CAT_DD)
    # skull + cheeks
    f.outline_ellipse(hx, hy, 152, 132, INK, CAT, 6)
    f.ellipse(hx - 104, hy + 62, 58, 52, CAT)
    f.ellipse(hx + 104, hy + 62, 58, 52, CAT)
    f.ellipse(hx - 118, hy + 30, 40, 66, CAT_D, 90)
    f.ellipse(hx + 88, hy - 72, 52, 34, CAT_L, 55)   # forehead light
    # forehead tabby stripes (the classic M)
    for dx in (-52, -18, 18, 52):
        f.line(hx + dx, hy - 122, hx + dx * 0.8, hy - 76, 12, CAT_DD, 210)
    f.line(hx - 138, hy - 6, hx - 104, hy + 2, 11, CAT_DD, 190)
    f.line(hx + 138, hy - 6, hx + 104, hy + 2, 11, CAT_DD, 190)
    # cream muzzle
    f.ellipse(hx, hy + 72, 86, 58, CREAM)
    f.ellipse(hx - 40, hy + 56, 46, 38, CREAM)
    f.ellipse(hx + 40, hy + 56, 46, 38, CREAM)
    # blush of pure innocence
    f.ellipse(hx - 108, hy + 58, 26, 15, PINK, 110)
    f.ellipse(hx + 108, hy + 58, 26, 15, PINK, 110)

    # ---- THE FACE: eyes slid sideways, away from the crime scene ------
    for ex in (hx - 62, hx + 62):
        f.outline_ellipse(ex, hy - 6, 37, 41, INK, WHITE, 5)
        # iris + pupil pushed hard to the LEFT (away from the mug)
        f.circle(ex - 19, hy - 10, 21, C("7fae5a"))
        f.circle(ex - 17, hy - 12, 21, C("5d8a42"), 0)
        f.ellipse(ex - 21, hy - 10, 8, 17, EYE)
        f.circle(ex - 25, hy - 22, 6, WHITE)
        f.circle(ex - 11, hy - 2, 3.5, WHITE, 220)
        # heavy calm upper lid (serene, unbothered, definitely not guilty)
        f.ellipse(ex, hy - 40, 39, 24, CAT)
        f.arc(ex, hy - 14, 38, 34, math.pi * 1.05, math.pi * 1.95, 8, CAT_DD)
        f.poly([(ex - 38, hy - 34), (ex + 38, hy - 34), (ex + 38, hy - 16),
                (ex - 38, hy - 16)], CAT, 0)
    # raised innocent brows
    f.arc(hx - 62, hy - 58, 34, 16, math.pi * 1.15, math.pi * 1.85, 7, CAT_DD)
    f.arc(hx + 62, hy - 58, 34, 16, math.pi * 1.15, math.pi * 1.85, 7, CAT_DD)
    # nose + tiny flat "nope" mouth, slightly whistling to one side
    f.poly([(hx - 15, hy + 44), (hx + 15, hy + 44), (hx, hy + 62)], PINK_D)
    f.line(hx, hy + 62, hx, hy + 74, 5, INK)
    f.arc(hx - 16, hy + 72, 17, 11, math.pi * 0.1, math.pi * 0.75, 5.5, INK)
    f.arc(hx + 16, hy + 72, 17, 11, math.pi * 0.25, math.pi * 0.9, 5.5, INK)
    f.circle(hx - 44, hy + 84, 7, WHITE, 0)
    # whiskers (serene, unbothered)
    for sgn in (-1, 1):
        for i, dy in enumerate((-14, 2, 18)):
            x0 = hx + sgn * 66
            f.bezier((x0, hy + 52 + dy * 0.4),
                     (hx + sgn * 130, hy + 44 + dy),
                     (hx + sgn * 196, hy + 40 + dy * 1.5),
                     (hx + sgn * 238, hy + 34 + dy * 1.9),
                     4.5, C("f2ead8"), 235)
    # chin dot
    f.circle(hx, hy + 104, 5, CAT_D, 160)

    # ===================================================================
    # THE MUG — on its side, still rocking, coffee escaping
    # ===================================================================
    mx, my = 792, 822                                # mug centre
    ang = -0.42                                      # tipped toward viewer-right
    ca, sa = math.cos(ang), math.sin(ang)
    def rot(x, y):
        return mx + x * ca - y * sa, my + x * sa + y * ca
    # handle first (behind body, sticking up-right)
    hx1, hy1 = rot(58, -34)
    hx2, hy2 = rot(128, -6)
    hx3, hy3 = rot(58, 40)
    f.bezier((hx1, hy1), (hx2 + 26, hy2 - 44), (hx2 + 30, hy2 + 40), (hx3, hy3),
             34, INK)
    f.bezier((hx1, hy1), (hx2 + 26, hy2 - 44), (hx2 + 30, hy2 + 40), (hx3, hy3),
             22, MUG)
    # body: tapered cylinder lying down (mouth at left, base at right)
    body = [rot(-84, -62), rot(66, -52), rot(74, 52), rot(-84, 62)]
    f.poly([rot(-90, -68), rot(70, -58), rot(80, 58), rot(-90, 68)], INK)
    f.poly(body, MUG)
    f.poly([rot(-84, 18), rot(72, 10), rot(74, 52), rot(-84, 62)], MUG_D, 160)
    f.poly([rot(-84, -62), rot(66, -52), rot(68, -30), rot(-84, -38)], MUG_L, 200)
    # cream band + tiny paw emblem on the mug (evidence!)
    f.poly([rot(-30, -58), rot(6, -55), rot(8, 56), rot(-28, 60)], CREAM)
    exx, eyy = rot(-11, 2)
    f.ellipse(exx, eyy + 6, 15, 11, MUG_D)
    for dx, dy in [(-17, -8), (-6, -14), (6, -14), (17, -8)]:
        f.ellipse(exx + dx, eyy + dy, 6, 8, MUG_D)
    # mouth rim + coffee surface inside
    rim = rot(-84, 0)
    f.ellipse(rim[0], rim[1], 30, 66, INK)
    f.ellipse(rim[0], rim[1], 24, 60, CREAM)
    f.ellipse(rim[0] - 2, rim[1] + 6, 19, 52, COFFEE)
    f.ellipse(rim[0] - 4, rim[1] - 12, 10, 26, COFFEE_L)
    f.ellipse(rim[0] - 6, rim[1] - 24, 5, 12, CREMA, 200)
    # coffee pouring out of the mouth into the puddle
    f.bezier((rim[0] - 8, rim[1] + 44), (rim[0] - 34, rim[1] + 74),
             (rim[0] - 52, 884), (rim[0] - 66, 902), 20, COFFEE, w_end=26)
    f.bezier((rim[0] - 14, rim[1] + 40), (rim[0] - 38, rim[1] + 70),
             (rim[0] - 54, 880), (rim[0] - 64, 896), 7, COFFEE_L)
    # base ring
    bx, by = rot(70, 0)
    f.ellipse(bx, by, 13, 54, MUG_D)
    f.ellipse(bx + 3, by, 8, 44, MUG)
    # motion arcs: it *just* fell (and the cat saw nothing)
    f.arc(mx + 40, my - 30, 128, 96, math.pi * 1.15, math.pi * 1.55, 7, INK, 150)
    f.arc(mx + 40, my - 30, 158, 122, math.pi * 1.18, math.pi * 1.5, 7, INK, 100)
    # steam curls from the spill
    for sx, ph in [(668, 0.0), (742, 1.6), (820, 3.1)]:
        pts = []
        for i in range(21):
            t = i / 20
            pts.append((sx + 14 * math.sin(ph + t * 5.2), 844 - t * 96))
        for i in range(len(pts) - 1):
            f.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                   7 - 3.5 * (i / len(pts)), WHITE, 68)

    # ---- props: spoon, sugar cubes, saucer, croissant ------------------
    # saucer the mug escaped from
    f.ellipse(916, 968, 74, 21, INK)
    f.ellipse(916, 964, 70, 19, CREAM)
    f.ellipse(916, 964, 42, 11, CLOTH_D)
    f.ellipse(902, 962, 19, 6, COFFEE, 190)          # coffee ring on saucer
    # spoon flung aside
    f.line(612, 972, 706, 932, 13, STEEL_D)
    f.line(612, 972, 706, 932, 8, STEEL)
    f.ellipse(722, 926, 30, 17, STEEL_D)
    f.ellipse(722, 924, 25, 13, STEEL)
    f.ellipse(714, 920, 12, 6, WHITE, 200)
    f.circle(700, 940, 6, COFFEE)
    # sugar cubes, one toppled
    def cube(x, y, s, tilt=0.0):
        c, sn = math.cos(tilt), math.sin(tilt)
        def r(dx, dy):
            return x + dx * c - dy * sn, y + dx * sn + dy * c
        f.poly([r(-s, -s * 0.55), r(s * 0.72, -s * 0.55), r(s * 0.72, s * 0.75),
                r(-s, s * 0.75)], INK)
        f.poly([r(-s + 3, -s * 0.55 + 3), r(s * 0.72 - 3, -s * 0.55 + 3),
                r(s * 0.72 - 3, s * 0.75 - 3), r(-s + 3, s * 0.75 - 3)], SUGAR)
        f.poly([r(-s, -s * 0.55), r(-s * 0.55, -s * 1.0), r(s * 1.05, -s * 1.0),
                r(s * 0.72, -s * 0.55)], WHITE)          # top face
        f.poly([r(s * 0.72, -s * 0.55), r(s * 1.05, -s * 1.0), r(s * 1.05, s * 0.3),
                r(s * 0.72, s * 0.75)], C("e8e0cc"))     # side face
        for gx, gy in [(-0.5, 0.0), (0.1, 0.35), (-0.15, -0.25)]:
            px, py = r(gx * s, gy * s)
            f.circle(px, py, 2.2, C("d8cdb2"))
    cube(596, 782, 26)
    cube(648, 792, 24)
    cube(622, 748, 25)
    cube(660, 862, 21, 0.45)                          # toppled into the spill zone
    # croissant on a plate, untouched (cat has standards)
    f.ellipse(150, 896, 96, 30, INK)
    f.ellipse(150, 892, 92, 28, CREAM)
    f.ellipse(150, 892, 60, 18, CLOTH_D)
    for i, (dx, r) in enumerate([(-56, 20), (-30, 27), (0, 32), (30, 27), (56, 20)]):
        f.circle(150 + dx, 868 - (10 if i in (1, 2, 3) else 0), r, C("d99a4e"))
        f.arc(150 + dx, 868 - (10 if i in (1, 2, 3) else 0), r * 0.72, r * 0.72,
              math.pi * 1.1, math.pi * 1.9, 5, C("b57734"))
    # small potted herb on the table, far right
    f.poly([(902, 780), (972, 780), (961, 852), (913, 852)], POT)
    f.rrect(896, 766, 82, 20, 8, C("a85538"))
    for dx2, ln in [(-52, 62), (-28, 88), (0, 98), (28, 86), (52, 60)]:
        ex2 = 937 + dx2
        ey2 = 770 - ln * 0.82
        f.bezier((937, 772), (937 + (ex2 - 937) * 0.3, 772 - ln * 0.4),
                 (ex2, ey2 + 18), (ex2, ey2), 6, LEAF_D)
        f.ellipse(ex2, ey2, 17, 9, LEAF)
        f.ellipse(ex2 - 12, ey2 + 13, 13, 7, LEAF_D)
        f.ellipse(ex2 - 5, ey2 - 4, 9, 5, C("7cb877"))

    # THE EVIDENCE: coffee paw prints from the spill to the cat's feet.
    # Drawn in the foreground so the gag reads at a glance.
    pawprint(694, 972, 1.35, -0.35, a=255)
    pawprint(632, 984, 1.35, 0.25, a=255)
    pawprint(572, 974, 1.35, -0.2, a=255)

    # ---- finishing: warm vignette + sparkle of innocence ---------------
    for i in range(26):
        a = int(90 * (1 - i / 26))
        f.rect(0, i * 2, 1024, 2, C("7a4a20"), a // 3)
        f.rect(0, 1022 - i * 2, 1024, 2, C("7a4a20"), a // 2)
        f.rect(i * 2, 0, 2, 1024, C("7a4a20"), a // 3)
        f.rect(1022 - i * 2, 0, 2, 1024, C("7a4a20"), a // 3)
    def sparkle(x, y, s, col=WHITE, a=230):
        f.poly([(x, y - s), (x + s * 0.28, y - s * 0.28), (x + s, y),
                (x + s * 0.28, y + s * 0.28), (x, y + s),
                (x - s * 0.28, y + s * 0.28), (x - s, y),
                (x - s * 0.28, y - s * 0.28)], col, a)
    sparkle(150, 250, 20, SUN)
    sparkle(660, 430, 15)
    sparkle(196, 560, 13)


def main():
    fb = FB()
    draw(fb)
    rgb = fb.downscale()
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    with open(path, "wb") as fh:
        fh.write(png_bytes(rgb, W, H))
    print(path)


if __name__ == "__main__":
    main()
