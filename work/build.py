"""Video builder (v2, gaya ikut references/gaya-animasi).

- B-roll stok (anatomi, gym, sel, hospital, pembedahan) diganti dengan
  scene 2D penuh skrin: latar krim, heading tebal + kata kunci dalam kotak
  warna, watak flat tanpa muka / stick figure, banyak ruang kosong.
- Bahagian talking head kekal, dengan heading gaya sama + caption kotak gelap.
- SFX dijana dengan numpy (tiada muzik/SFX berhak cipta).

Usage: python3 build.py            -> rough_cut.mp4 (720x1280, label ROUGH CUT)
       python3 build.py --final    -> final.mp4     (1080x1920)
       python3 build.py --still 12 18 ...  -> still_<t>.png (overlay sahaja)
"""
import json, math, subprocess, sys, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FINAL = "--final" in sys.argv
W, H = (1080, 1920) if FINAL else (720, 1280)
S = W / 720  # design at 720x1280, scale up for final
FPS = 30
DUR = 63.878
SRC = "src/input.mp4"
OUT = "final.mp4" if FINAL else "rough_cut.mp4"

FB = "/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf"
FS = "/usr/share/fonts/opentype/inter/Inter-Bold.otf"
_fc = {}
def font(size, path=FB):
    k = (path, max(1, int(size * S)))
    if k not in _fc:
        _fc[k] = ImageFont.truetype(path, k[1])
    return _fc[k]

# palette (taken from the references + FitFirst purple)
CREAM = (240, 236, 228)
INK = (34, 34, 38)
YEL = (247, 196, 38)
PURP = (124, 92, 230)
PINK = (236, 92, 150)
BLUE = (66, 140, 235)
RED = (226, 72, 62)
GRN = (46, 170, 110)
WHITE = (255, 255, 255)
SKIN = (238, 200, 172)
SKIN2 = (222, 176, 146)
HAIR = (44, 34, 30)

# ---------- easing ----------
def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def prog(t, t0, d): return clamp((t - t0) / d)
def ease_out(x): return 1 - (1 - x) ** 3
def ease_back(x, s=1.70158):
    x -= 1
    return x * x * ((s + 1) * x + s) + 1
def fade(t, t0, t1, fi=0.2, fo=0.25):
    if t < t0 or t > t1: return 0.0
    return min(prog(t, t0, fi), 1 - prog(t, t1 - fo, fo))
def popin(t, t0, d=0.5):
    """Soft pop: gentle overshoot (s=0.9) over 0.5 s instead of a hard bounce."""
    return ease_back(prog(t, t0, d), 0.9) if t >= t0 else 0.0
def smooth(x): return x * x * (3 - 2 * x)

# ---------- camera (zoom in / zoom out / jump cut) ----------
def cam_state(keys, t):
    """keys: (t, zoom, fx, fy, dur). dur 0 = jump cut, >0 = smooth move."""
    z, fx, fy = keys[0][1:4]
    for kt, kz, kx, ky, d in keys:
        if t < kt: break
        p = 1.0 if d == 0 else smooth(prog(t, kt, d))
        z, fx, fy = z + (kz - z) * p, fx + (kx - fx) * p, fy + (ky - fy) * p
    return z, fx, fy

def apply_cam(img, z, fx, fy):
    if abs(z - 1) < 0.002: return img
    cw, ch = W / z, H / z
    x0 = min(max(fx * S - cw / 2, 0), W - cw)
    y0 = min(max(fy * S - ch / 2, 0), H - ch)
    return img.resize((W, H), Image.BICUBIC if FINAL else Image.BILINEAR,
                      box=(x0, y0, x0 + cw, y0 + ch))

# talking-head jump cuts: (start, zoom) at sentence boundaries, slow push inside
RAW_CUTS = [(8.26, 1.16), (10.18, 1.0), (26.77, 1.12), (31.9, 1.0), (34.54, 1.15), (37.04, 1.3),
            (38.04, 1.0), (42.9, 1.12), (46.73, 1.0), (49.94, 1.14), (53.0, 1.0), (56.06, 1.12),
            (60.42, 1.0), (62.9, 1.2)]
VCAM = []
for i, (s0, z0) in enumerate(RAW_CUTS):
    s1 = RAW_CUTS[i + 1][0] if i + 1 < len(RAW_CUTS) else DUR
    VCAM += [(s0, z0, 360, 400, 0), (s0 + 0.01, z0 * 1.035, 360, 400, max(0.5, s1 - s0))]

def P(x, y): return (x * S, y * S)
def R(x0, y0, x1, y1): return [x0 * S, y0 * S, x1 * S, y1 * S]

# ---------- layer helpers ----------
def paste(fr, im, cx, cy, scale=1.0, alpha=1.0, rot=0.0):
    if alpha <= 0.01 or scale <= 0.01: return
    if rot: im = im.rotate(rot, resample=Image.BICUBIC, expand=True)
    if abs(scale - 1) > 0.01:
        im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.BILINEAR)
    if alpha < 0.99:
        im = im.copy(); im.putalpha(im.getchannel("A").point(lambda v: int(v * alpha)))
    fr.alpha_composite(im, (int(cx * S - im.width / 2), int(cy * S - im.height / 2)))

