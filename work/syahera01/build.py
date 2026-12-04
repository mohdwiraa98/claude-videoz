"""Syahera Perfume #1 - "Tempat best beli perfume dekat Wangsa Maju" (~20 s).

Live footage + overlay teks gaya thumbnail viral (kotak kuning, teks hitam tebal),
caption VO di bawah, SFX dijana numpy (tiada audio berhak cipta).
Shot tanpa footage lagi = placeholder (gambar kedai kabur + kotak "RAKAM: ...").
Letak klip sebenar dalam src/ (nama dalam SHOTS[..]["clip"]) dan ia akan diguna.

Usage: python3 build.py          -> rough_cut.mp4 (720x1280, label ROUGH CUT)
       python3 build.py --final  -> final.mp4     (1080x1920, tiada label)
"""
import math, os, subprocess, sys, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FINAL = "--final" in sys.argv
W, H = (1080, 1920) if FINAL else (720, 1280)
S = W / 720
FPS = 30
OUT = os.path.join(HERE, "final.mp4" if FINAL else "rough_cut.mp4")

FX = "/usr/share/fonts/opentype/inter/Inter-Black.otf"
FB = "/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf"
_fc = {}
def font(sz, p=FB):
    k = (p, int(sz * S))
    if k not in _fc: _fc[k] = ImageFont.truetype(p, k[1])
    return _fc[k]

YEL, INK, WHITE, RED = (255, 214, 0), (20, 20, 22), (255, 255, 255), (230, 60, 60)

def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def prog(t, t0, d): return clamp((t - t0) / d)
def smooth(x): return x * x * (3 - 2 * x)
def back(x, s=1.4):
    x -= 1; return x * x * ((s + 1) * x + s) + 1

# ---------------- shots ----------------
# t0, t1, bg-mode, teks utama (baris, warna kotak), caption VO, nota rakam (placeholder)
SHOTS = [
    dict(t0=0.0, t1=2.6, bg="hook", clip=None,
         title=[("TEMPAT BEST", YEL), ("BELI PERFUME", YEL), ("DEKAT WANGSA MAJU", RED)],
         sub="KORANG TAHU TAK?",
         vo="Orang Wangsa Maju, korang tahu tak kedai perfume ni?"),
    dict(t0=2.6, t1=6.0, bg="ph", clip=("raw/8281.mp4", 4.6),
         title=[("250+ BAU", YEL)],
         vo="Dalam ni ada lebih 250 bau, boleh cium dulu sebelum beli.",
         note="RAKAM: pan perlahan rak perfume penuh, kiri ke kanan (3-4 s)"),
    dict(t0=6.0, t1=10.7, bg="ph", clip=("raw/8506.mp4", 0.0),
         title=[("SENTIASA RAMAI ORANG", YEL)],
         vo="Tengok la ramai orang. Bau dia macam perfume mahal, tapi harga...",
         note="RAKAM: tangan spray kertas cium + orang cium, reaksi 'wah' (close-up)"),
    dict(t0=10.7, t1=14.7, bg="ph", clip=("raw/8670.mp4", 0.2),
         title=[("SEBOTOL", YEL), ("RM__ JE!", RED)], price=True,
         vo="...RM__ je sebotol!",
         note="RAKAM: tangan pegang botol + tag harga jelas (isi harga sebenar)"),
    dict(t0=14.7, t1=17.7, bg="pan", clip=None,
         title=[("DESA MELAWATI", YEL), ("DEKAT JE DGN WANGSA MAJU", WHITE)],
         vo="Dekat Desa Melawati je, tak jauh pun.",
         pin=True),
    dict(t0=17.7, t1=20.4, bg="ph", clip=("raw/8670.mp4", 9.8),
         title=[("MANIS ATAU FRESH?", YEL), ("KOMEN + SHARE KAT KAWAN", WHITE)], arrow=True,
         vo="Share kat member yang suka perfume. Korang suka manis ke fresh?",
         note="RAKAM: staf pegang 2 botol depan kamera, senyum, angguk"),
]
DUR = SHOTS[-1]["t1"]

