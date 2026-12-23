import ast
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import socket
import struct
import tempfile
import time
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import metalio as m


class Tests(unittest.TestCase):
    def setUp(self):
        self.key = os.urandom(32)
        self.cipher = AESGCM(self.key)
        self.calls = 0
        self.service = m.Service(self.key, self.sample)

    def sample(self):
        self.calls += 1
        return m.encode(dict(cpu=3, memory=69, hours=4, total=11))

    def wire(self, raw, corrupt=False):
        with socket.socket() as server, socket.socket() as peer, ThreadPoolExecutor(1) as pool:
            server.bind(('127.0.0.1', 0))
            server.listen()
            peer.settimeout(2)
            peer.connect(server.getsockname())
            with server.accept()[0] as conn:
                result = pool.submit(self.service.tcp, conn)
                challenge = peer.recv(16, socket.MSG_WAITALL)
                nonce = os.urandom(12)
                packet = nonce + self.cipher.encrypt(nonce, raw, challenge)
                self.assertEqual(len(packet), 172)
                if corrupt:
                    peer.sendall(packet[:-1] + bytes([packet[-1] ^ 1]))
                    with self.assertRaises(InvalidTag):
                        result.result()
                    return
                peer.sendall(packet[:3])
                peer.sendall(packet[3:])
                result.result()
                # A timed socket can return a short read even with MSG_WAITALL.
                r = m.read_exact(peer, 3105 if raw[1] in (5, 6) else 172, time.monotonic()+2)
                reply = self.cipher.decrypt(r[:12], r[12:], challenge + nonce)
                self.assertEqual(reply[:2], bytes((1, raw[1])))
                if raw[1] in (5, 6):
                    self.assertEqual(len(reply), 3077)
                    size = int.from_bytes(reply[3:5], 'big')
                    self.assertFalse(any(reply[5+size:]))
                    return reply[2], reply[5:5+size]
                self.assertEqual(len(reply), 144)
                self.assertFalse(any(reply[4+reply[3]:]))
                return reply[2], reply[4:4+reply[3]]

    @staticmethod
    def frame(op, body=b'', level=91):
        return (struct.pack('!BBBBHHB', 1, op, level, 1, 720, 720, len(body)) + body).ljust(144, b'\x00')

    def local(self, op, **extra):
        a, b = socket.socketpair()
        with a, b:
            a.settimeout(1)
            a.sendall(json.dumps({'op': op, **extra}).encode() + b'\n')
            self.service.unix(b)
            return json.loads(a.recv(2048))

    def test_status(self):
        self.assertFalse(self.local('status')['online'])
        self.assertEqual(self.wire(self.frame(0)), (0, b''))
        self.assertEqual(self.local('device.info')['width'], 720)
        self.assertEqual(self.local('battery.read')['level'], 91)
        self.wire(self.frame(0, level=255))
        self.assertIsNone(self.local('battery.read')['level'])
        self.service.seen -= 50
        self.assertFalse(self.local('status')['online'])
        self.assertEqual(self.calls, 0)

    def test_messages(self):
        text = '测' * 42 + 'ok'
        self.assertEqual(self.wire(self.frame(3, text.encode())), (0, b''))
        self.assertEqual(self.local('session.recv')['text'], text)
        self.assertEqual(self.local('session.recv')['status'], 'empty')
        self.assertEqual(self.local('session.send', text='回复')['status'], 'ok')
        self.assertEqual(self.wire(self.frame(4)), (0, '回复'.encode()))
        self.assertEqual(self.wire(self.frame(4)), (3, b''))
        self.assertEqual(self.local('session.send', text=text+'a')['status'], 'denied')
        self.assertEqual(self.local('session.recv', session='other')['status'], 'denied')
        for _ in range(m.QUEUE_LIMIT):
            self.service.device(self.frame(3, b't'))
            self.local('session.send', text='t')
        self.assertEqual(self.wire(self.frame(3, b'f'))[0], 4)
        self.assertEqual(self.local('session.send', text='t')['status'], 'busy')

    def test_auth_and_validation(self):
        self.wire(self.frame(3, b'test'), corrupt=True)
        for raw in [self.frame(0)[:-1]+b'x', self.frame(3,b'\xff'), self.frame(3,b''),
                    self.frame(3,b'a'*129), self.frame(3,b'\0'), self.frame(5), self.frame(0,level=101),
                    self.frame(2,b'command'), b'\x02'+self.frame(0)[1:]]:
            self.assertEqual(self.wire(raw), (2, b''))
        self.assertFalse(self.local('status')['online'])
        self.assertEqual(self.local('session.recv')['status'], 'empty')

    def test_sample(self):
        expected = struct.pack('!B10H', 1, 3, 69, 65535, 65535, 4, 65535, 11, 65535, 65535, 65535)
        for _ in range(2):
            self.assertEqual(self.wire(self.frame(1)), (0, expected))
        self.assertEqual(self.calls, 1)
        with self.service.sample_lock:
            self.assertEqual(self.wire(self.frame(1)), (4, b''))
        self.service.expiry = 0
        self.service.sampler = lambda: m.encode({})
        self.assertEqual(self.wire(self.frame(1)), (1, b''))
        with self.assertRaises(ValueError):
            m.encode(dict(cpu=102, memory=2))

    def test_uptime(self):
        code, payload = self.wire(self.frame(2))
        self.assertEqual(code, 0)
        self.assertAlmostEqual(struct.unpack('!I', payload)[0], time.clock_gettime(time.CLOCK_BOOTTIME), delta=2)

    def test_private_config(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            p = Path(tmp)
            (p/'key').write_bytes(self.key)
            (p/'key').chmod(0o600)
            (p/'address').write_text('192.168.1.5\n')
            self.assertEqual(m.configuration(p)[0], '192.168.1.5')
            (p/'key').chmod(0o644)
            with self.assertRaises(ValueError):
                m.configuration(p)
            (p/'address').write_text('0.0.0.0')
            with self.assertRaises(ValueError):
                m.configuration(p)
            with patch.dict(os.environ, XDG_RUNTIME_DIR=tmp):
                self.assertEqual(m.socket_path(), p/'metalio/control.sock')

    def test_cli(self):
        import subprocess
        import sys
        with tempfile.TemporaryDirectory(dir='.') as tmp:
            env = dict(os.environ, XDG_RUNTIME_DIR=os.path.relpath(tmp))
            with patch.dict(os.environ, env), socket.socket(socket.AF_UNIX) as server:
                server.bind(str(m.socket_path()))
                server.listen()
                server.settimeout(3)
                def exchange():
                    with server.accept()[0] as conn:
                        self.service.unix(conn)
                def run(op, text=''):
                    with ThreadPoolExecutor(1) as pool:
                        future = pool.submit(exchange)
                        response = subprocess.check_output([sys.executable, '-B', 'metalio.py', op],
                                                           input=text.encode(), timeout=5)
                        future.result()
                        return json.loads(response)
                self.assertEqual(run('status')['session'], 'default')
                self.wire(self.frame(3, '你好'.encode()))
                self.assertEqual(run('session.recv')['text'], '你好')
                self.assertEqual(run('session.send', '收到\n')['status'], 'ok')
                self.assertEqual(self.wire(self.frame(4))[1], '收到'.encode())

    def test_python311_syntax(self):
        ast.parse(Path(m.__file__).read_text(), feature_version=(3,11))


if __name__ == '__main__':
    unittest.main()
