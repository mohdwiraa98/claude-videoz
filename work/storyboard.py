"""Builds storyboard.png from rough_cut.mp4 (one frame per shot + caption)."""
import subprocess, textwrap
from PIL import Image, ImageDraw, ImageFont
shots=[("1","00:00-00:03","Hook: 'LELAKI ADA PUTING MACAM PEREMPUAN?!' pop-in + SFX pop",1.5),
("2","00:03-00:11","Talking head + caption, kata kunci warna kuning",7),
("3","00:11-00:16","SCENE 2D: watak + GINEKOMASTIA, garis kuning pada dada + ding",13.2),
("4","00:16-00:21","SCENE 2D: NORMAL vs GINEKOMASTIA, dada membesar",19.5),
("5","00:21-00:27","SCENE 2D: neraca hormon, estrogen naik, testosteron turun",25),
("6","00:30-00:32","SCENE 2D: watak keliru pegang pil + ada UBAT tak?",31),
("7","00:37-00:43","ubat TRADISIONAL? + pil dipangkah X + nota kes awal",41),
("8","00:44-00:47","SCENE 2D: hospital + doktor, KES LAMA: biasanya perlu PEMBEDAHAN",45.6),
("8b","00:47-00:50","Anggaran kos RM10,000 (kaunter) + *bergantung hospital",48.8),
("9","00:53-01:00","Ringkasan: ESTROGEN > TESTOSTERON = GINEKOMASTIA",59.7),
("10","01:03-01:04","Outro 'SAMPAI JUMPA!' + follow",63.4)]
F=ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-Bold.otf",16)
FB=ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf",20)
pw,ph,cap,cols=270,480,110,6
g=Image.new("RGB",(pw*cols+10*(cols+1),(ph+cap+10)*2+10),(24,24,32)); d=ImageDraw.Draw(g)
for i,(n,tc,desc,t) in enumerate(shots):
    subprocess.run(["ffmpeg","-v","error","-y","-ss",str(t),"-i","rough_cut.mp4","-frames:v","1","-vf",f"scale={pw}:{ph}","sb.png"])
    x=10+(i%cols)*(pw+10); y=10+(i//cols)*(ph+cap+10)
    g.paste(Image.open("sb.png"),(x,y))
    d.text((x+4,y+ph+6),f"#{n}  {tc}",font=FB,fill=(255,214,0))
    for j,l in enumerate(textwrap.wrap(desc,27)[:4]):
        d.text((x+4,y+ph+32+j*19),l,font=F,fill=(235,235,235))
g.save("storyboard.png")