# ---------------- backgrounds ----------------
shop = Image.open(os.path.join(HERE, "src/kedai.jpg")).convert("RGB")
def cover(img, w, h):
    r = max(w / img.width, h / img.height)
    im = img.resize((int(img.width * r) + 1, int(img.height * r) + 1), Image.BICUBIC)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))
BLUR = cover(shop, W, H).filter(ImageFilter.GaussianBlur(28 * S))
BLUR = Image.blend(BLUR, Image.new("RGB", (W, H), (0, 0, 0)), 0.45)

def bg_hook(t):
    """Gambar penuh lebar atas latar kabur, zoom-in perlahan ke pintu."""
    img = BLUR.copy()
    z = 1.0 + 0.18 * smooth(prog(t, 0, 2.6))
    pw = W; ph = int(pw * shop.height / shop.width)
    cw, ch = shop.width / z, shop.height / z
    cx, cy = 640, 560  # fokus pintu
    x0 = clamp(cx - cw / 2, 0, shop.width - cw); y0 = clamp(cy - ch / 2, 0, shop.height - ch)
    ph_img = shop.resize((pw, ph), Image.BICUBIC, box=(x0, y0, x0 + cw, y0 + ch))
    img.paste(ph_img, (0, int(H * 0.40)))
    return img

def bg_pan(t, t0, t1):
    """Crop menegak penuh skrin, pan kiri->kanan sepanjang signboard."""
    ch = shop.height * 0.92; cw = ch * W / H
    p = smooth(prog(t, t0, t1 - t0))
    x0 = 60 + (shop.width - cw - 120) * p
    return shop.resize((W, H), Image.BICUBIC, box=(x0, 20, x0 + cw, 20 + ch))

_clips = {}
def clip_frame(clip, lt, dur):
    path, start = clip
    full = os.path.join(HERE, "src", path)
    if not os.path.exists(full): return None
    key = (path, start)
    if key not in _clips:
        import tempfile
        tmp = tempfile.mkdtemp(); n = int(round(dur * FPS)) + 2
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-i", full, "-frames:v", str(n),
                        "-vf", f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}",
                        os.path.join(tmp, "%04d.png")])
        _clips[key] = sorted(os.path.join(tmp, f) for f in os.listdir(tmp))
    fr = _clips[key]
    return Image.open(fr[min(int(lt * FPS), len(fr) - 1)]).convert("RGB") if fr else None

def bg_placeholder(sh, t):
    img = BLUR.copy(); d = ImageDraw.Draw(img)
    bx = (int(50 * S), int(470 * S), W - int(50 * S), int(830 * S))
    # dashed border
    for i in range(bx[0], bx[2], int(24 * S)):
        d.line((i, bx[1], i + 12 * S, bx[1]), fill=YEL, width=int(3 * S))
        d.line((i, bx[3], i + 12 * S, bx[3]), fill=YEL, width=int(3 * S))
    for j in range(bx[1], bx[3], int(24 * S)):
        d.line((bx[0], j, bx[0], j + 12 * S), fill=YEL, width=int(3 * S))
        d.line((bx[2], j, bx[2], j + 12 * S), fill=YEL, width=int(3 * S))
    d.text((W / 2, bx[1] + 50 * S), "FOOTAGE DIPERLUKAN", font=font(26, FX), fill=YEL, anchor="mm")
    words, lines, cur = sh["note"].split(), [], ""
    for w_ in words:
        if d.textlength(cur + " " + w_, font=font(22)) > bx[2] - bx[0] - 60 * S: lines.append(cur); cur = w_
        else: cur = (cur + " " + w_).strip()
    lines.append(cur)
    for k, l in enumerate(lines):
        d.text((W / 2, bx[1] + 120 * S + k * 36 * S), l, font=font(22), fill=WHITE, anchor="mm")
    d.text((W / 2, bx[3] - 34 * S), f"fail: src/{sh['clip'][0]}", font=font(16), fill=(200, 200, 200), anchor="mm")
    return img

