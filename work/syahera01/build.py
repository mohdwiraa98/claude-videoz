"""Syahera Perfume #1 - "Tempat best beli perfume dekat Wangsa Maju" (v3, ~22 s).

Susunan sama untuk semua scene (ikut scene 1): latar kabur + footage dalam kad
penuh lebar di tengah, tajuk kotak kuning di atas, subtitle di bawah kad
(di atas kawasan caption/butang TikTok). Crossfade 0.35 s antara scene,
zoom perlahan berterusan. Audio = SFX sahaja (bunyi asal klip dibuang).

Usage: python3 build.py          -> rough_cut.mp4 (720x1280, label ROUGH CUT)
       python3 build.py --final  -> final.mp4     (1080x1920)
"""
import os, subprocess, sys, tempfile, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FINAL = "--final" in sys.argv
W, H = (1080, 1920) if FINAL else (720, 1280)
S = W / 720          # reka pada 720x1280
FPS = 30
XF = 0.35            # crossfade antara scene (s)
OUT = os.path.join(HERE, "final.mp4" if FINAL else "rough_cut.mp4")

# ---- HARGA: isi harga sebenar di sini, kemudian render semula ----
PRICES = [("10ML", "RM__"), ("30ML", "RM__"), ("50ML", "RM__")]

FX = "/usr/share/fonts/opentype/inter/Inter-Black.otf"
FB = "/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf"
_fc = {}
def font(sz, p=FX):
    k = (p, int(sz * S))
    if k not in _fc: _fc[k] = ImageFont.truetype(p, k[1])
    return _fc[k]

YEL, INK, WHITE, RED = (255, 214, 0), (20, 20, 22), (255, 255, 255), (230, 60, 60)

def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def prog(t, t0, d): return clamp((t - t0) / d)
def smooth(x): return x * x * (3 - 2 * x)
def ease_out(x): return 1 - (1 - x) ** 3

# ---- layout (unit reka 720x1280) ----
TITLE_Y, TITLE_STEP = 118, 66      # baris tajuk
CARD_Y, CARD_H = 300, 540          # kad footage (4:3 penuh lebar), habis di y=840
SUB_Y = 905                        # subtitle (~71% tinggi skrin, atas caption TikTok)

# ---------------- scenes ----------------
# src: "photo" / "pan" / (klip, mula_s); focus = (fx, fy) 0..1 untuk crop 4:3; zoom = (dari, ke)
SHOTS = [
    dict(d=3.0, src="photo", focus=(0.50, 0.55), zoom=(1.00, 1.16),
         title=[("TEMPAT BEST", YEL), ("BELI PERFUME", YEL), ("DEKAT WANGSA MAJU", RED)],
         badge="KORANG TAHU TAK?",
         vo="Orang Wangsa Maju, korang tahu tak kedai perfume ni?"),
    dict(d=3.8, src=("raw/8281.mp4", 4.4), focus=(0.5, 0.52), zoom=(1.00, 1.10),
         title=[("250+ BAU", YEL)],
         vo="Dalam ni ada lebih 250 bau, boleh cium dulu sebelum beli."),
    dict(d=4.2, src=("raw/8506.mp4", 0.3), focus=(0.5, 0.48), zoom=(1.04, 1.12),
         title=[("SENTIASA RAMAI ORANG", YEL)],
         vo="Tengok la ramai orang. Bau macam perfume mahal, tapi harga..."),
    dict(d=4.8, src=("raw/8670.mp4", 0.2), focus=(0.5, 0.55), zoom=(1.00, 1.10),
         title=[("HARGA IKUT SAIZ", YEL)], prices=True,
         vo="Harga ikut saiz je. " + ", ".join(f"{s.lower()} {p}" for s, p in PRICES) + "."),
    dict(d=3.0, src="pan", focus=None, zoom=None,
         title=[("DESA MELAWATI", YEL), ("DEKAT JE DGN WANGSA MAJU", WHITE)], pin=True,
         vo="Dekat Desa Melawati je, tak jauh pun."),
    dict(d=3.6, src=("raw/8670.mp4", 9.6), focus=(0.5, 0.5), zoom=(1.06, 1.0),
         title=[("MANIS ATAU FRESH?", YEL), ("KOMEN + SHARE KAT KAWAN", WHITE)],
         vo="Share kat member yang suka perfume. Korang suka manis ke fresh?"),
]
t = 0.0
for sh in SHOTS: sh["t0"] = t; t += sh["d"]; sh["t1"] = t
DUR = t

