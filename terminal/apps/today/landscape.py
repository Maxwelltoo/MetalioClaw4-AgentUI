"""Draw three weather skies over shared mountains and water, plus metric icons."""
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).with_name('assets')
SKIES = ('overcast', 'showers', 'lake')
# Original screen coordinates, stored pixel dimensions and LVGL scale (256 = 1x).
TILES = {
    # The left tile bleeds 2 px behind the sky and shore. LVGL can drop
    # its last scaled column at the draw boundary.
    'mountains': ((0, 0, 354, 210), (167, 99), 544),
    'shore': ((352, 120, 652, 210), (192, 58), 400),
    **{s: ((352, 0, 652, 120), (192, 77), 400) for s in SKIES},
}


def scene(name):
    """Rasterize the contours in screen space before cutting the three tiles."""
    wet = name != 'lake'
    sky = ['#193955', '#234661', '#345973', '#507188']
    sky += (['#63869c', '#7395a9', '#89a5b7'] if wet else
            ['#7999a1', '#b8bcad', '#fad6a1'])
    image = Image.new('RGBA', (652, 210), sky[0])
    d = ImageDraw.Draw(image)
    for i, x in enumerate((81, 198, 318, 397, 455, 515), 1):
        d.polygon([(x, 0), (651, 0), (651, 145), (x-46, 145)], sky[i])
    if not wet:
        d.ellipse((448, 21, 550, 123), '#fff0b9')
    if name == 'showers':
        for x, y in ((373, 4), (411, 12), (452, -6), (492, 6), (527, 19),
                     (566, -4), (595, 9), (633, 1), (366, 51), (397, 32),
                     (461, 29), (500, 52), (546, 35), (578, 29), (388, 76),
                     (444, 80), (481, 73), (519, 85), (552, 62), (584, 78), (622, 65)):
            d.line((x, y, x-4, y+10+x%5), '#c5dbe5', 3)
    cloud = '#c0d3dd' if wet else '#eae5cc'
    for x, y in ((356, 74), (550, 57)):
        for a, b, r in ((15, 0, 14), (39, -4, 20), (71, -10, 30), (99, -2, 21), (122, 0, 13)):
            d.pieslice((x+a-r, y+b-r, x+a+r, y+b+r), 180, 360, cloud)
            d.rectangle((x+a-r, y+b, x+a+r, y), cloud)
    if not wet:
        for x, y in ((401, 87), (430, 82)):
            d.line([(x, y), (x+5, y+1), (x+9, y+5), (x+13, y), (x+19, y-2)], '#21465e', 3)
    # Keep the sky clear of both cuts. Adjacent tiles share solid ridge colours.
    d.polygon([(0, 108), (85, 78), (279, 135), (359, 93), (418, 110), (465, 94),
               (541, 115), (602, 101), (651, 90), (651, 209), (0, 209)], '#45667b')
    d.polygon([(0, 108), (109, 88), (296, 145), (448, 115), (513, 135), (553, 107),
               (592, 121), (651, 101), (651, 209), (0, 209)], '#30566f')
    d.rectangle((220, 146, 651, 209), '#74939b')
    for x, y, width in ((476, 149, 57), (488, 153, 36), (470, 158, 43), (486, 164, 20)):
        d.rectangle((x, y, x+width, y+1), '#d6d0aa')
    for x, y, width in ((385, 152, 37), (432, 155, 20), (412, 163, 43), (436, 169, 15)):
        d.line((x, y, x+width, y), '#a6bdbe', 2)
    d.polygon([(0, 115), (220, 132), (299, 159), (436, 180), (285, 209), (0, 209)], '#21465e')
    d.polygon([(0, 139), (156, 156), (360, 209), (0, 209)], '#15384f')
    d.polygon([(651, 115), (509, 166), (312, 209), (651, 209)], '#21465e')
    d.polygon([(651, 130), (546, 189), (413, 209), (651, 209)], '#15384f')
    for i in range(19):
        x = 506+i*8
        y = 200-max(0, x-521)*4//9
        h = 10 + i*7 % 13
        d.polygon([(x-7, y), (x, y-h), (x+7, y)], '#15384f')
    mask = Image.new('L', image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 651, 209), radius=23, fill=255)
    image.putalpha(mask)
    return image


def tile(image, key):
    box, size, _ = TILES[key]
    art = image.crop(box)
    # Reserve the solid colours first so adjacent tiles cannot quantize a
    # shared ridge differently. Spend the remaining MA2 swatches on edge AA.
    result = art.resize(size, Image.Resampling.NEAREST)
    alpha = art.getchannel('A').resize(size, Image.Resampling.BOX)
    result.putalpha(alpha.point(lambda a: 0 if a < 48 else 128 if a < 208 else 255))
    palette = sorted(rgb for _, rgb in result.getcolors() if rgb[3] == 255)
    if key in SKIES:
        palette += [(145, 168, 180, 255), (93, 132, 151, 255), (173, 194, 205, 255),
                    (212, 208, 187, 255), (161, 159, 143, 255)]
    else:
        palette += [(83, 117, 134, 255), (59, 96, 113, 255), (93, 133, 146, 255)]
    smooth = art.resize(size, Image.Resampling.BILINEAR)
    for y in range(size[1]):
        for x in range(size[0]):
            color = smooth.getpixel((x, y))
            if color[3] == 255 and color != result.getpixel((x, y)):
                result.putpixel((x, y), min(palette, key=lambda rgb: sum((a-b)**2 for a, b in zip(rgb, color))))
    return result


def metric(name):
    img=Image.new('RGBA',(36,36))
    d=ImageDraw.Draw(img)
    color='#7aade4'
    if name=='humidity':
        d.line([(7,21),(18,3),(29,21)],color,3)
        d.arc((6,10,30,34),0,180,color,3)
        d.arc((12,16,24,28),85,180,color,2)
    elif name=='precip':
        d.arc((2,11,16,25),90,270,color,3)
        d.arc((9,5,26,22),180,356,color,3)
        d.arc((20,11,34,25),270,450,color,3)
        for x in (12,19,26):
            d.line((x,20,x-4,30 if x!=19 else 34),color,3)
    else:
        color='#f8aa48'
        d.ellipse((10,10,26,26),outline=color,width=3)
        for x,y in ((1,0),(0,1),(1,1),(1,-1)):
            a,b=(10,12) if x*y else (13,17)
            for s in (-1,1):
                d.line((18+s*x*a,18+s*y*a,18+s*x*b,18+s*y*b),color,3)
    img.save(ROOT/(name+'.png'))


if __name__=='__main__':
    ROOT.mkdir(exist_ok=True)
    for name in SKIES:
        art = scene(name)
        tile(art, name).save(ROOT/(name+'.png'))
    for name in ('mountains', 'shore'):
        tile(art, name).save(ROOT/(name+'.png'))
    for symbol in ('precip','humidity','uv'):
        metric(symbol)