# ---------------- overlays ----------------
def box_text(img, cx, cy, text, col, size, a):
    if a <= 0: return
    f = font(size, FX); d = ImageDraw.Draw(img)
    tw = d.textlength(text, font=f); pad = 18 * S; h = size * S * 1.35
    lay = Image.new("RGBA", img.size, (0, 0, 0, 0)); ld = ImageDraw.Draw(lay)
    r = (cx - tw / 2 - pad, cy - h / 2, cx + tw / 2 + pad, cy + h / 2)
    ld.rounded_rectangle((r[0] + 6 * S, r[1] + 6 * S, r[2] + 6 * S, r[3] + 6 * S), 10 * S, fill=(0, 0, 0, 150))
    ld.rounded_rectangle(r, 10 * S, fill=col + (255,))
    ld.text((cx, cy + 2 * S), text, font=f, fill=(INK if col != RED else WHITE) + (255,), anchor="mm")
    if a < 1:
        sc = 0.6 + 0.4 * back(a)
        lay = lay.resize((int(W * sc), int(H * sc)), Image.BICUBIC)
        full = Image.new("RGBA", img.size, (0, 0, 0, 0))
        full.paste(lay, (int(cx - cx * sc), int(cy - cy * sc)))
        lay = full; lay.putalpha(lay.getchannel("A").point(lambda v: int(v * min(1, a * 2))))
    img.paste(lay, (0, 0), lay)

def caption(img, text):
    d = ImageDraw.Draw(img); f = font(25)
    words, lines, cur = text.split(), [], ""
    for w_ in words:
        if d.textlength(cur + " " + w_, font=f) > W - 120 * S: lines.append(cur); cur = w_
        else: cur = (cur + " " + w_).strip()
    lines.append(cur)
    y = H - 300 * S
    for l in lines:
        tw = d.textlength(l, font=f)
        d.rounded_rectangle((W / 2 - tw / 2 - 14 * S, y - 22 * S, W / 2 + tw / 2 + 14 * S, y + 22 * S), 8 * S, fill=(0, 0, 0))
        d.text((W / 2, y), l, font=f, fill=WHITE, anchor="mm"); y += 50 * S

def pin_icon(img, x, y, a):
    if a <= 0: return
    d = ImageDraw.Draw(img); r = 26 * S; yy = y - (1 - back(a)) * 60 * S
    d.ellipse((x - r, yy - r, x + r, yy + r), fill=RED)
    d.polygon([(x - r * 0.8, yy + r * 0.5), (x + r * 0.8, yy + r * 0.5), (x, yy + r * 2.1)], fill=RED)
    d.ellipse((x - r * 0.4, yy - r * 0.4, x + r * 0.4, yy + r * 0.4), fill=WHITE)

def arrow(img, t):
    d = ImageDraw.Draw(img); bob = math.sin(t * 9) * 12 * S
    x, y = W / 2, H - 430 * S + bob
    d.polygon([(x - 34 * S, y), (x + 34 * S, y), (x, y + 44 * S)], fill=YEL)
    d.rectangle((x - 12 * S, y - 40 * S, x + 12 * S, y), fill=YEL)

def frame(t):
    sh = next(s for s in SHOTS if s["t0"] <= t < s["t1"] or s is SHOTS[-1])
    lt = t - sh["t0"]
    if sh["bg"] == "hook": img = bg_hook(t)
    elif sh["bg"] == "pan": img = bg_pan(t, sh["t0"], sh["t1"])
    else:
        img = clip_frame(sh["clip"], lt, sh["t1"] - sh["t0"]) if sh.get("clip") else None
        img = img or bg_placeholder(sh, t)
    img = img.convert("RGBA")
    # punch-in pada saat pertama setiap shot (kecuali hook)
    if sh["t0"] > 0 and lt < 0.25:
        z = 1.08 - 0.08 * smooth(lt / 0.25); cw, ch = W / z, H / z
        img = img.resize((W, H), Image.BICUBIC, box=((W - cw) / 2, (H - ch) / 2, (W + cw) / 2, (H + ch) / 2))
    top = 230 * S if sh["bg"] != "hook" else 170 * S
    sz = 54 if sh["bg"] == "hook" else 48
    for i, (txt, col) in enumerate(sh["title"]):
        s_ = sz if col != WHITE else 30
        box_text(img, W / 2, top + i * (sz * 1.55) * S, txt, col, s_, prog(lt, 0.05 + i * 0.18, 0.4))
    if sh.get("sub"):
        box_text(img, W / 2, H * 0.40 + W * 0.75 + 70 * S, sh["sub"], WHITE, 34, prog(lt, 0.9, 0.4))
    if sh.get("pin"): pin_icon(img, 95 * S, top - 8 * S, prog(lt, 0.5, 0.5))
    if sh.get("arrow"): arrow(img, t)
    caption(img, sh["vo"])
    if not FINAL:
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((16 * S, 16 * S, 150 * S, 52 * S), 8 * S, fill=RED)
        d.text((83 * S, 34 * S), "ROUGH CUT", font=font(17), fill=WHITE, anchor="mm")
        d.text((W - 20 * S, 34 * S), f"{t:5.1f}s", font=font(17), fill=WHITE, anchor="rm")
    return img.convert("RGB")

