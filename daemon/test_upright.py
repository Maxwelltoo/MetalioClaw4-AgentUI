import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import capture
from orientation import measure_tilt


class Upright(unittest.TestCase):
    def test_axes(self):
        for xyz, expected in [((0,1000,0),0), ((0,-1000,0),180), ((1000,0,0),270),
                              ((-1000,0,0),90), ((0,0,1000),None), ((700,710,0),None),
                              ((1200,0,0),None), ((0,0,0),None), ((-890,310,325),90)]:
            self.assertEqual(capture.photo_rotation(measure_tilt(*xyz)),expected)
        sample = measure_tilt(0,1000,0)
        sample.update(corrected_mg=[998,0,0], tilt_quality='changed')
        self.assertEqual(capture.photo_rotation(sample),270)

    def test_failure_keeps_bytes(self):
        with tempfile.TemporaryDirectory() as root:
            files = capture.MediaFiles(root)
            data = b'\xff\xd8\xffabc\xff\xd9'
            for output in [b'', b'x' * (capture.MAX_JPEG+1), FileNotFoundError()]:
                reply = dict(status='ok', tilt=measure_tilt(0,-1000,0), **files.save(1,data))
                with patch('capture.subprocess.run',side_effect=[subprocess.CompletedProcess([],0,output) if isinstance(output,bytes) else output]):
                    capture.upright_photo(reply, Path(root))
                self.assertEqual(reply['rotation_status'],'fallback')
                self.assertEqual(Path(reply['path']).read_bytes(),data)

    @unittest.skipUnless(Path('/usr/bin/ffmpeg').is_file(),'requires ffmpeg')
    def test_pixels(self):
        def convert(data, *args):
            return subprocess.check_output(['/usr/bin/ffmpeg','-v','error','-i','pipe:0','-threads','1',*args,'pipe:1'],input=data)
        # Four different gray quadrants, ordered TL, TR, BL, BR.
        pgm = b'P5\n1280 720\n255\n' + b''.join((bytes([a])*640 + bytes([b])*640)*360 for a,b in [(32,96),(160,224)])
        original = convert(pgm,'-f','mjpeg')
        with tempfile.TemporaryDirectory() as root:
            for x,y,expected in [(0,1000,[32,96,160,224]), (1000,0,[96,224,32,160]),
                                 (-1000,0,[160,32,224,96]), (0,-1000,[224,160,96,32])]:
                reply = dict(status='ok', tilt=measure_tilt(x,y,0), **capture.MediaFiles(root).save(1,original))
                capture.upright_photo(reply, Path(root))
                data = capture.read_photo(reply['path'],Path(root))
                self.assertEqual(len(data),reply['bytes'])
                self.assertEqual(Path(reply['path']).stat().st_mode & 0o777,0o600)
                if y>0: self.assertEqual(data,original)
                decoded = convert(data,'-f','image2pipe','-vcodec','pgm')
                w,h = (720,1280) if x else (1280,720)
                self.assertTrue(decoded.startswith(f'P5\n{w} {h}\n255\n'.encode()))
                pixels = decoded[-w*h:]
                actual = [pixels[j*w+i] for j in (h//4,3*h//4) for i in (w//4,3*w//4)]
                for a,b in zip(actual,expected): self.assertAlmostEqual(a,b,delta=4)

    def test_isolated_cli(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            script = Path(__file__).resolve().with_name('metalio.py')
            for name in ('metalio.py','capture.py','voice_wire.py','actions.py','orientation.py'):
                shutil.copy(script.with_name(name),folder/name)
            (folder/'metalio.py').chmod(0o700)
            (folder/'metalio').symlink_to(folder/'metalio.py')
            poison = folder/'poison'
            poison.mkdir()
            (poison/'json.py').write_text('raise RuntimeError("unexpected import")')
            subprocess.run([str(folder/'metalio'),'--help'], env=dict(os.environ,PATH='/invalid',PYTHONPATH=str(poison),PYTHONHOME='/invalid'),check=True, stdout=subprocess.DEVNULL)
