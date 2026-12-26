import json
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path

import capture


class CaptureTests(unittest.TestCase):
    def test_poll_session_flags_and_tilt(self):
        b = capture.Broker()
        reply = b.poll(capture.POLL_BODY.pack(0b1100, 7, 0, 0, 1000))
        self.assertEqual(reply, b'')
        state = b.read_tilt()
        self.assertEqual(state['status'], 'ok')
        self.assertEqual(state['frame'], 'sensor')
        self.assertFalse(b.policy()['camera_auto'])
        self.assertTrue(b.policy()['magnetic_available'])
        self.assertTrue(b.policy()['capture_online'])
        with b.cv:
            b.last_poll -= 11
        self.assertEqual(b.read_tilt()['status'], 'unavailable')

    def test_magnetic_request_round_trip_and_session_drop(self):
        b = capture.Broker()
        b.poll(capture.POLL_BODY.pack(8, 4, 0, 0, 1000))
        out = []
        def run():
            out.append(b.request('magnetic.read', 0, None))
        thread = threading.Thread(target=run)
        thread.start()
        for _ in range(50):
            with b.cv:
                if b.job is not None:
                    break
            time.sleep(.01)
        job = b.poll(capture.POLL_BODY.pack(8, 5, 0, 0, 1000))
        self.assertEqual(job, b'')
        thread.join(1)
        self.assertEqual(out, [{'status': 'unavailable'}])

    def test_magnetic_dispatch_shape(self):
        b = capture.Broker()
        b.poll(capture.POLL_BODY.pack(8, 4, 0, 0, 1000))
        out = []
        thread = threading.Thread(target=lambda: out.append(b.request('magnetic.read', 0, None)))
        thread.start()
        for _ in range(50):
            with b.cv:
                if b.job is not None: break
            time.sleep(.01)
        job = b.poll(capture.POLL_BODY.pack(8, 4, 0, 0, 1000))
        self.assertEqual(len(job), capture.JOB_BODY.size)
        ticket, kind, seconds = capture.JOB_BODY.unpack(job)
        self.assertEqual((len(ticket), kind, seconds), (8, 3, 0))
        with b.cv:
            b._finish(b.job, 'cancelled')
        thread.join(1)

    def test_dispatch_deadline_only_shortened_for_magnetic(self):
        for kind, seconds in ((1, 45), (2, 45), (3, 6)):
            with self.subTest(kind=kind):
                broker = capture.Broker()
                broker.job = capture.Job(b'12345678', kind, int(kind == 2), 4,
                                         time.monotonic() + 8, None)
                self.assertTrue(broker.poll(capture.POLL_BODY.pack(8, 4, 0, 0, 1000)))
                self.assertEqual(broker.job.deadline, broker.last_poll + seconds)

    def test_media_file_bounds_and_wav_format(self):
        with tempfile.TemporaryDirectory() as temp:
            files = capture.MediaFiles(temp)
            jpg = files.save(1, b'\xff\xd8\xffdemo\xff\xd9')
            self.assertEqual(Path(jpg['path']).stat().st_mode & 0o777, 0o600)
            wav = files.save(2, b'\0\0' * 16000)
            self.assertEqual(wav['mime'], 'audio/wav')
            self.assertLess(wav['bytes'], 40000)
            with self.assertRaises(ValueError):
                files.save(1, b'not-jpeg')

    def test_invalid_upload_length(self):
        b = capture.Broker()
        b.poll(capture.POLL_BODY.pack(8, 1, 0, 0, 1000))
        result = []
        def run():
            result.append(b.request('camera.capture', 0, None))
        t = threading.Thread(target=run); t.start()
        for _ in range(50):
            with b.cv:
                if b.job is not None: break
            time.sleep(.01)
        ticket = b.poll(capture.POLL_BODY.pack(1, 1, 0, 0, 1000))
        # Session changed before dispatch, so the original request cannot proceed.
        t.join(1)
        self.assertEqual(result, [{'status': 'unavailable'}])
        self.assertEqual(ticket, b'')


if __name__ == '__main__':
    unittest.main()
