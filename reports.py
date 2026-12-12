import io
import base64
import subprocess
import tempfile
import zipfile
from pathlib import Path
from threading import Lock
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import simpleSplit
from reportlab.lib.pagesizes import A4

HERE = Path(__file__).parent
FONT = "Geologica"
pdfmetrics.registerFont(TTFont(FONT, str(HERE/"static/Geologica.ttf")))
LOCK = Lock()


def page(title, subtitle):
    buf = io.BytesIO()
    c = Canvas(buf,pagesize=A4)
    c.setTitle(title)
    c.setFillColorRGB(.07,.21,.36)
    c.rect(0,727,596,116,stroke=0,fill=1)
    c.setFillColorRGB(.62,.95,.94)
    c.setFont(FONT,11)
    c.drawString(40,803,"МИНОБР    /    СВЕРДЛОВСКАЯ ОБЛАСТЬ")
    c.setFillColorRGB(1,1,1)
    c.setFont(FONT,21)
    c.drawString(40,765,title)
    c.setFillColorRGB(.15,.26,.4)
    c.setFont(FONT,12)
    y=700
    for line in simpleSplit(subtitle,FONT,12,510):
        c.drawString(40,y,line)
        y-=16
    return buf,c,y-15


def finish(buf,c):
    c.save()
    return buf.getvalue()


def handout(deck):
    buf,c,y = page("Тезисы выступления",deck["slides"][0]["title"])
    items = deck["slides"][1:-1]
    # Include a complete source sentence per section, then add detail if space permits.
    def layout(take,size):
        lines=[]
        for i,s in enumerate(items,2):
            heading = simpleSplit(str(i)+"   "+s["title"],FONT,size+1,510)
            flags = [f["value"] for f in s["flags"] if f["field"]<=take]
            warning = ("Не подтверждено: "+", ".join(flags)+". ") if flags else ""
            body = simpleSplit(warning+" ".join(s["bullets"][:take]),FONT,size,510)
            lines.append((heading,body))
        return lines,sum((len(a)+len(b))*(size+3)+9 for a,b in lines)
    for take,size in ((4,12),(3,12),(2,12),(1,12),(1,11),(1,10)):
        blocks,height=layout(take,size)
        if height<=y-50:
            break
    for head,body in blocks:
        if y-(len(head)+len(body))*(size+3)<47:
            c.setFont(FONT,10)
            c.drawString(40,28,"Подборка тезисов. Полный текст приведён в презентации.")
            break
        for lines,color,font in [(head,(.02,.33,.51),size+1),(body,(.11,.18,.27),size)]:
            c.setFillColorRGB(*color)
            c.setFont(FONT,font)
            for line in lines:
                c.drawString(40,y,line)
                y-=size+3
        y-=9
    return finish(buf,c)


def export_bundle(deck):
    with LOCK,tempfile.TemporaryDirectory() as folder:
        folder=Path(folder)
        (folder/"deck.pptx").write_bytes(base64.b64decode(deck["pptx"]))
        script = """
$ErrorActionPreference='Stop'
$p=New-Object -ComObject PowerPoint.Application
$d=$p.Presentations.Open((Join-Path $PWD 'deck.pptx'),-1,0,0)
try { $d.SaveAs((Join-Path $PWD 'slides.pdf'),32) } finally { $d.Close() }
"""
        try:
            subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
                           cwd=folder,timeout=100,creationflags=subprocess.CREATE_NO_WINDOW,
                           capture_output=True,check=True)
            pdf=(folder/"slides.pdf").read_bytes()
        except (OSError,subprocess.SubprocessError) as err:
            raise ValueError("Для экспорта PDF нужен установленный PowerPoint. Проверьте его запуск.") from err
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
            z.writestr("Презентация.pdf",pdf)
            z.writestr("Тезисы.pdf",handout(deck))
        return buf.getvalue()