# ---------------- sources ----------------
shop = Image.open(os.path.join(HERE, "src/kedai.jpg")).convert("RGB")
CW, CH = W, int(CARD_H * S)
_frames = {}
def clip_img(src, lt, d):
    path, start = src
    if src not in _frames:
        tmp = tempfile.mkdtemp()
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-i", os.path.join(HERE, "src", path),
                        "-frames:v", str(int(d * FPS) + 2), "-an",
                        "-vf", f"fps={FPS},scale=1080:1920", "-q:v", "2", os.path.join(tmp, "%04d.jpg")])
        _frames[src] = sorted(os.path.join(tmp, f) for f in os.listdir(tmp))
    fr = _frames[src]
    return Image.open(fr[min(int(lt * FPS), len(fr) - 1)]).convert("RGB")

def crop_card(img, focus, z):
    """crop 4:3 dari img dengan zoom z, fokus (fx,fy), resize ke saiz kad."""
    ar = CW / CH
    cw = min(img.width, img.height * ar) / z; ch = cw / ar
    x0 = clamp(focus[0] * img.width - cw / 2, 0, img.width - cw)
    y0 = clamp(focus[1] * img.height - ch / 2, 0, img.height - ch)
    return img.resize((CW, CH), Image.BICUBIC, box=(x0, y0, x0 + cw, y0 + ch))

def card_for(sh, lt):
    p = smooth(prog(lt, 0, sh["d"]))
    if sh["src"] == "pan":   # pan kiri->kanan sepanjang signboard
        ch = shop.height * 0.62; cw = ch * CW / CH
        x0 = 40 + (shop.width - cw - 80) * p
        return shop.resize((CW, CH), Image.BICUBIC, box=(x0, 150, x0 + cw, 150 + ch))
    z = sh["zoom"][0] + (sh["zoom"][1] - sh["zoom"][0]) * p
    img = shop if sh["src"] == "photo" else clip_img(sh["src"], lt, sh["d"])
    return crop_card(img, sh["focus"], z)

