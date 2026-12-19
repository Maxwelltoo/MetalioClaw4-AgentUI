"""Check the weather panel's art, including the sky swap allocation."""
from pathlib import Path
import sys
import unittest

from PIL import Image
import draw_weather
import landscape as art

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP.parents[1] / 'tools'))
from install_app import package
from pack_assets import MAX_PACKAGE, pack_assets


class ArtTests(unittest.TestCase):
    def test_tiles(self):
        for sky in art.SKIES:
            source = art.scene(sky)
            for name in ('mountains', 'shore', sky):
                box, size, scale = art.TILES[name]
                x, y, right, bottom = box
                self.assertEqual(tuple(n*scale//256 for n in size), (right-x, bottom-y))
                with Image.open(art.ROOT / f'{name}.png') as im:
                    self.assertEqual(im.size, size)
                    self.assertEqual(im.tobytes(), art.tile(source, name).tobytes())
                    self.assertIsNotNone(im.getcolors(16))
        self.assertGreaterEqual(art.TILES['mountains'][0][2] - art.TILES['shore'][0][0], 2)

    def test_budget(self):
        self.assertLessEqual(pack_assets(APP)[3], 16)
        self.assertLessEqual(len(package(APP)), MAX_PACKAGE)
        pixels = {}
        for path in art.ROOT.glob('*.png'):
            with Image.open(path) as im:
                pixels[path.stem] = im.width*im.height
        for name in ('sun', 'cloud', 'mix', 'fog', 'rain', 'storm', 'snow'):
            with Image.open(art.ROOT / f'{name}.png') as im:
                self.assertEqual(im.size, (42, 42))
                self.assertEqual(im.tobytes(), draw_weather.draw(name).tobytes())
        fixed = sum(pixels[n] for n in ('mountains', 'shore', 'precip', 'humidity', 'uv'))
        sky = max(pixels[n] for n in art.SKIES)
        self.assertLessEqual(4*(fixed + 7*42*42 + sky + max(sky, 42*42)), 288*1024)
