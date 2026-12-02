"""Rough-cut builder: draws 2D overlays + captions per frame with Pillow,
synthesises light SFX with numpy, and pipes everything to FFmpeg.

Usage: python3 build.py [--final]
  default  -> rough_cut.mp4  (720x1280, ultrafast, "ROUGH CUT" label)
  --final  -> final.mp4      (1080x1920, delivery quality, no label)
"""
import json, math, subprocess, sys, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FINAL = "--final" in sys.argv
W, H = (1080, 1920) if FINAL else (720, 1280)
S = W / 720  # scale factor for all coordinates (designed at 720 wide)
FPS = 30
DUR = 63.878
SRC = "src/input.mp4"
OUT = "final.mp4" if FINAL else "rough_cut.mp4"

FB = "/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf"
FS = "/usr/share/fonts/opentype/inter/Inter-Bold.otf"
_fc = {}
def font(size, path=FB):
    k = (path, int(size * S))
    if k not in _fc:
        _fc[k] = ImageFont.truetype(path, int(size * S))
    return _fc[k]

PINK = (255, 92, 168)
BLUE = (64, 156, 255)
YEL = (255, 214, 0)
RED = (240, 60, 60)
GRN = (40, 200, 110)
WHITE = (255, 255, 255)
DARK = (18, 18, 28)

# ---------- easing ----------
def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def prog(t, t0, d): return clamp((t - t0) / d)
def ease_out(x): return 1 - (1 - x) ** 3
def ease_back(x, s=1.70158):
    x -= 1
    return x * x * ((s + 1) * x + s) + 1
def fade(t, t0, t1, fi=0.2, fo=0.25):
    """alpha 0..1 for an element visible t0..t1"""
    if t < t0 or t > t1: return 0.0
    return min(prog(t, t0, fi), 1 - prog(t, t1 - fo, fo))

# ---------- reusable layers ----------
_lc = {}
def text_card(text, size, fg=WHITE, bg=None, stroke=0, pad=(22, 12), radius=18, fpath=FB):
    k = (text, size, fg, bg, stroke, pad, radius, fpath)
    if k in _lc: return _lc[k]
    f = font(size, fpath)
    l, t_, r, b = f.getbbox(text, stroke_width=int(stroke * S))
    tw, th = r - l, b - t_
    px, py = int(pad[0] * S), int(pad[1] * S)
    im = Image.new("RGBA", (tw + 2 * px, th + 2 * py), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if bg:
        d.rounded_rectangle([0, 0, im.width - 1, im.height - 1], int(radius * S), fill=bg)
    d.text((px - l, py - t_), text, font=f, fill=fg,
           stroke_width=int(stroke * S), stroke_fill=(0, 0, 0))
    _lc[k] = im
    return im

def paste(frame, layer, cx, cy, scale=1.0, alpha=1.0, rot=0.0):
    if alpha <= 0.01 or scale <= 0.01: return
    im = layer
    if rot: im = im.rotate(rot, resample=Image.BICUBIC, expand=True)
    if abs(scale - 1) > 0.01:
        im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.BILINEAR)
    if alpha < 0.99:
        a = im.getchannel("A").point(lambda v: int(v * alpha))
        im = im.copy(); im.putalpha(a)
    frame.alpha_composite(im, (int(cx * S - im.width / 2), int(cy * S - im.height / 2)))

def pop(t, t0, t1):
    """scale + alpha for a pop-in / fade-out element"""
    a = fade(t, t0, t1, 0.12, 0.25)
    sc = ease_back(prog(t, t0, 0.35)) if t < t0 + 0.35 else 1.0
    return max(sc, 0.0), a

# ---------- captions ----------
CAPS = json.load(open("captions.json"))
KEY = {"GINEKOMASTIA.", "ginekomastia?", "Ginekomastia", "ginekomastia,", "ginekomastia.",
       "ginekomastia", "estrogen", "testosteron,", "testosteron.", "RM10,000.", "tak", "ada.",
       "pembedahan", "hormon", "lelaki", "perempuan"}

