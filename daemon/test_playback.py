import io
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
import wave

import playback
import speech


def wav(frames, channels=1, rate=16000):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as out:
        out.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
        out.writeframes(b'\x00\x10' * frames * channels)
    return buf.getvalue()


class Playback(unittest.TestCase):
    def test_tts(self):
        with patch('speech.synthesize', return_value=b'\x01\x00') as tts:
            self.assertEqual(playback.prepare(text='提醒'), b'\x01\x00')
            tts.assert_called_once_with('提醒')
        with patch('speech.synthesize', side_effect=speech.SpeechError('busy')):
            with self.assertRaisesRegex(ValueError, '^busy$'):
                playback.prepare(text='提醒')

    def test_source_bounds(self):
        with patch('subprocess.run') as ffmpeg:
            for kwargs in [{}, dict(text='x', data=b'a'), dict(text=' '), dict(text='\0'),
                           dict(text='字' * (playback.MAX_TEXT + 1)), dict(data='audio'),
                           dict(data=b''), dict(data=b'a' * (playback.MAX_INPUT + 1))]:
                with self.subTest(keys=kwargs.keys()), self.assertRaises(ValueError):
                    playback.prepare(**kwargs)
            ffmpeg.assert_not_called()

    def test_converter_errors(self):
        for err, code in [(FileNotFoundError(), 'unavailable'),
                          (subprocess.TimeoutExpired('ffmpeg', 10), 'timeout')]:
            with patch('subprocess.run', side_effect=err), self.assertRaisesRegex(ValueError, code):
                playback.prepare(data=b'test')

    @unittest.skipUnless(Path('/usr/bin/ffmpeg').is_file(), 'requires ffmpeg')
    def test_decode(self):
        pcm = playback.prepare(data=wav(4800, 2, 48000))
        self.assertEqual(len(pcm), 3200)
        # Different libswresample builds can differ by one quantization step.
        self.assertTrue(all(abs(int.from_bytes(pcm[i:i+2], 'little') - 4096) <= 1
                            for i in range(0, len(pcm), 2)))
        self.assertEqual(len(playback.prepare(data=wav(480000))), playback.MAX_OUTPUT)
        with self.assertRaisesRegex(ValueError, '^too_long$'):
            playback.prepare(data=wav(480001))
        for data in (b'bad', b'#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\nfile:///dev/null\n'):
            with self.assertRaisesRegex(ValueError, '^invalid_audio$'):
                playback.prepare(data=data)
