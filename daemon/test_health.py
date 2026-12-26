import json
import struct
import unittest
from unittest.mock import patch

import health


def frame(boot=0x12345678, uptime=120, start=1):
    # 1000 s media age, -231 mA, charging and discharging flags both set on purpose.
    header = struct.pack('!4B12I8sBBHhHI', 1, 11, 12, 127, boot, uptime, 21407, 12288, 5779,
                         17681588, 17301504, 11615260, 4096, 1000, 8, 7,
                         bytes(range(8)), 44, 0, 3854, -231, 0, 248)
    return header + b''.join(struct.pack('!IIBBI', start+i, 5+i, 2+i, 0, 500+i) for i in range(4))


class TestHealth(unittest.TestCase):
    def setUp(self):
        self.h = health.Health()

    def test_service_compatibility(self):
        import metalio
        s = metalio.Service(bytes(32))
        def send(op, data=b''):
            return s.device((struct.pack('!BBBBHHB', 1, op, 50, 1, 720, 720, len(data))+data).ljust(144, b'\0'))
        self.assertEqual(send(0, frame()[:-1])[0], metalio.DENIED)
        self.assertIsNone(s.seen)
        self.assertEqual(send(0), (0, b''))
        self.assertFalse(s.command({'op':'health'})['online'])
        with patch.object(s, 'metrics', return_value=(0, bytes(21))):
            self.assertEqual(send(1, frame()), (0, bytes(21)))
        self.assertTrue(s.command({'op':'health'})['online'])
        with patch('health.time.monotonic', return_value=s.seen + 46):
            self.assertEqual(send(11, bytes(8))[0], metalio.EMPTY)
            self.assertFalse(s.command({'op':'health'})['online'])
            self.assertTrue(s.command({'op':'status'})['online'])

    def test_snapshot(self):
        self.assertEqual(len(frame()), 128)
        self.assertTrue(self.h.ingest(frame()))
        r = self.h.read()
        self.assertEqual((r['status'], r['reset_reason'], r['media_stage']), ('ok','usb','capture'))
        self.assertEqual(r['elf_sha256_prefix'], '0001020304050607')
        self.assertEqual((r['internal_min_free'],r['psram_free'],r['lan_recoveries']), (5779,17681588,7))
        self.assertEqual(r['battery'], dict(level=44, voltage_mv=3854, current_ma=-231,
                         age_ms=248, charging=True, discharging=True, external_power=True))
        self.assertEqual(r['events'][-1]['code'],'playback_failure')
        r['events'][0].clear()
        r['battery'].clear()
        self.assertEqual(self.h.read()['battery']['level'],44)
        self.assertEqual(self.h.read()['events'][0]['code'],'boot')

    def test_missing(self):
        f = bytearray(frame())
        f[3] = 0
        f[40:44] = b'\xff' * 4
        f[60:] = b'\xff' + bytes(7) + b'\xff' * 4 + bytes(56)
        self.assertTrue(self.h.ingest(f))
        r = self.h.read()
        self.assertTrue(all(v is None for v in r['battery'].values()))
        self.assertIsNone(r['media_poll_age_s'])
        self.assertEqual(len(r['events']),1)

    @patch('health.time.monotonic')
    def test_age_and_bad_packets(self, clock):
        self.assertIsNone(self.h.read()['age_s'])
        clock.return_value = 10
        self.assertTrue(self.h.ingest(frame()))
        clock.return_value = 54.99
        self.assertTrue(self.h.read()['online'])
        for bad in (None, '', b'', frame()[:-1], frame()+b'\0', frame(uptime=119)):
            self.assertFalse(self.h.ingest(bad))
        for offset, value in [(0,2),(1,16),(2,19),(3,255),(3,95),(3,119),(3,111),
                              (60,101),(61,1),(67,1),(75,0),(79,121),(80,9),(81,1),(89,5)]:
            bad = bytearray(frame())
            bad[offset] = value
            self.assertFalse(self.h.ingest(bad), offset)
        bad = bytearray(frame())
        bad[72:86] = bytes(14)
        self.assertFalse(self.h.ingest(bad))
        clock.return_value = 55
        self.assertEqual(self.h.read()['age_s'],45)
        self.assertEqual(self.h.read()['status'],'unavailable')

    def test_dedup_and_boot(self):
        for _ in range(3):
            self.assertTrue(self.h.ingest(frame()))
        self.assertEqual(len(self.h.read()['events']),5)
        self.assertTrue(self.h.ingest(frame(start=2)))
        self.assertEqual([e['seq'] for e in self.h.read()['events']],list(range(6)))
        self.assertTrue(self.h.ingest(frame(boot=1,uptime=20)))
        self.assertEqual([e['seq'] for e in self.h.read()['events']],[5,0,1,2,3,4])

    def test_wrap(self):
        data = bytearray(frame())
        for index, seq in enumerate([0xfffffffe,0xffffffff,1,2]):
            struct.pack_into('!I',data,72+14*index,seq)
        self.assertTrue(self.h.ingest(data))
        self.assertTrue(self.h.ingest(data))
        self.assertEqual(len(self.h.read()['events']),5)

    def test_largest_line(self):
        for first in (0xfffffff9,0xfffffffc):
            data = bytearray(frame(0xffffffff, 0xffffffff, first))
            data[1:3] = bytes([5,9])
            data[12:60] = b'\xff'*48
            struct.pack_into('!BBHhHI',data,60,100,0,65535,-32768,0,0xfffffffe)
            for i in range(4):
                struct.pack_into('!IIBBI',data,72+14*i,first+i,0xffffffff,5,0,0xffffffff)
            self.assertTrue(self.h.ingest(data))
        result = self.h.read()
        result.update(status='unavailable', online=False, age_s=0xffffffff, media_poll_age_s=0xfffffffe)
        self.assertEqual(len(result['events']),6)
        self.assertLess(len(json.dumps(result).encode())+1,2048)
