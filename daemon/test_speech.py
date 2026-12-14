"""Offline speech tests. No credentials, microphone or cloud access required."""
from pathlib import Path
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import wave

if 'speech' not in sys.modules:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import speech


class Speech(unittest.TestCase):
    def error(self, code, fn, data):
        with self.assertRaises(speech.SpeechError) as cm:
            fn(data)
        self.assertEqual(str(cm.exception), code)
        self.assertIsNone(cm.exception.__context__)

    def test_limits(self):
        with patch.object(speech, '_run') as run:
            for bad in (b'', b'x', 'text', None, bytearray(4)):
                self.error('invalid_audio', speech.transcribe, bad)
            for bad in ('', None, ' \n', 'a\0b', b'abc'):
                self.error('invalid_text', speech.synthesize, bad)
            self.error('too_long', speech.transcribe, bytes(480002))
            self.error('too_long', speech.synthesize, '字'*301)
            run.assert_not_called()

    def test_private_wav(self):
        roots = []
        def run(argv, root, deadline):
            roots.append(root)
            self.assertEqual(root.parent, Path('/dev/shm'))
            self.assertEqual(root.stat().st_mode & 0o777, 0o700)
            with wave.open(str(root/'input.wav')) as f:
                self.assertEqual(f.getparams()[:4], (1, 2, 16000, 240000))
                self.assertEqual(f.readframes(1), b'\x34\x12')
            (root/'transcript.txt').write_text(' 你好\n世界 ')
        with patch.object(speech, '_run', run):
            self.assertEqual(speech.transcribe(b'\x34\x12'*240000), '你好 世界')
        self.assertFalse(roots[0].exists())

    def test_stt_response(self):
        for raw, code in [(b'   ', 'no_speech'), (b'a'*4097, 'too_long'),
                          (b'\xff', 'unavailable'), (b'a\0b', 'no_speech')]:
            def run(argv, root, deadline):
                (root/'transcript.txt').write_bytes(raw)
            with patch.object(speech, '_run', run):
                self.error(code, speech.transcribe, b'\0\0')

    def test_tts_bounds(self):
        for count, code in [(0, 'invalid_audio'), (3, 'invalid_audio'),
                            (960000, None), (960002, 'too_long')]:
            text = '字'*300
            def run(argv, root, deadline):
                self.assertNotIn(text, argv)
                if argv[0] == speech._FFMPEG:
                    self.assertEqual(argv[-1], root/'voice.pcm')
                    (root/'voice.pcm').write_bytes(bytes(count))
                else:
                    self.assertEqual((root/'input.txt').read_text(), text)
            with patch.object(speech, '_run', run):
                if code:
                    self.error(code, speech.synthesize, text)
                else:
                    self.assertEqual(len(speech.synthesize(text)), count)

    def test_busy(self):
        with speech._SLOT:
            self.error('busy', speech.synthesize, 'test')

    def test_exception_redaction(self):
        roots = []
        def fail(argv, root, deadline):
            roots.append(root)
            raise OSError('untrusted upstream diagnostics')
        with patch.object(speech, '_run', fail):
            self.error('unavailable', speech.synthesize, 'test')
        self.assertFalse(roots[0].exists())

    def test_helper_isolation(self):
        with tempfile.TemporaryDirectory(dir='/dev/shm') as tmp:
            root = Path(tmp)
            (root/'tts.py').write_text('''import os,sys
assert __name__ != '__main__'
os.environ['SPEECH_TEST_BOOT'] = 'initialized'
''')
            (root/'qwen_asr_stt.py').write_text('''import os,sys,tempfile,pathlib
assert __name__ == '__main__'
assert os.environ['SPEECH_TEST_BOOT'] == 'initialized'
assert pathlib.Path(tempfile.gettempdir()) == pathlib.Path.cwd()
assert os.environ.get('SPEECH_TEST_UNRELATED') is None
assert os.environ['OPENBLAS_NUM_THREADS'] == '1'
assert sys.argv[2] == '--output_dir' and sys.argv[4:] == ['--language','zh']
pathlib.Path('transcript.txt').write_text('ok')
''')
            with patch.object(speech, '_BIN', root), patch.dict(os.environ, {'SPEECH_TEST_UNRELATED':'1'}):
                self.assertEqual(speech.transcribe(bytes(32)), 'ok')
            self.assertNotIn('SPEECH_TEST_BOOT', os.environ)

    def test_group_timeout(self):
        with tempfile.TemporaryDirectory(dir='/dev/shm') as tmp:
            root = Path(tmp)
            code = '''import subprocess,sys,time,pathlib
child=subprocess.Popen([sys.executable,'-I','-B','-c','import time;time.sleep(8)'])
pathlib.Path('child').write_text(str(child.pid))
time.sleep(8)
'''
            with self.assertRaisesRegex(speech.SpeechError, '^timeout$'):
                speech._run([sys.executable, '-I', '-B', '-c', code], root, time.monotonic()+1)
            status = Path('/proc')/(root/'child').read_text()/'stat'
            for _ in range(100):
                try:
                    if status.read_text().split()[2] == 'Z': break
                except FileNotFoundError:
                    break
                time.sleep(.01)
            else:
                self.fail('child still running')

    @unittest.skipUnless(Path('/usr/bin/ffmpeg').exists(), 'requires FFmpeg')
    def test_real_resampling_without_cloud(self):
        with tempfile.TemporaryDirectory(dir='/dev/shm') as tmp:
            root = Path(tmp)
            (root/'tts.py').write_text('''import sys,wave
with wave.open(sys.argv[2],'wb') as f:
    f.setparams((2,2,24000,0,'NONE','not compressed'))
    f.writeframes(b'\\x01\\x10'*48000)
''')
            with patch.object(speech,'_BIN',root):
                out = speech.synthesize('test')
                self.assertEqual(len(out), 32000)
                self.assertTrue(any(out))


if __name__ == '__main__':
    unittest.main()
