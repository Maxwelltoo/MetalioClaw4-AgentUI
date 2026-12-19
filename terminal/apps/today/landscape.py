"""Generate the two lake scenes and three metric icons within MA2 limits."""
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).with_name('assets')


def scene(name):
    rain = name != 'lake'
    # Keep the left side dark behind the forecast. Each horizontal run costs
    # at most two bytes, so broad bands leave room for the shoreline.
    sky = (['#203f5a','#2a506d','#385e7c','#496d89','#597d96','#7091a5','#809bae'] if rain else
           ['#193955','#234661','#345973','#507488','#74939b','#b6b9a9','#fad6a1'])
    image = Image.new('RGBA', (192,62), sky[0])
    d = ImageDraw.Draw(image)
    for y in range(44):
        for i,x in enumerate((24,58,93,110,126,148),1):
            d.line((x-y//3,y,191,y),sky[i])
    if not rain:
        d.ellipse((132,6,162,36),'#fff0b9')
    for x,y in ((100,20),(161,15)):
        for a,b,r in ((6,0,4),(14,-1,6),(23,-3,8),(32,0,6),(39,2,4)):
            d.ellipse((x+a-r,y+b-r,x+a+r,y+b+r), '#b6c8d0' if rain else '#e3dfc9')
    # The clouds taper above the first mountain ridge.
    for x,y,end in ((100,20,144),(161,15,191)):
        for px in range(x,end+1):
            for py in range(y+2,y+10):
                i=sum(px+py//3>=v for v in (24,58,93,110,126,148))
                d.point((px,py),sky[i])
    if not rain:
        for x,y in ((120,26),(128,24)):
            d.line((x,y,x+2,y+1,x+4,y-1),'#21465e')
    elif name=='showers':
        for i in range(25):
            x,y=92+(i*37)%101,(i*17)%40
            d.line((x,y,x-1,y+3),'#b6c8d0')
    d.polygon([(0,32),(25,23),(82,40),(105,28),(123,33),(137,29),(160,41),(191,27),(191,61),(0,61)],'#45667b')
    d.polygon([(0,32),(32,26),(87,43),(132,34),(151,40),(162,32),(174,36),(191,30),(191,61),(0,61)],'#30566f')
    d.rectangle((65,43,191,61),'#7091a5' if rain else '#74939b')
    for x,y,w in ((142,44,17),(145,46,10),(140,48,9),(146,50,5)):
        d.line((x,y,x+w,y),sky[-1])
    d.polygon([(0,34),(65,39),(88,47),(128,53),(84,61),(0,61)],'#21465e')
    d.polygon([(0,41),(46,46),(106,61),(0,61)],'#15384f')
    d.polygon([(191,34),(150,49),(92,61),(191,61)],'#21465e')
    d.polygon([(191,38),(161,56),(122,61),(191,61)],'#15384f')
    for i in range(11):
        x,y=151+i*4,60-i*2
        d.polygon([(x,y),(x+2,y-3-i%5),(x+4,y)],'#15384f')
    mask=Image.new('L',image.size,0)
    ImageDraw.Draw(mask).rounded_rectangle((0,0,191,61),radius=7,fill=255)
    image.putalpha(mask)
    image.save(ROOT/(name+'.png'))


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
    for name in ('overcast','showers','lake'):
        scene(name)
    for symbol in ('precip','humidity','uv'):
        metric(symbol)
