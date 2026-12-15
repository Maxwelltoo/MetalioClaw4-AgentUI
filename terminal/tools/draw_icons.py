"""Regenerate the five bundled launcher marks. Only PNG files ship in each package."""
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]/'apps'


def draw(name):
    canvas=Image.new('RGBA',(64,64))
    pen=ImageDraw.Draw(canvas)
    if name=='nas-monitor':
        for y in (9,34):
            pen.rounded_rectangle((4,y,59,y+20),6,fill='#83b8ff')
            pen.ellipse((11,y+7,17,y+13),fill='#15283f')
            pen.rounded_rectangle((31,y+8,52,y+12),2,fill='#254363')
    elif name=='today':
        pen.ellipse((8,6,42,40),fill='#ffb142')
        pen.ellipse((23,19,52,50),fill='#abcde4')
        pen.rounded_rectangle((6,32,61,54),11,fill='#abcde4')
        pen.ellipse((12,26,38,52),fill='#edf8ff')
        pen.rounded_rectangle((3,37,48,54),9,fill='#edf8ff')
    elif name=='magpie':
        for i,(y,color) in enumerate([(30,'#44b99a'),(9,'#6ae4b0'),(21,'#9cf5d3')]):
            x=6+i*19
            pen.rounded_rectangle((x,y,x+13,55),5,fill=color)
    elif name=='inbox':
        pen.rounded_rectangle((3,6,60,48),13,fill='#ff863d')
        pen.polygon([(14,42),(33,42),(14,59)],fill='#ff863d')
        for i in range(3):
            x=14+14*i
            pen.ellipse((x,24,x+6,30),fill='#432614')
    elif name=='cards':
        pen.rounded_rectangle((14,5,59,48),8,fill='#9481dd')
        pen.rounded_rectangle((4,16,50,59),8,fill='#c6b6ff')
        for y,w in ((28,26),(39,18)):
            pen.rounded_rectangle((13,y,13+w,y+4),2,fill='#594a88')
    return canvas


if __name__=='__main__':
    for app in ('today','magpie','inbox','cards','nas-monitor'):
        dest=ROOT/app/'assets'/'icon.png'
        dest.parent.mkdir(exist_ok=True)
        draw(app).save(dest)