def background(card):
    small = card.resize((max(1, W // 12), max(1, int(H / 12))), Image.BILINEAR)
    b = small.filter(ImageFilter.GaussianBlur(2.5)).resize((W, H), Image.BILINEAR)
    return Image.blend(b, Image.new("RGB", (W, H), (0, 0, 0)), 0.5)

# ---------------- overlays ----------------
def box_text(img, cx, cy, text, col, size, a, txt_col=None):
    if a <= 0: return
    e = ease_out(a); f = font(size)
    lay = Image.new("RGBA", img.size, (0, 0, 0, 0)); ld = ImageDraw.Draw(lay)
    tw = ld.textlength(text, font=f); pad = 16 * S; h = size * S * 1.38
    cy = cy + (1 - e) * 18 * S
    r = (cx - tw / 2 - pad, cy - h / 2, cx + tw / 2 + pad, cy + h / 2)
    ld.rounded_rectangle((r[0] + 5 * S, r[1] + 5 * S, r[2] + 5 * S, r[3] + 5 * S), 10 * S, fill=(0, 0, 0, 140))
    ld.rounded_rectangle(r, 10 * S, fill=col + (255,))
    tc = txt_col or (WHITE if col == RED else INK)
    ld.text((cx, cy + 1.5 * S), text, font=f, fill=tc + (255,), anchor="mm")
    if e < 1: lay.putalpha(lay.getchannel("A").point(lambda v: int(v * e)))
    img.alpha_composite(lay)

def subtitle(img, text):
    """Putih tebal + outline hitam (gaya caption TikTok), lebar maks 560 unit."""
    d = ImageDraw.Draw(img); f = font(30); maxw = 560 * S
    words, lines, cur = text.split(), [], ""
    for w_ in words:
        if cur and d.textlength(cur + " " + w_, font=f) > maxw: lines.append(cur); cur = w_
        else: cur = (cur + " " + w_).strip()
    lines.append(cur)
    y = SUB_Y * S
    for l in lines:
        d.text((W / 2, y), l, font=f, fill=WHITE, anchor="mm", stroke_width=int(4 * S), stroke_fill=(0, 0, 0))
        y += 42 * S

def pin_icon(img, x, y, a):
    if a <= 0: return
    d = ImageDraw.Draw(img); r = 22 * S; yy = y - (1 - ease_out(a)) * 40 * S
    d.ellipse((x - r, yy - r, x + r, yy + r), fill=RED)
    d.polygon([(x - r * 0.8, yy + r * 0.5), (x + r * 0.8, yy + r * 0.5), (x, yy + r * 2.1)], fill=RED)
    d.ellipse((x - r * 0.4, yy - r * 0.4, x + r * 0.4, yy + r * 0.4), fill=WHITE)

def price_rows(img, lt):
    y0 = CARD_Y + 150
    for i, (sz, rm) in enumerate(PRICES):
        a = prog(lt, 0.6 + i * 0.7, 0.35)
        if a <= 0: continue
        cy = (y0 + i * 82) * S
        box_text(img, W / 2 - 92 * S, cy, sz, WHITE, 40, a)
        box_text(img, W / 2 + 92 * S, cy, rm, RED, 40, a)

def scene(i, lt):
    sh = SHOTS[i]
    card = card_for(sh, lt)
    img = background(card).convert("RGBA")
    img.paste(card, (0, int(CARD_Y * S)))
    for k, (txt, col) in enumerate(sh["title"]):
        sz = 46 if col != WHITE else 26
        y = TITLE_Y + (k * TITLE_STEP if col != WHITE else (k - 1) * TITLE_STEP + 58)
        box_text(img, W / 2, y * S, txt, col, sz, prog(lt, 0.1 + k * 0.15, 0.45))
    if sh.get("badge"):
        box_text(img, W / 2, (CARD_Y + CARD_H - 50) * S, sh["badge"], WHITE, 32, prog(lt, 0.9, 0.45))
    if sh.get("pin"): pin_icon(img, 112 * S, (TITLE_Y - 6) * S, prog(lt, 0.4, 0.45))
    if sh.get("prices"): price_rows(img, lt)
    subtitle(img, sh["vo"])
    return img

def frame(t):
    i = next(k for k, s in enumerate(SHOTS) if t < s["t1"] or k == len(SHOTS) - 1)
    sh = SHOTS[i]; img = scene(i, t - sh["t0"])
    if i + 1 < len(SHOTS) and t > sh["t1"] - XF:          # crossfade ke scene seterusnya
        a = smooth((t - (sh["t1"] - XF)) / XF)
        img = Image.blend(img, scene(i + 1, 0.0), a)
    if not FINAL:
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((16 * S, 16 * S, 150 * S, 50 * S), 8 * S, fill=RED)
        d.text((83 * S, 33 * S), "ROUGH CUT", font=font(16, FB), fill=WHITE, anchor="mm")
        d.text((W - 20 * S, 33 * S), f"{t:5.1f}s", font=font(16, FB), fill=WHITE, anchor="rm")
    return img.convert("RGB")

# ---------------- SFX (sahaja) ----------------
SR = 44100
def sfx_track():
    n = int(DUR * SR); a = np.zeros(n); rng = np.random.default_rng(1)
    def add(t, sig, g=1.0):
        i = int(t * SR); j = min(n, i + len(sig)); a[i:j] += g * sig[: j - i]
    def whoosh(d=0.45):
        m = int(d * SR); x = np.convolve(rng.standard_normal(m), np.ones(40) / 40, "same")
        return 0.45 * x * np.sin(np.linspace(0, np.pi, m)) ** 2
    def pop(f=900, d=0.09):
        tt = np.arange(int(d * SR)) / SR
        return 0.3 * np.sin(2 * np.pi * f * tt * (1 - tt * 3)) * np.exp(-tt * 40)
    def ding(f=1318):
        tt = np.arange(int(0.8 * SR)) / SR
        return 0.22 * (np.sin(2 * np.pi * f * tt) + 0.5 * np.sin(2 * np.pi * f * 1.5 * tt)) * np.exp(-tt * 5)
    for sh in SHOTS:
        if sh["t0"] > 0: add(sh["t0"] - XF, whoosh())
        for k in range(len(sh["title"])): add(sh["t0"] + 0.1 + k * 0.15, pop(800 + k * 150))
        if sh.get("badge"): add(sh["t0"] + 0.9, pop(1100))
        if sh.get("prices"):
            for k in range(len(PRICES)): add(sh["t0"] + 0.6 + k * 0.7, ding(1175 + k * 150))
        if sh.get("pin"): add(sh["t0"] + 0.4, pop(600, 0.12))
    a = np.clip(a, -1, 1); p = os.path.join(HERE, "sfx.wav")
    with wave.open(p, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((a * 32767).astype(np.int16).tobytes())
    return p

def main():
    wav = sfx_track()
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", wav,
                          "-c:v", "libx264", "-preset", "medium", "-crf", "17" if FINAL else "23",
                          "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest",
                          "-movflags", "+faststart", OUT], stdin=subprocess.PIPE)
    for k in range(int(DUR * FPS)):
        p.stdin.write(frame(k / FPS).tobytes())
    p.stdin.close(); p.wait(); print("wrote", OUT, f"{DUR:.1f}s")

if __name__ == "__main__":
    main()
