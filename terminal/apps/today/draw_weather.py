"""Generate original, flat-colour weather art for the local Today package."""
from math import pi, cos, sin
from pathlib import Path
from PIL import Image, ImageDraw

# The forecast strip displays exactly 42 px per icon. Supersample the original
# vector paths here, avoiding a second resampling pass on the device.
SIZE = 42
S = 7
SKY = '#79a6c5'
MIST = '#d5e8f3'
SUN = '#ffb242'
DROP = '#58acf8'


def draw(name):
    im = Image.new('RGBA', (96*S, 96*S))
    paint = ImageDraw.Draw(im)

    def circle(x, y, r, colour):
        paint.ellipse(((x-r)*S, (y-r)*S, (x+r)*S-1, (y+r)*S-1), fill=colour)

    def line(a, b, c, d, colour, width=5):
        paint.line((a*S, b*S, c*S, d*S), fill=colour, width=S*width)
        circle(a, b, width/2, colour)
        circle(c, d, width/2, colour)

    def sun(x, y, r):
        circle(x, y, r, SUN)
        for i in range(8):
            a = i*pi/4
            line(x+(r+7)*cos(a), y+(r+7)*sin(a),
                 x+(r+14)*cos(a), y+(r+14)*sin(a), SUN)

    if name == 'sun':
        sun(48, 48, 22)
    else:
        y = 45 if name in ('rain', 'snow', 'storm', 'fog') else 57
        if name == 'mix':
            sun(34, 35, 16)
        circle(57, y-8, 23, SKY)
        circle(73, y, 16, SKY)
        line(34, y+6, 72, y+6, SKY, 20)
        circle(22, y+5, 15, MIST)
        circle(44, y, 20, MIST)
        circle(63, y+8, 12, MIST)
        line(23, y+10, 61, y+10, MIST, 20)
        if name == 'rain':
            for x in (31, 50, 69):
                line(x, 72, x-5, 83, DROP)
        elif name == 'storm':
            paint.polygon([(x*S,y*S) for x,y in ((48,49),(63,49),(53,64),(63,64),
                                                   (38,91),(44,71),(33,71))], fill=SUN)
        elif name == 'snow':
            for x in (27, 48, 69):
                line(x-4, 73, x+4, 81, DROP, 4)
                line(x-4, 81, x+4, 73, DROP, 4)
        elif name == 'fog':
            line(19, 72, 64, 72, SKY, 4)
            line(35, 82, 78, 82, SKY, 4)
    # Keep a bounded palette for the host's run-length codec. Antialias the
    # outside contour in alpha so the same art works with light and dark UI.
    small = im.resize((SIZE,SIZE), Image.Resampling.NEAREST)
    smooth = im.resize((SIZE,SIZE), Image.Resampling.BOX)
    pixels = small.load()
    for y in range(SIZE):
        for x in range(SIZE):
            px = smooth.getpixel((x,y))
            if px[3] < 48:
                pixels[x,y] = (0,0,0,0)
            elif px[3] < 208:
                pixels[x,y] = (*tuple(round(v/16)*16 if v<248 else 255 for v in px[:3]), 128)
            elif pixels[x,y][3] == 0:
                pixels[x,y] = px[:3]+(255,)
    return small


if __name__ == '__main__':
    root = Path(__file__).resolve().parent/'assets'
    root.mkdir(exist_ok=True)
    for icon in ('sun','cloud','mix','fog','rain','storm','snow'):
        draw(icon).save(root/f'{icon}.png', optimize=True)
