"""Run with python -m unittest test_pack_assets in this directory; requires Pillow."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from pack_assets import body, pack_assets, pack_icon, MAX_SCRIPT, MAX_PACKAGE


class Assets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = Path(tmp.name)
        self.assets = self.app/'assets'
        self.assets.mkdir()

    def image(self, name, size=(1,1), rgba=(0,0,0,0)):
        path = self.assets/(name+'.png')
        Image.new('RGBA',size,rgba).save(path)
        return path

    def test_legacy_and_limit(self):
        lua = b'-'*MAX_SCRIPT
        self.assertEqual(body(self.app,lua),lua)
        for invalid in (b'', b'x\0y', lua+b'-', b'\xff'):
            with self.assertRaises(ValueError): body(self.app,invalid)
        self.image('sun')
        with self.assertRaises(ValueError): body(self.app,lua)
        lua = lua[:MAX_PACKAGE-104-1-len(pack_assets(self.app))]
        packet = body(self.app,lua)
        self.assertLessEqual(len(packet)+104,MAX_PACKAGE)
        self.assertTrue(packet.startswith(lua+b'\x00MA2\x01'))

    def test_rle_and_transparency(self):
        p = self.image('a',(192,2),(23,15,42,0))
        self.assertEqual(pack_icon(p),b'\x01\xc0\x02\x01\x04\0a'+bytes(4)+bytes([240,255,240,97]))
        p = self.image('a',(1,1),(23,15,42,191))
        self.assertEqual(pack_icon(p)[7:],bytes([42,15,23,191,0]))

    def test_quantization(self):
        im=Image.new('RGBA',(192,1))
        for x in range(191): im.putpixel((x,0),(x,200,30,x+1))
        p=self.assets/'a.png';im.save(p)
        packed=pack_icon(p)
        self.assertLessEqual(packed[3],16)
        self.assertEqual(packed[7:11],bytes(4))
        self.assertEqual(packed,pack_icon(p))

    def test_identity_and_dimensions(self):
        for name in ('A','a.b','a'*25,'_start','9bad'):
            with self.assertRaises(ValueError): pack_icon(self.image(name))
        with self.assertRaises(ValueError): pack_icon(self.image('tall',(1,193)))

    def test_name_order_and_count(self):
        self.image('a-2'); self.image('a')
        self.assertTrue(pack_assets(self.app).startswith(b'MA2\x02\x01'))
        for i in range(15): self.image('b'+str(i))
        with self.assertRaises(ValueError): pack_assets(self.app)

    def test_combined_limit(self):
        im=Image.new('RGBA',(96,60));im.putdata([(0,0,0,0),(20,50,60,255)]*2880)
        im.save(self.assets/'a.png')
        self.assertTrue(pack_assets(self.app))
        with self.assertRaises(ValueError): body(self.app,b'-'*MAX_SCRIPT)
        im.save(self.assets/'b.png'); im.save(self.assets/'c.png')
        with self.assertRaises(ValueError): pack_assets(self.app)


if __name__=='__main__':
    unittest.main()
