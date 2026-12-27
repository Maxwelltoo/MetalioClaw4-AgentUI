"""Three-state device permissions, using synthetic LAN and Unix commands only."""
import itertools
import struct
import time
import unittest

import capture
import metalio


class Permissions(unittest.TestCase):
    def setUp(self):
        self.service = metalio.Service(bytes(32), media=object())
        self.b = self.service.capture

    def poll(self, flags, deny=None, extra=b''):
        payload = capture.POLL_BODY.pack(flags, 9, 0, 0, 1000)
        if deny is not None:
            payload += bytes([deny])
        payload += extra
        header = struct.pack('!BBBBHHB', 1, capture.POLL, 60, 0, 720, 720, len(payload))
        return self.service.device((header + payload).ljust(144, b'\0'))

    def status(self):
        return self.service.command({'op': 'status'})

    def test_matrix(self):
        for states in itertools.product(('ask', 'deny', 'allow'), repeat=4):
            deny = sum(1 << i for i, state in enumerate(states) if state == 'deny')
            auto = sum(bit for bit, state in zip((1,2,16,32), states) if state == 'allow')
            self.assertEqual(self.poll(0xcc | auto, deny), (metalio.EMPTY, b''))
            s = self.status()
            self.assertEqual(s['permissions'], dict(zip(('camera','microphone','playback','vibration'), states)))
            self.assertTrue(s['magnetic_available'])
            self.assertEqual(self.b.read_tilt()['z_mg'], 1000)
            for name, state in zip(('camera_auto','audio_auto','playback_auto','vibration_auto'), states):
                self.assertEqual(s[name], state == 'allow')
            self.assertEqual(capture.playback_block(s), 'denied' if states[2] == 'deny' else None)

    def test_bad_policy_does_not_refresh(self):
        for flags,deny in [(128,None),(192,None),(64,0),(128,0),(192,16),(192,128),
                           (193,1),(194,2),(208,4),(224,8)]:
            self.assertEqual(self.poll(flags,deny), (metalio.DENIED, b''))
        self.assertEqual(self.poll(192,0,b'\0'), (metalio.DENIED, b''))
        self.assertIsNone(self.service.seen)
        self.assertIsNone(self.b.last_poll)

    def test_unavailable_and_legacy(self):
        self.assertIsNone(self.status()['permissions'])
        self.poll(192,15)
        self.b.last_poll -= 11
        self.assertIsNone(self.status()['permissions'])
        self.assertEqual(capture.playback_block(self.status()), 'unavailable')
        self.assertEqual(self.service.command({'op':'camera.capture'}), {'status':'unavailable'})
        self.poll(127)
        self.assertIsNone(self.status()['permissions'])
        self.assertTrue(self.status()['camera_auto'])
        self.assertIsNone(capture.playback_block(self.status()))
        self.poll(3)
        self.assertEqual(capture.playback_block(self.status()), 'unavailable')

    def test_deny_before_queue_and_on_revoke(self):
        for kind, bit, cmd in [(1,1,dict(op='camera.capture')), (2,2,dict(op='audio.record')),
                               (4,4,dict(op='audio.play',pcm='AAA=')), (5,8,dict(op='motor.vibrate',ms=100))]:
            self.poll(192, bit)
            self.assertEqual(self.service.command(cmd), {'status':'denied'})
            self.assertIsNone(self.b.job)
            for state in ('queued', 'sent'):
                self.poll(192, 0)
                job = self.b.job = capture.Job(bytes(8), kind, 0, 9, time.monotonic()+5, None, state=state)
                self.assertEqual(self.poll(192, bit), (metalio.EMPTY, b''))
                self.assertEqual(job.result, {'status':'denied'})
                self.assertIsNone(self.b.job)
        self.b.job = capture.Job(bytes(8), 3, 0, 9, time.monotonic()+5, None)
        self.assertEqual(self.poll(200, 15)[0], metalio.OK)
