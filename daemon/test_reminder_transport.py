"""Loopback only: no speaker, microphone or hardware access."""
import base64
import json
import socket
import struct
import threading
import time
import unittest

import capture
import metalio
from voice_wire import receive


class Reminders(unittest.TestCase):
    def setUp(self):
        self.service = metalio.Service(bytes(32))
        self.b = self.service.capture
        self.poll = capture.POLL_BODY.pack(64 | 16, 1, 0, 0, 0)
        self.b.poll(self.poll)

    def request(self, cmd):
        client, server = socket.socketpair()
        self.addCleanup(server.close)
        self.addCleanup(client.close)
        client.settimeout(4)
        def serve():
            try:
                self.service.unix(server)
            except BrokenPipeError:
                if client.fileno() != -1:
                    raise
        worker = threading.Thread(target=serve, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 2)
        client.sendall(json.dumps(cmd).encode()+b'\n')
        with self.b.cv:
            self.assertTrue(self.b.cv.wait_for(lambda: self.b.job is not None, 2))
        return client, self.b.poll(self.poll)

    def download(self, ticket, pcm):
        a, b = socket.socketpair()
        with a, b:
            a.settimeout(4)
            t = threading.Thread(target=self.service.tcp, args=(b,), daemon=True)
            t.start()
            challenge = a.recv(16)
            nonce = bytes(12)
            body = (bytes([1,13,255,0,0,0,0,0,8])+ticket).ljust(144,b'\0')
            a.sendall(nonce + self.service.cipher.encrypt(nonce,body,challenge))
            data = receive(a,self.service.cipher,challenge+nonce+b'R',4,metalio.read_exact)
            self.assertEqual(int.from_bytes(data,'big'),len(pcm) if pcm else 300)
            out = bytearray()
            for i in range(0,len(pcm),4096):
                packet = metalio.read_exact(a,min(4096,len(pcm)-i)+28,time.monotonic()+2)
                out.extend(self.service.cipher.decrypt(packet[:12],packet[12:],challenge+nonce+b'R'+struct.pack('!I',1+i//4096)))
            self.assertEqual(out,pcm)
            t.join(2)
            self.assertFalse(t.is_alive())

    def report(self, client, job, result, expected):
        body = capture.UPLOAD_BODY.pack(job[:8], job[8], result, 0, 0, 0, 0, 0)
        req = (bytes([1,12,255,0,0,0,0,0,len(body)])+body).ljust(144,b'\0')
        ok = self.b._report(None,None,req,b'',None)
        self.assertEqual(ok,expected!='failed')
        self.assertEqual(json.loads(client.recv(256))['status'],expected)
        self.assertFalse(self.b._report(None,None,req,b'',None))

    def test_round_trip(self):
        self.assertTrue(self.b.policy()['playback_auto'])
        self.assertFalse(self.b.policy()['vibration_auto'])
        for pcm in (bytes(960000),bytes(4098),b''):
            cmd = dict(op='audio.play',pcm=base64.b64encode(pcm).decode()) if pcm else dict(op='motor.vibrate',ms=300)
            client,job = self.request(cmd)
            self.assertEqual(job[8:],struct.pack('!BBI',4 if pcm else 5,(len(pcm)+31999)//32000,len(pcm) or 300))
            if pcm:
                self.assertGreater(self.b.job.deadline - time.monotonic(), 15 + 10 + 30 + 3)
                self.assertGreater(capture.CLIENT_TIMEOUT, capture.QUEUE + capture.PLAY_EXECUTION)
            self.download(job[:8],pcm)
            self.report(client,job,0,'ok')

    def test_no_implicit_consent_or_replay(self):
        for code,expect in ((1,'denied'),(2,'cancelled'),(0,'failed')):
            client,job = self.request(dict(op='motor.vibrate',ms=50))
            self.report(client,job,code,expect)
        client,job = self.request(dict(op='motor.vibrate',ms=50))
        client.close()
        with self.b.cv:
            self.assertTrue(self.b.cv.wait_for(lambda:self.b.job is None,1))
        self.assertEqual(self.b.poll(self.poll),b'')

    def test_bounds_and_old_firmware(self):
        for ms in (49,2001,True,None):
            self.assertEqual(self.service.command(dict(op='motor.vibrate',ms=ms))['status'],'denied')
        for pcm in ('', '***', 'YQ==', 'A'*1280004):
            self.assertEqual(self.service.command(dict(op='audio.play',pcm=pcm))['status'],'denied')
        self.b.poll(bytes(8))
        self.assertEqual(self.service.command(dict(op='motor.vibrate',ms=100))['status'],'unavailable')