_lc = {}
def heading_img(lines, on_video=False, size=50):
    """lines: list of lines, each a list of (text, box_colour_or_None).
    Text in a box is dark (or white on purple/pink/blue); plain text is ink on
    cream scenes, white with dark outline over video."""
    k = ("H", repr(lines), on_video, size)
    if k in _lc: return _lc[k]
    f = font(size)
    gap = 14 * S; padx, pady = 14 * S, 6 * S
    lh = int(size * 1.32 * S)
    widths = []
    for ln in lines:
        w = 0
        for i, (txt, box) in enumerate(ln):
            w += f.getlength(txt) + (2 * padx if box else 0) + (gap if i else 0)
        widths.append(w)
    im = Image.new("RGBA", (int(max(widths) + 40 * S), lh * len(lines) + int(20 * S)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for li, ln in enumerate(lines):
        x = (im.width - widths[li]) / 2
        y = li * lh + 10 * S
        for i, (txt, box) in enumerate(ln):
            if i: x += gap
            tw = f.getlength(txt)
            if box:
                d.rounded_rectangle([x, y - pady + 4 * S, x + tw + 2 * padx, y + size * S + pady + 2 * S],
                                    int(8 * S), fill=box)
                col = INK if box == YEL or box == WHITE else WHITE
                d.text((x + padx, y), txt, font=f, fill=col)
                x += tw + 2 * padx
            else:
                if on_video:
                    d.text((x, y), txt, font=f, fill=WHITE, stroke_width=int(5 * S), stroke_fill=(20, 20, 24))
                else:
                    d.text((x, y), txt, font=f, fill=INK)
                x += tw
    _lc[k] = im
    return im

def tag_img(text, col=PURP):
    k = ("T", text, col)
    if k in _lc: return _lc[k]
    f = font(18)
    tw = f.getlength(text)
    im = Image.new("RGBA", (int(tw + 36 * S), int(34 * S)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, im.width - 1, im.height - 1], int(17 * S), fill=col)
    d.text((im.width / 2, im.height / 2), text, font=f, fill=WHITE, anchor="mm")
    _lc[k] = im
    return im

def label_img(text, fg=INK, bg=WHITE, size=24, outline=INK):
    k = ("L", text, fg, bg, size, outline)
    if k in _lc: return _lc[k]
    f = font(size)
    tw = f.getlength(text)
    im = Image.new("RGBA", (int(tw + 34 * S), int(size * 1.7 * S)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([1, 1, im.width - 2, im.height - 2], int(size * 0.85 * S), fill=bg,
                        outline=outline, width=max(1, int(3 * S)))
    d.text((im.width / 2, im.height / 2), text, font=f, fill=fg, anchor="mm")
    _lc[k] = im
    return im

# ---------- 2D drawing ----------
def scene_bg(fr, t, t0):
    d = ImageDraw.Draw(fr)
    d.rectangle([0, 0, W, H], fill=CREAM)
    # subtle dot texture like the references
    for yy in range(40, 1280, 64):
        for xx in range(20 + (yy // 64 % 2) * 32, 720, 64):
            d.ellipse(R(xx - 1.5, yy - 1.5, xx + 1.5, yy + 1.5), fill=(226, 221, 212))
    d.line([P(40, 800), P(680, 800)], fill=INK, width=int(4 * S))
    d.text(P(360, 1240), "FitFirst", font=font(18, FS), fill=(170, 165, 158), anchor="mm")

def ground(fr):
    """Re-cover everything under the floor line (for figures cut off at the floor)."""
    d = ImageDraw.Draw(fr)
    d.rectangle([0, 802 * S, W, H], fill=CREAM)
    d.line([P(40, 800), P(680, 800)], fill=INK, width=int(4 * S))
    d.text(P(360, 1240), "FitFirst", font=font(18, FS), fill=(170, 165, 158), anchor="mm")

def draw_bust(fr, cx, cy, s, gyno=0.0, hl=0.0):
    """Faceless flat male bust (head + bare torso), gyno 0..1 enlarges chest."""
    d = ImageDraw.Draw(fr)
    def Q(x, y): return P(cx + x * s, cy + y * s)
    def B(x0, y0, x1, y1): return [*Q(x0, y0), *Q(x1, y1)]
    lw = max(1, int(4 * S * s))
    # torso
    d.rounded_rectangle(B(-150, 40, 150, 330), int(80 * S * s), fill=SKIN, outline=INK, width=lw)
    # neck
    d.rectangle(B(-34, -40, 34, 50), fill=SKIN)
    d.line([Q(-34, -40), Q(-34, 40)], fill=INK, width=lw)
    d.line([Q(34, -40), Q(34, 40)], fill=INK, width=lw)
    d.arc(B(-40, 20, 40, 60), 20, 160, fill=SKIN2, width=lw)  # collar shadow
    # head
    d.ellipse(B(-12 - 72, -196, -72 + 14, -120), fill=SKIN, outline=INK, width=lw)   # ear L
    d.ellipse(B(72 - 14, -196, 72 + 12, -120), fill=SKIN, outline=INK, width=lw)     # ear R
    d.ellipse(B(-72, -250, 72, -20), fill=SKIN, outline=INK, width=lw)
    d.chord(B(-78, -262, 78, -120), 180, 360, fill=HAIR)
    d.chord(B(-74, -236, 20, -150), 150, 330, fill=HAIR)
    # chest
    g = clamp(gyno)
    for side in (-1, 1):
        ccx = side * 62
        rx, ry = 52 + 14 * g, 30 + 30 * g
        top = 95
        if g > 0.02:
            d.ellipse(B(ccx - rx, top, ccx + rx, top + 2 * ry), fill=SKIN2)
            d.ellipse(B(ccx - rx + 6, top - 4, ccx + rx - 6, top + 2 * ry - 10), fill=SKIN)
        d.arc(B(ccx - rx, top - ry * 0.6, ccx + rx, top + 2 * ry), 20, 160, fill=INK, width=lw)
        ny = top + ry * 1.2 + 6
        nr = 6 + 3 * g
        d.ellipse(B(ccx - nr, ny - nr, ccx + nr, ny + nr), fill=(196, 128, 108))
    # navel
    d.arc(B(-6, 270, 6, 284), 0, 180, fill=INK, width=lw)
    # yellow highlight stroke on the right chest (like ref 1)
    if hl > 0:
        rx, ry = 52 + 14 * g + 16, 30 + 30 * g + 18
        box = B(62 - rx, 95 - 18, 62 + rx, 95 + 2 * (30 + 30 * g) + 18)
        d.arc(box, 200, 200 + 330 * clamp(hl), fill=YEL, width=int(9 * S * s))

def draw_stick(fr, cx, gy, s=1.0, body=PURP, face="normal", arm=0.0, t=0.0, mask=False):
    """Stick figure like ref 3: round head, coloured capsule body, line legs."""
    d = ImageDraw.Draw(fr)
    def Q(x, y): return P(cx + x * s, gy + y * s)
    def B(x0, y0, x1, y1): return [*Q(x0, y0), *Q(x1, y1)]
    lw = max(1, int(4 * S * s))
    d.line([Q(-12, -60), Q(-16, 0)], fill=INK, width=lw)
    d.line([Q(12, -60), Q(16, 0)], fill=INK, width=lw)
    d.rounded_rectangle(B(-30, -150, 30, -50), int(26 * S * s), fill=body, outline=INK, width=lw)
    # arms
    d.line([Q(-28, -125), Q(-48, -80)], fill=INK, width=lw)
    ang = math.radians(-30 - 100 * arm + 6 * math.sin(t * 6) * arm)
    hx, hy = 28 + 46 * math.cos(ang), -125 + 46 * math.sin(ang)
    d.line([Q(28, -125), Q(hx, hy)], fill=INK, width=lw)
    # head
    d.ellipse(B(-30, -212, 30, -152), fill=WHITE, outline=INK, width=lw)
    if face == "confused":
        d.ellipse(B(-13, -190, -7, -184), fill=INK); d.ellipse(B(7, -192, 13, -186), fill=INK)
        d.line([Q(-10, -170), Q(10, -174)], fill=INK, width=lw)
    else:
        d.ellipse(B(-13, -190, -7, -184), fill=INK); d.ellipse(B(7, -190, 13, -184), fill=INK)
        d.arc(B(-10, -182, 10, -168), 20, 160, fill=INK, width=lw)
    if mask:
        d.rounded_rectangle(B(-22, -180, 22, -160), int(6 * S * s), fill=(150, 210, 220), outline=INK, width=lw)
        d.chord(B(-34, -222, 34, -176), 180, 360, fill=(150, 210, 220), outline=INK, width=lw)

def pill_img(scale=1.0):
    k = ("pill", scale)
    if k in _lc: return _lc[k]
    w, h = int(200 * S * scale), int(80 * S * scale)
    im = Image.new("RGBA", (w + 8, h + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    lw = max(1, int(5 * S * scale))
    d.rounded_rectangle([4, 4, w, h], h // 2, fill=WHITE)
    d.rounded_rectangle([4, 4, w // 2 + h // 2, h], h // 2, fill=(240, 122, 84))
    d.rectangle([w // 2 - 2, 4, w // 2 + h // 2, h], fill=WHITE)
    d.rounded_rectangle([4, 4, w, h], h // 2, outline=INK, width=lw)
    d.line([(w // 2, 4), (w // 2, h)], fill=INK, width=lw)
    _lc[k] = im
    return im

def draw_x(fr, cx, cy, size, p, col=RED, width=16):
    d = ImageDraw.Draw(fr)
    p1, p2 = clamp(p * 2), clamp(p * 2 - 1)
    if p1 > 0: d.line([P(cx - size, cy - size), P(cx - size + 2 * size * p1, cy - size + 2 * size * p1)], fill=col, width=int(width * S))
    if p2 > 0: d.line([P(cx + size, cy - size), P(cx + size - 2 * size * p2, cy - size + 2 * size * p2)], fill=col, width=int(width * S))

def draw_check(fr, cx, cy, s, p, col=GRN, width=14):
    d = ImageDraw.Draw(fr)
    a, b, c = P(cx - s, cy), P(cx - s * 0.3, cy + s * 0.7), P(cx + s, cy - s * 0.8)
    p1, p2 = clamp(p * 2), clamp(p * 2 - 1)
    if p1 > 0: d.line([a, (a[0] + (b[0] - a[0]) * p1, a[1] + (b[1] - a[1]) * p1)], fill=col, width=int(width * S))
    if p2 > 0: d.line([b, (b[0] + (c[0] - b[0]) * p2, b[1] + (c[1] - b[1]) * p2)], fill=col, width=int(width * S))

def bubble(fr, cx, cy, text, sc, size=40):
    if sc <= 0.01: return
    k = ("B", text, size)
    if k not in _lc:
        f = font(size)
        tw = f.getlength(text)
        w, h = int(tw + 40 * S), int(size * 1.8 * S)
        im = Image.new("RGBA", (w + 4, h + int(22 * S)), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        lw = max(1, int(4 * S))
        d.polygon([(w * 0.3, h - 4), (w * 0.22, h + 18 * S), (w * 0.45, h - 4)], fill=WHITE, outline=INK, width=lw)
        d.rounded_rectangle([2, 2, w, h], int(18 * S), fill=WHITE, outline=INK, width=lw)
        d.polygon([(w * 0.31, h - 6), (w * 0.25, h + 12 * S), (w * 0.43, h - 6)], fill=WHITE)
        d.text((w / 2, h / 2), text, font=f, fill=PURP, anchor="mm")
        _lc[k] = im
    paste(fr, _lc[k], cx, cy, sc)

def hospital(fr, cx, gy, sc):
    if sc <= 0.01: return
    k = ("hosp",)
    if k not in _lc:
        w, h = int(300 * S), int(260 * S)
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        lw = max(1, int(4 * S))
        d.rectangle([10 * S, 60 * S, w - 10 * S, h - 2], fill=WHITE, outline=INK, width=lw)
        d.rectangle([90 * S, 10 * S, w - 90 * S, 70 * S], fill=WHITE, outline=INK, width=lw)
        cxx = w / 2
        d.rectangle([cxx - 8 * S, 20 * S, cxx + 8 * S, 60 * S], fill=RED)
        d.rectangle([cxx - 20 * S, 32 * S, cxx + 20 * S, 48 * S], fill=RED)
        for r in range(2):
            for c in range(4):
                x0 = 30 * S + c * 64 * S; y0 = 90 * S + r * 60 * S
                d.rectangle([x0, y0, x0 + 40 * S, y0 + 36 * S], fill=(170, 214, 240), outline=INK, width=lw)
        d.rectangle([cxx - 26 * S, h - 60 * S, cxx + 26 * S, h - 2], fill=(150, 210, 220), outline=INK, width=lw)
        _lc[k] = im
    im = _lc[k]
    if sc < 0.99:
        im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))))
    fr.alpha_composite(im, (int(cx * S - im.width / 2), int(gy * S - im.height)))

def seesaw(fr, cx, cy, e_up, t_dn, wob, pulse_t=0.0):
    d = ImageDraw.Draw(fr)
    lw = int(5 * S)
    tilt = math.radians(e_up * 10 + t_dn * 10 + wob)
    L = 220
    d.polygon([P(cx, cy), P(cx - 46, cy + 90), P(cx + 46, cy + 90)], fill=INK)
    lx, ly = cx - L * math.cos(tilt), cy + L * math.sin(tilt)
    rx, ry = cx + L * math.cos(tilt), cy - L * math.sin(tilt)
    d.line([P(lx, ly), P(rx, ry)], fill=INK, width=int(10 * S))
    re = 52 + 30 * e_up
    rt = (52 - 20 * t_dn) * (1 + 0.12 * pulse_t)
    d.ellipse(R(lx - re, ly - 2 * re, lx + re, ly), fill=PINK, outline=INK, width=lw)
    d.ellipse(R(rx - rt, ry - 2 * rt, rx + rt, ry), fill=BLUE, outline=INK, width=lw)
    d.text(P(lx, ly - re), "E", font=font(46 * re / 52), fill=WHITE, anchor="mm")
    d.text(P(rx, ry - rt), "T", font=font(46 * rt / 52), fill=WHITE, anchor="mm")
    return (lx, ly - 2 * re), (rx, ry - 2 * rt)

# ---------- scenes (replace stock B-roll) ----------
SCENES = [(0.0, 8.26), (11.17, 16.07), (16.07, 21.33), (21.33, 26.77), (29.70, 31.90), (44.30, 46.73)]

SCAM = {
    0.0: [(0, 1.2, 360, 640, 0), (0.02, 1.0, 360, 640, 1.8),           # zoom out reveal
          (2.0, 1.0, 360, 600, 0), (2.02, 1.08, 360, 600, 2.4),        # jump cut + slow push
          (4.44, 1.7, 360, 665, 0), (4.46, 1.8, 360, 665, 1.5),        # jump cut zoom to chest
          (6.04, 1.0, 360, 600, 0.8), (6.9, 1.05, 360, 600, 1.3)],     # soft zoom out
    11.17: [(11.17, 1.12, 360, 600, 0), (11.19, 1.0, 360, 600, 1.2),
            (13.66, 1.15, 360, 560, 0), (13.68, 1.2, 360, 560, 2.4)],
    16.07: [(16.07, 1.0, 360, 600, 0), (16.09, 1.05, 360, 600, 2.4),
            (18.5, 1.45, 520, 700, 0), (18.52, 1.5, 520, 700, 1.2), (19.8, 1.0, 360, 600, 0.6)],
    21.33: [(21.33, 1.1, 360, 560, 0), (21.35, 1.0, 360, 560, 1.0),
            (24.2, 1.1, 360, 560, 0), (24.22, 1.14, 360, 560, 2.5)],
    29.70: [(29.70, 1.18, 360, 600, 0), (29.72, 1.0, 360, 600, 1.6)],
    44.30: [(44.30, 1.0, 360, 600, 0), (44.32, 1.1, 360, 620, 2.4)],
}

def scene_start(t):
    for a, b in SCENES:
        if a <= t < b: return a
    return None

def in_scene(t):
    return any(a <= t < b for a, b in SCENES)

def scene_frame(fr, t):
    """Draw the full-screen 2D scene for time t (if any). Returns True if drawn."""
    for a, b in SCENES:
        if a <= t < b:
            break
    else:
        return False
    scene_bg(fr, t, a)
    lt = t - a
    if a == 0.0:  # HOOK (title drawn by overlay A)
        if t < 2.0:  # H1: kau + kawan
            draw_stick(fr, 230, 800, 1.7, PURP, "normal", arm=ease_out(prog(t, 0.3, 0.6)), t=t)
            draw_stick(fr, 490, 800, 1.7, GRN, "normal", t=t)
            paste(fr, label_img("KAU"), 230, 845, popin(t, 0.2), 1)
            paste(fr, label_img("KAWAN KORANG", bg=YEL), 490, 845, popin(t, 1.0), 1)
            bubble(fr, 330, 360, "hai bro!", popin(t, 0.4), 30)
        else:  # H2-H4: kawan lelaki, tengok dada, macam perempuan
            g = 0.85
            draw_bust(fr, 360, 575, 0.85, gyno=g, hl=prog(t, 4.6, 0.9))
            ground(fr)
            paste(fr, tag_img("LELAKI"), 360, 845, popin(t, 2.05), 1)
            if 3.0 <= t < 4.44:  # magnifier sweeping the body
                p = smooth(prog(t, 3.0, 1.3))
                mx, my = 250 + 160 * p, 700 - 70 * p
                d = ImageDraw.Draw(fr)
                d.line([P(mx + 38, my + 38), P(mx + 80, my + 80)], fill=INK, width=int(12 * S))
                d.ellipse(R(mx - 52, my - 52, mx + 52, my + 52), outline=INK, width=int(8 * S))
            if t >= 4.44:
                paste(fr, label_img("dada", fg=WHITE, bg=INK, size=20, outline=INK), 250, 620, popin(t, 4.5), 1)
                paste(fr, label_img("puting", fg=INK, bg=YEL, size=20), 470, 720, popin(t, 5.3), 1)
            if t >= 6.04:
                bubble(fr, 500, 380, "?!", popin(t, 6.1), 46)
    elif a == 11.17:  # S1: istilah perubatan -> GINEKOMASTIA
        paste(fr, tag_img("FITFIRST · ISTILAH PERUBATAN"), 360, 90, popin(t, a), 1)
        paste(fr, heading_img([[("gejala ni dipanggil", None)]], size=40), 360, 160, popin(t, a + 0.05), 1)
        paste(fr, heading_img([[("GINEKOMASTIA", YEL)]], size=62), 360, 232, popin(t, 12.45), 1)
        paste(fr, label_img("(gynecomastia)", size=20, outline=CREAM, bg=CREAM), 360, 292, 1, fade(t, 12.7, 16.2))
        breathe = 1 + 0.012 * math.sin(lt * 3)
        draw_bust(fr, 360, 575, 0.85 * breathe, gyno=0.8, hl=prog(t, 12.5, 0.7))
        ground(fr)
        bubble(fr, 520, 330, "apa tu?", popin(t, 13.66), 34)
    elif a == 16.07:  # S2: normal vs ginekomastia
        paste(fr, heading_img([[("tisu payudara lelaki", None)]], size=40), 360, 150, popin(t, a), 1)
        paste(fr, heading_img([[("MEMBESAR", YEL)]], size=56), 360, 220, popin(t, 17.6), 1)
        g = ease_out(prog(t, 16.6, 1.8))
        draw_bust(fr, 200, 560, 0.72)
        draw_bust(fr, 520, 560, 0.72, gyno=g, hl=prog(t, 18.5, 0.6))
        ground(fr)
        paste(fr, label_img("NORMAL"), 200, 845, popin(t, 16.3), 1)
        paste(fr, label_img("GINEKOMASTIA", fg=INK, bg=YEL), 520, 845, popin(t, 16.6), 1)
        if t > 18.5:
            paste(fr, label_img("tak normal ▲", fg=WHITE, bg=RED, size=22, outline=RED), 520, 340,
                  popin(t, 18.5), 1)
    elif a == 21.33:  # S3: hormon tak seimbang
        paste(fr, tag_img("PUNCANYA"), 360, 90, popin(t, a), 1)
        paste(fr, heading_img([[("hormon", None), ("TAK SEIMBANG", YEL)]], size=46), 360, 165, popin(t, a + 0.05), 1)
        e_up = ease_out(prog(t, 21.7, 0.7))
        t_dn = ease_out(prog(t, 24.2, 0.7))
        wob = math.sin(lt * 4) * 2.5 * (1 - prog(t, a, 1.8))
        pulse = math.exp(-6 * max(0, t - 26.08)) if t > 26.08 else 0
        (ex, ey), (tx, ty) = seesaw(fr, 360, 560, e_up, t_dn, wob, pulse)
        paste(fr, label_img("ESTROGEN ▲", fg=WHITE, bg=PINK, outline=PINK), 170, 720, popin(t, 21.6), 1)
        paste(fr, label_img("TESTOSTERON ▼", fg=WHITE, bg=BLUE, outline=BLUE), 540, 720, popin(t, 23.9), 1)
        paste(fr, label_img("hormon wanita", size=18, bg=CREAM, outline=CREAM), 170, 765, 1, fade(t, 22.5, 27))
        paste(fr, label_img("hormon lelaki", size=18, bg=CREAM, outline=CREAM), 540, 765, 1, fade(t, 26.0, 27))
    elif a == 29.70:  # S4: ada ubat tak? (heading drawn by overlay E)
        draw_stick(fr, 360, 800, 1.6, PURP, "confused", arm=0.0, t=t)
        bubble(fr, 470, 400, "?", popin(t, 29.9), 54)
        bubble(fr, 250, 450, "?", popin(t, 30.3), 40)
        paste(fr, pill_img(0.7), 360 + 150, 560 - 8 * math.sin(lt * 2.2), popin(t, 30.0), 1, rot=25)
    elif a == 44.30:  # S5: pembedahan (heading drawn by overlay G)
        hospital(fr, 250, 800, popin(t, 44.3))
        draw_stick(fr, 520, 800, 1.5, (150, 210, 220), "normal", arm=ease_out(prog(t, 44.6, 0.4)), t=t, mask=True)
        paste(fr, label_img("DOKTOR PAKAR", size=20), 520, 840, popin(t, 44.8), 1)
    return True

# ---------- captions (dark pill, keyword in yellow) ----------
CAPS = json.load(open("captions.json"))
KEYS = {"ginekomastia", "estrogen", "testosteron", "rm10,000", "tak", "ada", "pembedahan",
        "hormon", "lelaki", "perempuan", "ubat"}

def caption_img(text):
    k = ("C", text)
    if k in _lc: return _lc[k]
    f = font(32)
    sp = 10 * S
    words = text.split()
    lines, cur = [], []
    for w in words:
        test = cur + [w]
        wl = sum(f.getlength(x) for x in test) + sp * (len(test) - 1)
        if cur and wl > 560 * S:
            lines.append(cur); cur = [w]
        else:
            cur = test
    lines.append(cur)
    lh = int(44 * S)
    ws = [sum(f.getlength(x) for x in ln) + sp * (len(ln) - 1) for ln in lines]
    pw, ph = int(max(ws) + 44 * S), int(lh * len(lines) + 24 * S)
    im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, pw - 1, ph - 1], int(14 * S), fill=(38, 38, 44, 235))
    for li, ln in enumerate(lines):
        x = (pw - ws[li]) / 2
        for w in ln:
            col = YEL if w.lower().strip(",.?!:") in KEYS else WHITE
            d.text((x, 12 * S + li * lh), w, font=f, fill=col)
            x += f.getlength(w) + sp
    _lc[k] = im
    return im

# ---------- overlays on talking-head parts ----------
def overlay(fr, t):
    scene = in_scene(t)
    ov = not scene  # headings over video get white outlined text

    # A. hook
    if t < 4.44 or 6.04 <= t < 8.26:  # hidden during the chest zoom, re-pops after
        t0 = 0.15 if t < 4.44 else 6.04
        paste(fr, heading_img([[("lelaki ada puting", None)]], ov, 46), 360, 150, popin(t, t0), 1)
        paste(fr, heading_img([[("MACAM PEREMPUAN?", YEL)]], ov, 50), 360, 225, popin(t, t0 + 0.3), 1)

    # E. ada ubat tak? (29.64-36.95) - heading shared with scene S4
    a = fade(t, 29.64, 36.95)
    if a > 0:
        paste(fr, heading_img([[("ada", None), ("UBAT", YEL), ("tak?", None)]], ov, 56), 360, 160, popin(t, 29.64), a)
        if not scene:
            paste(fr, pill_img(0.8), 300, 280, popin(t, 31.9), a, rot=20 + math.sin(t * 1.8) * 6)
            paste(fr, heading_img([[("?", PURP)]], True, 60), 450, 275 - abs(math.sin(t * 2.4)) * 10, popin(t, 32.0), a)

    # F. ubat tradisional? (37.0-42.9)
    a = fade(t, 37.0, 42.9)
    if a > 0:
        paste(fr, heading_img([[("ubat", None), ("TRADISIONAL?", RED)]], True, 50), 360, 155, popin(t, 37.0), a)
        paste(fr, pill_img(0.9), 360, 285, 1.0, a, rot=20)
        if a > 0.5: draw_x(fr, 360, 285, 62, smooth(prog(t, 37.5, 0.6)))
        a2 = fade(t, 40.1, 42.9)
        paste(fr, label_img("tak terbukti mengecutkan tisu", fg=WHITE, bg=INK, size=26, outline=INK), 360, 410, 1, a2)
        paste(fr, label_img("*kes awal / remaja: boleh hilang sendiri / ubat doktor", fg=INK, bg=WHITE, size=17,
                            outline=WHITE), 360, 460, 1, a2)

    # G. kes lama: pembedahan (42.9-46.73, shared with scene S5) + kos (46.16-49.95)
    a = fade(t, 42.9, 46.73, 0.2, 0.15)
    if a > 0:
        paste(fr, tag_img("KES LAMA", GRN), 360, 95, popin(t, 42.9), a)
        paste(fr, heading_img([[("biasanya perlu", None)], [("PEMBEDAHAN", GRN)]], ov, 48), 360, 200, popin(t, 43.0), a)
    a = fade(t, 46.73, 49.95, 0.15)
    if a > 0:
        v = int(10000 * ease_out(prog(t, 46.8, 2.2)) // 100 * 100)
        paste(fr, heading_img([[("anggaran kos dari", None)]], True, 36), 360, 140, popin(t, 46.73), a)
        bump = 1 + 0.15 * math.exp(-8 * max(0, t - 49.0)) * (t > 49.0)
        paste(fr, heading_img([[(f"RM{v:,}", YEL)]], True, 72), 360, 230, bump * popin(t, 46.8), a)
        paste(fr, label_img("*bergantung pada hospital", fg=INK, bg=WHITE, size=18, outline=WHITE), 360, 315, 1, fade(t, 47.2, 49.95))

    # H. recap (53.0-60.4)
    a = fade(t, 53.0, 60.4)
    if a > 0:
        paste(fr, tag_img("RINGKASNYA"), 360, 95, popin(t, 53.0), a)
        paste(fr, heading_img([[("ESTROGEN ▲", PINK)]], True, 44), 360, 165, popin(t, 56.3), a)
        paste(fr, heading_img([[(">", None)]], True, 44), 360, 225, popin(t, 58.3), a)
        paste(fr, heading_img([[("TESTOSTERON ▼", BLUE)]], True, 44), 360, 285, popin(t, 58.6), a)
        paste(fr, heading_img([[("=", None), ("GINEKOMASTIA", YEL)]], True, 46), 360, 360, popin(t, 59.4), a)

    # I. outro
    if t >= 62.85:
        paste(fr, heading_img([[("SAMPAI JUMPA!", YEL)]], True, 54), 360, 160, popin(t, 62.85), 1, rot=math.sin(t * 10) * 2)
        paste(fr, tag_img("Follow untuk tips kesihatan"), 360, 240, popin(t, 63.05), 1)

    # captions
    for c0, c1, txt in CAPS:
        if c0 <= t < c1:
            sc = 0.95 + 0.05 * smooth(prog(t, c0, 0.2))
            paste(fr, caption_img(txt), 360, 1000 if not scene else 960, sc, 1)
            break

def draw_frame(t, base=None):
    """base: PIL RGB video frame (W x H) or None (stills)."""
    a = scene_start(t)
    if a is not None:
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        scene_frame(layer, t)
        fr = apply_cam(layer, *cam_state(SCAM[a], t))
    else:
        if base is None:
            fr = Image.new("RGBA", (W, H), (90, 90, 90, 255))
        else:
            z = cam_state(VCAM, t) if t >= VCAM[0][0] else (1.0, 360, 400)
            fr = apply_cam(base, *z).convert("RGBA")
    overlay(fr, t)
    if not FINAL:
        d = ImageDraw.Draw(fr)
        d.rounded_rectangle(R(10, 10, 140, 42), int(8 * S), fill=(200, 0, 0, 210))
        d.text(P(75, 26), "ROUGH CUT", font=font(18), fill=WHITE, anchor="mm")
    return fr

# ---------- SFX ----------
SR = 48000
def env(n, a=0.005, r=0.2):
    t = np.arange(n) / SR
    return np.minimum(1, t / a) * np.exp(-t / r)
def s_pop():
    n = int(0.12 * SR); t = np.arange(n) / SR
    f = 900 * np.exp(-t * 30) + 300
    return 0.45 * np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.002, 0.03)
def s_whoosh(d=0.4):
    n = int(d * SR); x = np.random.default_rng(1).standard_normal(n)
    y = np.convolve(x, np.ones(12) / 12, "same")
    return 0.32 * y * np.sin(np.pi * np.arange(n) / n) ** 2
def s_ding(f0=1320, d=0.9):
    n = int(d * SR); t = np.arange(n) / SR
    y = np.sin(2 * np.pi * f0 * t) + 0.4 * np.sin(2 * np.pi * f0 * 2.01 * t) + 0.2 * np.sin(2 * np.pi * f0 * 3 * t)
    return 0.22 * y * env(n, 0.002, 0.25)
def s_buzz(d=0.4):
    n = int(d * SR); t = np.arange(n) / SR
    y = np.sign(np.sin(2 * np.pi * 140 * t)) * 0.6 + np.sin(2 * np.pi * 147 * t) * 0.4
    return 0.15 * y * np.minimum(1, (d - t) / 0.05)
def s_slide(up=True, d=0.35):
    n = int(d * SR); t = np.arange(n) / SR
    f = (400 + 600 * t / d) if up else (1000 - 600 * t / d)
    return 0.2 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t / d)
def s_tick():
    n = int(0.03 * SR); t = np.arange(n) / SR
    return 0.1 * np.sin(2 * np.pi * 2400 * t) * env(n, 0.001, 0.008)
def s_cash():
    return np.concatenate([s_ding(2093, 0.6)[: int(0.08 * SR)], s_ding(2637, 0.8)]) * 1.1
def s_scribble(d=0.6):
    n = int(d * SR); x = np.random.default_rng(3).standard_normal(n)
    y = np.convolve(x, [1, -1], "same") * (0.5 + 0.5 * np.sin(2 * np.pi * 9 * np.arange(n) / SR)) ** 2
    return 0.05 * y * np.sin(np.pi * np.arange(n) / n)

SFX = [
    (0.0, s_whoosh()), (0.15, s_pop()), (0.5, s_pop()), (0.4, s_pop()),
    (1.95, s_whoosh(0.3)), (2.05, s_pop()), (3.0, s_whoosh(0.5)), (4.44, s_whoosh(0.3)), (4.6, s_scribble(0.8)),
    (5.3, s_pop()), (6.04, s_whoosh(0.4)), (6.1, s_ding(1046, 0.6)), (8.16, s_whoosh(0.3)),
    (11.07, s_whoosh()), (12.45, s_ding()), (12.5, s_scribble()), (13.66, s_pop()),
    (15.97, s_whoosh()), (16.3, s_pop()), (16.6, s_pop()), (17.6, s_pop()), (18.5, s_scribble(0.5)),
    (21.23, s_whoosh()), (21.7, s_slide(True)), (24.2, s_slide(False)), (26.08, s_pop()),
    (26.67, s_whoosh(0.3)),
    (29.6, s_whoosh()), (29.9, s_pop()), (30.3, s_pop()), (31.8, s_whoosh(0.3)),
    (37.0, s_pop()), (37.5, s_buzz()), (40.1, s_pop()),
    (42.9, s_pop()), (44.2, s_whoosh()), (44.6, s_ding(1568, 0.7)), (46.63, s_whoosh(0.3)),
    (49.0, s_cash()),
    (53.0, s_whoosh()), (56.3, s_pop()), (58.6, s_pop()), (59.4, s_ding()),
    (62.85, s_pop()),
] + [(46.8 + i * 0.11, s_tick()) for i in range(20)]

def build_sfx(path):
    n = int((DUR + 1) * SR)
    buf = np.zeros(n)
    for t0, clip in SFX:
        i = int(t0 * SR); j = min(n, i + len(clip))
        buf[i:j] += clip[: j - i]
    st = (np.stack([np.clip(buf, -1, 1)] * 2, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(st.tobytes())

def main():
    build_sfx("sfx.wav")
    vq = (["-c:v", "libx264", "-preset", "slow", "-crf", "18"] if FINAL
          else ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "30"])
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", SRC, "-vf", f"fps={FPS},scale={W}:{H}",
                            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    cmd = ["ffmpeg", "-v", "error", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", SRC, "-i", "sfx.wav", "-filter_complex",
           f"[2:a]volume=0.8[sa];[1:a][sa]amix=inputs=2:duration=first:normalize=0[a]",
           "-map", "0:v", "-map", "[a]", *vq, "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-t", f"{DUR}", "-movflags", "+faststart", OUT]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    nfr = int(DUR * FPS) + 1
    for i in range(nfr):
        raw = dec.stdout.read(W * H * 3)
        base = Image.frombytes("RGB", (W, H), raw) if len(raw) == W * H * 3 else None
        p.stdin.write(draw_frame(i / FPS, base).tobytes())
        if i % 600 == 0: print(f"frame {i}/{nfr}", flush=True)
    p.stdin.close(); p.wait(); dec.kill()
    print("done", OUT, p.returncode)

if __name__ == "__main__":
    if "--still" in sys.argv:
        for t in sys.argv[sys.argv.index("--still") + 1:]:
            draw_frame(float(t)).save(f"still_{t}.png")
    else:
        main()