# ---------------- SFX ----------------
SR = 44100
def sfx_track():
    n = int(DUR * SR); a = np.zeros(n)
    rng = np.random.default_rng(1)
    def add(t, sig):
        i = int(t * SR); j = min(n, i + len(sig)); a[i:j] += sig[: j - i]
    def whoosh(d=0.35):
        m = int(d * SR); x = rng.standard_normal(m)
        x = np.convolve(x, np.ones(30) / 30, "same")
        env = np.sin(np.linspace(0, np.pi, m)) ** 2; return 0.5 * x * env
    def pop(f=900, d=0.09):
        tt = np.arange(int(d * SR)) / SR
        return 0.35 * np.sin(2 * np.pi * f * tt * (1 - tt * 3)) * np.exp(-tt * 40)
    def ding():
        tt = np.arange(int(0.9 * SR)) / SR
        return 0.3 * (np.sin(2 * np.pi * 1318 * tt) + 0.5 * np.sin(2 * np.pi * 1976 * tt)) * np.exp(-tt * 5)
    for sh in SHOTS:
        if sh["t0"] > 0: add(sh["t0"] - 0.15, whoosh())
        for i in range(len(sh["title"])): add(sh["t0"] + 0.05 + i * 0.18, pop(800 + i * 150))
        if sh.get("price"): add(sh["t0"] + 0.45, ding())
        if sh.get("pin"): add(sh["t0"] + 0.5, pop(600, 0.12))
    a = np.clip(a, -1, 1)
    p = os.path.join(HERE, "sfx.wav")
    with wave.open(p, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((a * 32767).astype(np.int16).tobytes())
    return p

def main():
    wav = sfx_track()
    vid = OUT + ".video.mp4"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-preset", "medium", "-crf", "18" if FINAL else "23",
                          "-pix_fmt", "yuv420p", vid], stdin=subprocess.PIPE)
    for k in range(int(DUR * FPS)):
        p.stdin.write(frame(k / FPS).tobytes())
    p.stdin.close(); p.wait()
    # audio: SFX + bunyi asal klip (perlahan, 25%) pada kedudukan masing-masing
    ins, fl, lab = ["-i", vid, "-i", wav], [], ["[1:a]"]
    for i, sh in enumerate(s_ for s_ in SHOTS if s_.get("clip") and os.path.exists(os.path.join(HERE, "src", s_["clip"][0]))):
        ins += ["-ss", f"{sh['clip'][1]:.3f}", "-t", f"{sh['t1'] - sh['t0']:.3f}", "-i", os.path.join(HERE, "src", sh["clip"][0])]
        d = int(sh["t0"] * 1000); k = i + 2
        fl.append(f"[{k}:a]aformat=channel_layouts=mono,afade=t=in:d=0.1,afade=t=out:st={sh['t1']-sh['t0']-0.15:.2f}:d=0.15,volume=0.25,adelay={d}[a{k}]")
        lab.append(f"[a{k}]")
    fl.append(f"{''.join(lab)}amix=inputs={len(lab)}:normalize=0,atrim=0:{DUR}[aout]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fl),
                    "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", OUT], check=True)
    os.remove(vid); print("wrote", OUT)

if __name__ == "__main__":
    main()
