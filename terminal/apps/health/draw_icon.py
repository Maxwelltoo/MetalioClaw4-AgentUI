"""Redraw the health app's two-tone heart in place with Pillow."""
from pathlib import Path
from PIL import Image, ImageDraw

image = Image.new('RGBA', (64, 64))
draw = ImageDraw.Draw(image)
red = '#ff727e'
draw.ellipse((4, 9, 34, 39), fill=red)
draw.ellipse((30, 9, 60, 39), fill=red)
draw.polygon([(9, 35),(32, 19),(55, 35),(32, 57)], fill=red)
draw.line([(10,30),(21,30),(26,21),(33,40),(39,26),(42,30),(54,30)], fill='#fff7ec', width=4, joint='curve')
path = Path(__file__).parent / 'assets' / 'icon.png'
path.parent.mkdir(exist_ok=True)
image.save(path)
