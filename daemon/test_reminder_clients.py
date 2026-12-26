"""Client-only tests. All output goes to a private fake Unix socket."""
import asyncio
import base64
import contextlib
import io
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import metalio
import playback

try:
    import hardware_mcp as mcp
except ModuleNotFoundError as error:
    if error.name != 'mcp':
        raise
    mcp = None


class Clients(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_RUNTIME_DIR=tmp))
        self.sock = self.enterContext(socket.socket(socket.AF_UNIX))
        self.sock.bind(str(metalio.socket_path()))
        self.sock.settimeout(2)
        self.sock.listen(1)

    def exchange(self, run, cmd):
        seen = []
        def receive():
            with self.sock.accept()[0] as conn:
                conn.settimeout(2)
                with conn.makefile('rb') as stream:
                    seen.append(json.loads(stream.readline()))
                conn.sendall(b'{"status":"denied"}\n')
        thread = threading.Thread(target=receive, daemon=True)
        thread.start()
        reply = run()
        thread.join(3)
        self.assertEqual(seen, [cmd])
        self.assertEqual(reply, {'status': 'denied'})

    def cli(self, *args, stdin=b''):
        output = io.StringIO()
        with patch.object(sys, 'argv', ['metalio', *args]), patch.object(sys, 'stdin', io.TextIOWrapper(io.BytesIO(stdin))), contextlib.redirect_stdout(output):
            self.assertEqual(metalio.main(), 1)
        return json.loads(output.getvalue())

    def test_tts_and_audio(self):
        pcm = b'\x01\x00' * (playback.MAX_OUTPUT // 2)
        cmd = dict(session='default', op='audio.play', pcm=base64.b64encode(pcm).decode())
        path = metalio.socket_path().parent / 'input.wav'
        path.write_bytes(b'test')
        with patch('playback.prepare', return_value=pcm) as prepare:
            self.exchange(lambda: self.cli('audio.speak', '提醒'), cmd)
            prepare.assert_called_once_with(text='提醒')
            self.exchange(lambda: self.cli('audio.play', '-', stdin=b'test'), cmd)
            prepare.assert_called_with(data=b'test')
            self.exchange(lambda: self.cli('audio.play', str(path)), cmd)
            prepare.assert_called_with(data=b'test')

    def test_vibrate(self):
        for args, duration in [((),300), (('--ms','50'),50), (('--ms','2000'),2000)]:
            self.exchange(lambda: self.cli('motor.vibrate', *args), dict(op='motor.vibrate', session='default', ms=duration))

    def test_bad_arguments_never_reach_device(self):
        for args in [('motor.vibrate','--ms','49'), ('motor.vibrate','--ms','2001'), ('status','--ms','300'),
                     ('motor.vibrate','--seconds','1'), ('audio.speak',), ('audio.play',), ('motor.vibrate','x')]:
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                self.cli(*args)
            self.assertEqual(error.exception.code, 2)
        self.assertEqual(self.cli('audio.speak', ' '), {'status':'invalid_text'})
        self.assertEqual(self.cli('audio.play', '-', stdin=b'x'*(playback.MAX_INPUT+1)), {'status':'too_large'})

    @unittest.skipUnless(mcp, 'requires NAS MCP SDK')
    def test_mcp(self):
        def call(tool, **kwargs):
            return asyncio.run(tool(**kwargs))
        self.exchange(lambda: call(mcp.motor_vibrate), dict(op='motor.vibrate',ms=300))
        self.assertEqual(call(mcp.audio_play, audio_base64='file:///tmp/a?'), {'status':'invalid_audio'})
        self.assertEqual(call(mcp.audio_play, audio_base64='x' * 6000000), {'status':'too_large'})
        cmd = dict(op='audio.play', pcm='AQI=')
        with patch('playback.prepare', return_value=b'\x01\x02') as prepare:
            self.exchange(lambda: call(mcp.audio_speak, text='提醒'), cmd)
            prepare.assert_called_once_with(text='提醒')
            self.exchange(lambda: call(mcp.audio_play, audio_base64='dGVzdA=='), cmd)
            prepare.assert_called_with(data=b'test')