def caption_layer(text, t, t0):
    """Word-by-word reveal, keywords in yellow."""
    f = font(40)
    words = text.split()
    # wrap to max width
    lines, cur = [], []
    maxw = 640 * S
    for w in words:
        test = " ".join(cur + [w])
        if cur and f.getlength(test) + 6 * S * len(cur) > maxw:
            lines.append(cur); cur = [w]
        else:
            cur.append(w)
    lines.append(cur)
    lh = int(52 * S)
    im = Image.new("RGBA", (W, lh * len(lines) + int(20 * S)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    n_show = len(words)  # all words visible; current-ish word pops
    idx = 0
    for li, ln in enumerate(lines):
        lw = sum(f.getlength(w) for w in ln) + 16 * S * (len(ln) - 1)
        x = (W - lw) / 2
        for w in ln:
            col = YEL if w.strip(",.?!:") in {k.strip(",.?!:") for k in KEY} else WHITE
            d.text((x, li * lh + 8 * S), w, font=f, fill=col,
                   stroke_width=int(5 * S), stroke_fill=(0, 0, 0))
            x += f.getlength(w) + 16 * S
            idx += 1
    return im

# ---------- 2D animation pieces ----------
def draw_seesaw(fr, t):
    """Hormone balance: estrogen up, testosterone down (18.8 - 26.95)."""
    t0, t1 = 18.8, 26.95
    a = fade(t, t0, t1, 0.3, 0.3)
    if a <= 0: return
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx, cy = 360 * S, 330 * S
    # panel
    d.rounded_rectangle([cx - 320 * S, cy - 230 * S, cx + 320 * S, cy + 150 * S], int(30 * S),
                        fill=(15, 15, 30, 205), outline=(255, 255, 255, 60), width=int(2 * S))
    d.text((cx, cy - 195 * S), "KETIDAKSEIMBANGAN HORMON", font=font(30), fill=YEL, anchor="mm")
    # state over time
    e_up = ease_out(prog(t, 21.4, 0.6))     # estrogen grows
    t_dn = ease_out(prog(t, 23.9, 0.6))     # testosterone shrinks
    wobble = math.sin((t - t0) * 9) * 3 * (1 - prog(t, t0, 1.2))
    tilt = math.radians(e_up * 9 + t_dn * 9 + wobble)  # +ve = left (estrogen) side goes down
    L = 230 * S
    # fulcrum
    d.polygon([(cx, cy + 10 * S), (cx - 40 * S, cy + 90 * S), (cx + 40 * S, cy + 90 * S)], fill=(200, 200, 210))
    lx, ly = cx - L * math.cos(tilt), cy + 10 * S + L * math.sin(tilt)
    rx, ry = cx + L * math.cos(tilt), cy + 10 * S - L * math.sin(tilt)
    d.line([(lx, ly), (rx, ry)], fill=WHITE, width=int(10 * S))
    re = (52 + 26 * e_up) * S
    rt = (52 - 18 * t_dn) * S
    d.ellipse([lx - re, ly - 2 * re, lx + re, ly], fill=PINK, outline=WHITE, width=int(4 * S))
    d.ellipse([rx - rt, ry - 2 * rt, rx + rt, ry], fill=BLUE, outline=WHITE, width=int(4 * S))
    d.text((lx, ly - re), "E", font=font(46 * (re / (52 * S))), fill=WHITE, anchor="mm")
    d.text((rx, ry - rt), "T", font=font(46 * (rt / (52 * S))), fill=WHITE, anchor="mm")
    d.text((cx - 190 * S, cy + 120 * S), "ESTROGEN", font=font(28), fill=PINK, anchor="mm")
    d.text((cx + 190 * S, cy + 120 * S), "TESTOSTERON", font=font(28), fill=BLUE, anchor="mm")
    # arrows
    if e_up > 0:
        ay = cy - 60 * S - 14 * S * math.sin(t * 8)
        d.text((cx - 70 * S, ay), "▲", font=font(44), fill=PINK, anchor="mm")
    if t_dn > 0:
        ay = cy - 60 * S + 14 * S * math.sin(t * 8)
        d.text((cx + 70 * S, ay), "▼", font=font(44), fill=BLUE, anchor="mm")
    if a < 1:
        layer.putalpha(layer.getchannel("A").point(lambda v: int(v * a)))
    fr.alpha_composite(layer)

def pill_layer():
    k = "pill"
    if k in _lc: return _lc[k]
    w, h = int(220 * S), int(90 * S)
    im = Image.new("RGBA", (w + 8, h + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([4, 4, w, h], h // 2, fill=WHITE)
    d.rounded_rectangle([4, 4, w // 2, h], h // 2, fill=(255, 120, 80))
    d.rectangle([w // 4, 4, w // 2, h], fill=(255, 120, 80))
    d.rounded_rectangle([4, 4, w, h], h // 2, outline=DARK, width=int(5 * S))
    d.line([(w // 2, 4), (w // 2, h)], fill=DARK, width=int(4 * S))
    _lc[k] = im
    return im

def draw_x(fr, cx, cy, size, p, col=RED, width=18):
    d = ImageDraw.Draw(fr)
    s = size * S
    cx, cy = cx * S, cy * S
    p1 = clamp(p * 2); p2 = clamp(p * 2 - 1)
    if p1 > 0:
        d.line([(cx - s, cy - s), (cx - s + 2 * s * p1, cy - s + 2 * s * p1)], fill=col, width=int(width * S))
    if p2 > 0:
        d.line([(cx + s, cy - s), (cx + s - 2 * s * p2, cy - s + 2 * s * p2)], fill=col, width=int(width * S))

def draw_check(d, cx, cy, s, p, col=GRN, width=16):
    pts = [(cx - s, cy), (cx - s * 0.3, cy + s * 0.7), (cx + s, cy - s * 0.8)]
    pts = [(x * S, y * S) for x, y in pts]
    seg1 = clamp(p * 2); seg2 = clamp(p * 2 - 1)
    if seg1 > 0:
        d.line([pts[0], (pts[0][0] + (pts[1][0] - pts[0][0]) * seg1, pts[0][1] + (pts[1][1] - pts[0][1]) * seg1)],
               fill=col, width=int(width * S))
    if seg2 > 0:
        d.line([pts[1], (pts[1][0] + (pts[2][0] - pts[1][0]) * seg2, pts[1][1] + (pts[2][1] - pts[1][1]) * seg2)],
               fill=col, width=int(width * S))

def draw_frame(t):
    fr = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(fr)

    # A. Hook heading 0.2-3.0
    sc, a = pop(t, 0.2, 3.0)
    paste(fr, text_card("LELAKI ADA PUTING", 44, DARK, YEL), 360, 150, sc, a, rot=-3)
    sc2, a2 = pop(t, 0.5, 3.0)
    paste(fr, text_card("MACAM PEREMPUAN?!", 44, WHITE, PINK), 360, 225, sc2, a2, rot=2)

    # B. Term title 11.6-15.3 (over anatomy B-roll)
    sc, a = pop(t, 11.6, 15.3)
    paste(fr, text_card("GINEKOMASTIA", 64, WHITE, (230, 50, 120), stroke=0, pad=(30, 16)), 360, 160, sc, a)
    paste(fr, text_card("(Gynecomastia)", 30, DARK, WHITE, pad=(16, 8)), 360, 238, 1.0,
          fade(t, 12.0, 15.3) * 1.0)

    # C. Definition tag 15.4-18.8 (gym B-roll)
    sc, a = pop(t, 16.4, 18.8)
    paste(fr, text_card("TISU PAYUDARA LELAKI", 38, WHITE, (20, 20, 35, 220)), 360, 150, sc, a)
    bob = math.sin(t * 7) * 6
    paste(fr, text_card("MEMBESAR  ▲", 46, DARK, YEL), 360, 222 + bob, sc, a)

    # D. Hormone seesaw 18.8-26.95
    draw_seesaw(fr, t)

    # E. "Ada ubat?" 29.6-36.95
    a = fade(t, 29.6, 36.95)
    if a > 0:
        sc = ease_back(prog(t, 29.6, 0.4))
        paste(fr, text_card("ADA UBAT TAK?", 52, WHITE, (40, 110, 255)), 360, 150, sc, a)
        rot = math.sin(t * 3) * 12
        paste(fr, pill_layer(), 300, 275, sc, a, rot=rot + 20)
        q = text_card("?", 120, YEL, stroke=6, pad=(4, 0))
        paste(fr, q, 470, 270 - abs(math.sin(t * 4)) * 25, sc, a)

    # F. Jawapan: tak ada 37.0-42.9
    a = fade(t, 37.0, 42.9)
    if a > 0:
        sc = ease_back(prog(t, 37.0, 0.35))
        paste(fr, text_card("UBAT TRADISIONAL?", 46, WHITE, RED), 360, 150, sc, a)
        paste(fr, pill_layer(), 360, 280, 1.0, a, rot=20)
        if a > 0.5:
            draw_x(fr, 360, 280, 70, prog(t, 37.5, 0.35))
        a2 = fade(t, 40.1, 42.9)
        paste(fr, text_card("Tak terbukti mengecutkan tisu", 32, WHITE, (20, 20, 35, 220)),
              360, 410, 1.0, a2)
        paste(fr, text_card("*Kes awal/remaja: boleh hilang sendiri / ubat doktor", 22, WHITE,
                            (20, 20, 35, 200), pad=(12, 6), fpath=FS), 360, 465, 1.0, a2)

    # G. Pembedahan + kos 42.9-49.95
    a = fade(t, 42.9, 49.95)
    if a > 0:
        sc = ease_back(prog(t, 42.9, 0.35))
        paste(fr, text_card("KES LAMA:", 34, DARK, WHITE, pad=(16, 8)), 360, 115, sc, a)
        paste(fr, text_card("BIASANYA PERLU PEMBEDAHAN", 40, WHITE, GRN), 360, 180, sc, a)
        if a > 0.5:
            draw_check(d, 360, 285, 50, prog(t, 44.2, 0.4))
        if t >= 46.16:
            v = int(10000 * ease_out(prog(t, 46.6, 2.6)) // 100 * 100)
            ca = fade(t, 46.16, 49.95, 0.15)
            paste(fr, text_card("Anggaran dari", 30, WHITE, (20, 20, 35, 220), pad=(14, 6)), 360, 360, 1, ca)
            bump = 1 + 0.15 * math.exp(-8 * max(0, t - 49.0)) * (t > 49.0)
            paste(fr, text_card(f"RM{v:,}", 72, YEL, stroke=6, pad=(10, 4)), 360, 430, bump, ca)
            paste(fr, text_card("*bergantung pada hospital", 22, WHITE, (20, 20, 35, 200),
                                pad=(12, 6), fpath=FS), 360, 495, 1, fade(t, 47.0, 49.95))

    # H. Recap formula 53.0-60.4
    a = fade(t, 53.0, 60.4)
    if a > 0:
        d0 = ease_back(prog(t, 53.0, 0.35))
        paste(fr, text_card("RINGKASNYA", 34, DARK, YEL, pad=(16, 8)), 360, 115, d0, a)
        paste(fr, text_card("ESTROGEN ▲", 44, WHITE, PINK), 360, 190,
              ease_back(prog(t, 56.3, 0.35)), fade(t, 56.3, 60.4))
        paste(fr, text_card(">", 50, WHITE, stroke=5, pad=(4, 0)), 360, 255, 1, fade(t, 58.3, 60.4))
        paste(fr, text_card("TESTOSTERON ▼", 44, WHITE, BLUE), 360, 320,
              ease_back(prog(t, 58.6, 0.35)), fade(t, 58.6, 60.4))
        paste(fr, text_card("= GINEKOMASTIA", 46, DARK, YEL), 360, 400,
              ease_back(prog(t, 59.4, 0.35)), fade(t, 59.4, 60.4, 0.12, 0.2))

    # I. Outro 62.85-end
    a = fade(t, 62.85, DUR + 1)
    if a > 0:
        sc = ease_back(prog(t, 62.85, 0.35))
        paste(fr, text_card("SAMPAI JUMPA!", 56, DARK, YEL), 360, 160, sc, a, rot=math.sin(t * 10) * 3)
        paste(fr, text_card("Follow untuk tips kesihatan", 30, WHITE, (20, 20, 35, 220)), 360, 240, sc, a)

    # Captions
    for c0, c1, txt in CAPS:
        if c0 <= t < c1:
            im = caption_layer(txt, t, c0)
            sc = 0.85 + 0.15 * ease_back(prog(t, c0, 0.18))
            paste(fr, im, 360, 900, sc, 1.0)
            break

    if not FINAL:
        d.rounded_rectangle([12, 12, 150, 46], 8, fill=(200, 0, 0, 200))
        d.text((81, 29), "ROUGH CUT", font=ImageFont.truetype(FB, 20), fill=WHITE, anchor="mm")
    return fr

# ---------- SFX ----------
SR = 48000
def env(n, a=0.005, r=0.2):
    t = np.arange(n) / SR
    e = np.minimum(1, t / a) * np.exp(-t / r)
    return e
def s_pop():
    n = int(0.12 * SR); t = np.arange(n) / SR
    f = 900 * np.exp(-t * 30) + 300
    return 0.5 * np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.002, 0.03)
def s_whoosh(d=0.45):
    n = int(d * SR); rng = np.random.default_rng(1)
    x = rng.standard_normal(n)
    # sweep lowpass via moving average of changing width
    out = np.zeros(n); k = 1; acc = 0.0
    y = np.convolve(x, np.ones(12) / 12, "same")
    shape = np.sin(np.pi * np.arange(n) / n) ** 2
    return 0.35 * y * shape
def s_ding(f0=1320, d=0.9):
    n = int(d * SR); t = np.arange(n) / SR
    y = np.sin(2 * np.pi * f0 * t) + 0.4 * np.sin(2 * np.pi * f0 * 2.01 * t) + 0.2 * np.sin(2 * np.pi * f0 * 3.0 * t)
    return 0.25 * y * env(n, 0.002, 0.25)
def s_buzz(d=0.45):
    n = int(d * SR); t = np.arange(n) / SR
    y = np.sign(np.sin(2 * np.pi * 140 * t)) * 0.6 + np.sin(2 * np.pi * 147 * t) * 0.4
    return 0.18 * y * np.minimum(1, (d - t) / 0.05)
def s_slide(up=True, d=0.35):
    n = int(d * SR); t = np.arange(n) / SR
    f = (400 + 600 * t / d) if up else (1000 - 600 * t / d)
    return 0.22 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t / d)
def s_tick():
    n = int(0.03 * SR); t = np.arange(n) / SR
    return 0.12 * np.sin(2 * np.pi * 2400 * t) * env(n, 0.001, 0.008)
def s_cash():
    return np.concatenate([s_ding(2093, 0.6)[: int(0.08 * SR)], s_ding(2637, 0.8)]) * 1.1

SFX = [
    (0.20, s_pop()), (0.50, s_pop()),
    (11.45, s_whoosh()), (11.65, s_ding()),
    (16.4, s_pop()),
    (18.6, s_whoosh()), (21.4, s_slide(True)), (23.9, s_slide(False)),
    (29.6, s_pop()),
    (37.0, s_pop()), (37.5, s_buzz()), (40.1, s_pop()),
    (42.9, s_whoosh()), (44.2, s_ding(1568, 0.7)),
    (49.0, s_cash()),
    (53.0, s_whoosh()), (56.3, s_pop()), (58.6, s_pop()), (59.4, s_ding()),
    (62.85, s_pop()),
] + [(46.6 + i * 0.12, s_tick()) for i in range(20)]
# caption pops are too busy; keep SFX sparse

def build_sfx(path):
    n = int((DUR + 1) * SR)
    buf = np.zeros(n)
    for t0, clip in SFX:
        i = int(t0 * SR); j = min(n, i + len(clip))
        buf[i:j] += clip[: j - i]
    buf = np.clip(buf, -1, 1)
    st = (np.stack([buf, buf], 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(st.tobytes())

def main():
    build_sfx("sfx.wav")
    vq = (["-c:v", "libx264", "-preset", "slow", "-crf", "18"] if FINAL
          else ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "30"])
    cmd = ["ffmpeg", "-v", "error", "-y",
           "-i", SRC,
           "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", "sfx.wav",
           "-filter_complex",
           f"[0:v]fps={FPS},scale={W}:{H}[b];[b][1:v]overlay=0:0:shortest=1[v];"
           f"[0:a]volume=1.0[va];[2:a]volume=0.8[sa];[va][sa]amix=inputs=2:duration=first:normalize=0[a]",
           "-map", "[v]", "-map", "[a]", *vq, "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-t", f"{DUR}", "-movflags", "+faststart", OUT]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    nfr = int(DUR * FPS) + 1
    for i in range(nfr):
        p.stdin.write(draw_frame(i / FPS).tobytes())
        if i % 300 == 0: print(f"frame {i}/{nfr}", flush=True)
    p.stdin.close(); p.wait()
    print("done", OUT, p.returncode)

if __name__ == "__main__":
    if "--still" in sys.argv:
        for t in sys.argv[sys.argv.index("--still") + 1:]:
            draw_frame(float(t)).save(f"still_{t}.png")
    else:
        main()
