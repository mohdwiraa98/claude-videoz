"""Builds storyboard.png from rough_cut.mp4 (one frame per shot + caption)."""
import subprocess, textwrap
from PIL import Image, ImageDraw, ImageFont
shots=[("1","00:00-00:02","HOOK 2D: KAU + KAWAN KORANG, zoom out reveal",1.2),
("1b","00:02-00:04","Jump cut: watak LELAKI, kanta pembesar sapu badan",3.6),
("1c","00:04-00:06","Jump cut zoom ke dada: garis kuning + label dada/puting",5.6),
("1d","00:06-00:08","Zoom out lembut: MACAM PEREMPUAN? + ?! bubble",7.6),
("2","00:08-00:11","Balik ke video raw, jump cut punch-in",9.0),
("3","00:11-00:16","2D: GINEKOMASTIA, garis kuning; jump zoom 'apa tu?'",14.5),
("4","00:16-00:21","2D: NORMAL vs GINEKOMASTIA; jump zoom ke dada membesar",19.0),
("5","00:21-00:27","2D: neraca hormon; jump zoom bila T turun",25),
("6","00:30-00:32","2D: watak keliru + pil; zoom out lembut",31),
("7","00:37-00:43","Raw + punch-in 'tak ada'; ubat TRADISIONAL? X + nota",37.5),
("8","00:44-00:47","2D: hospital + doktor; KES LAMA: PEMBEDAHAN; push-in",45.6),
("8b","00:47-00:50","Raw: anggaran kos RM10,000 + *bergantung hospital",48.8),
("9","00:53-01:00","Raw (jump cut zoom): ringkasan E > T = GINEKOMASTIA",59.7),
("10","01:03-01:04","Raw punch-in: SAMPAI JUMPA! + follow",63.4)]
F=ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-Bold.otf",16)
FB=ImageFont.truetype("/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf",20)
pw,ph,cap,cols=270,480,110,7
rows=(len(shots)+cols-1)//cols
g=Image.new("RGB",(pw*cols+10*(cols+1),(ph+cap+10)*rows+10),(24,24,32)); d=ImageDraw.Draw(g)
for i,(n,tc,desc,t) in enumerate(shots):
    subprocess.run(["ffmpeg","-v","error","-y","-ss",str(t),"-i","rough_cut.mp4","-frames:v","1","-vf",f"scale={pw}:{ph}","sb.png"])
    x=10+(i%cols)*(pw+10); y=10+(i//cols)*(ph+cap+10)
    g.paste(Image.open("sb.png"),(x,y))
    d.text((x+4,y+ph+6),f"#{n}  {tc}",font=FB,fill=(255,214,0))
    for j,l in enumerate(textwrap.wrap(desc,27)[:4]):
        d.text((x+4,y+ph+32+j*19),l,font=F,fill=(235,235,235))
g.save("storyboard.png")
