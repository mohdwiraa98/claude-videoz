"""storyboard.png dari rough_cut.mp4: satu frame setiap shot + nota."""
import os, subprocess, textwrap
from PIL import Image, ImageDraw, ImageFont
HERE = os.path.dirname(os.path.abspath(__file__))
shots = [("1", "0.0-2.6s", "HOOK: gambar kedai, zoom-in ke pintu. TEMPAT BEST BELI PERFUME DEKAT WANGSA MAJU + KORANG TAHU TAK?", 2.2),
         ("2", "2.6-6.0s", "IMG_8281: jalan dalam kedai, rak penuh. 250+ BAU.", 4.5),
         ("3", "6.0-10.7s", "IMG_8506: kedai ramai orang. SENTIASA RAMAI ORANG.", 8.5),
         ("4", "10.7-14.7s", "IMG_8670: dulang botol. SEBOTOL RM__ JE! + bunyi ding.", 12.8),
         ("5", "14.7-17.7s", "Pan signboard kiri ke kanan + pin lokasi. DESA MELAWATI.", 16.5),
         ("6", "17.7-20.4s", "IMG_8670 (tangan + botol). MANIS ATAU FRESH? KOMEN + SHARE. Anak panah ke komen.", 19.6)]
F = ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-Bold.otf", 16)
FB = ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf", 20)
pw, ph, cap, cols = 270, 480, 110, 6
g = Image.new("RGB", (pw * cols + 10 * (cols + 1), ph + cap + 20), (24, 24, 32)); d = ImageDraw.Draw(g)
tmp = os.path.join(HERE, "_sb.png")
for i, (n, tc, desc, t) in enumerate(shots):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", os.path.join(HERE, "rough_cut.mp4"),
                    "-frames:v", "1", "-vf", f"scale={pw}:{ph}", tmp])
    x = 10 + i * (pw + 10); y = 10
    g.paste(Image.open(tmp), (x, y))
    d.text((x + 4, y + ph + 6), f"#{n}  {tc}", font=FB, fill=(255, 214, 0))
    for j, l in enumerate(textwrap.wrap(desc, 30)[:4]):
        d.text((x + 4, y + ph + 32 + j * 19), l, font=F, fill=(235, 235, 235))
os.remove(tmp); g.save(os.path.join(HERE, "storyboard.png")); print("ok")
