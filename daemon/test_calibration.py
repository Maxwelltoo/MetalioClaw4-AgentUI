import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import capture
from orientation import Calibration, estimate, load_profile, measure_tilt


class CalibrationTests(unittest.TestCase):
    def setUp(self):
        self.profile = Calibration((4.930378, -10.741730, 68.955432),
                                   (.980553642, .976505144, .982620043),
                                   (78.6954, 48.4908, -256.2942), 31.6972)

    def test_profile_is_optional_private_and_invalidated_by_repair(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            key = directory/'key'
            key.touch()
            path = directory/'orientation.json'
            self.assertIsNone(load_profile(directory))
            path.write_text(json.dumps(dict(schema='sc7a20-qmc6309-v1', **vars(self.profile))))
            path.chmod(0o600)
            self.assertEqual(load_profile(directory), self.profile)
            path.chmod(0o644)
            self.assertIsNone(load_profile(directory))
            path.chmod(0o600)
            os.utime(path, (1, 1))
            self.assertIsNone(load_profile(directory))
            for bad in (None, [1, 1], [1, True, 1], [float('nan'), 1, 1], [1, 30, 1]):
                data = dict(schema='sc7a20-qmc6309-v1', **vars(self.profile))
                data['gain'] = bad
                path.write_text(json.dumps(data))
                self.assertIsNone(load_profile(directory))

    def test_measured_rise_run(self):
        points = [(7,746,717),(9,753,726),(4,749,726),(3,750,722),(7,747,723),(6,754,727)]
        samples = [measure_tilt(*v, self.profile) for v in points]
        self.assertAlmostEqual(sum(v['screen_inclination_deg'] for v in samples)/6, 49.1081, delta=.01)
        self.assertEqual(samples[0]['x_mg'], 7)
        self.assertNotIn('screen_inclination_deg', measure_tilt(*points[0]))

    def test_poll_motion_and_freshness(self):
        b = capture.Broker(profile=self.profile)
        for session, axes, expected in [(1,(5,-11,1087),'single_sample'), (1,(5,-11,1088),'consistent'),
                                        (1,(5,1013,69),'changed'), (2,(5,-11,1087),'single_sample')]:
            b.poll(capture.POLL_BODY.pack(4, session, *axes))
            self.assertEqual(b.read_tilt()['tilt_quality'], expected)
        b.last_poll -= 11
        b.poll(capture.POLL_BODY.pack(4, 2, 5, 1013, 69))
        self.assertEqual(b.read_tilt()['tilt_quality'], 'single_sample')
        self.assertIsNone(measure_tilt(1023,-11,69,self.profile)['roll_deg'])

    def test_suspect_samples_do_not_produce_directions(self):
        tilt = measure_tilt(0, 0, 1260, self.profile)
        sample = estimate(tilt, dict(x_uT=0, y_uT=0, z_uT=0), self.profile)
        self.assertEqual(sample['magnetic_quality'], 'field_anomaly')
        self.assertEqual(sample['tilt_quality'], 'acceleration_suspect')
        for field in ('pitch_deg','roll_deg','screen_inclination_deg','yaw_deg','heading_deg'):
            self.assertIsNone(sample[field])

    def test_shutter_snapshot_not_poll_fallback(self):
        for valid, extra in [(1, b''), (1, capture.MAGNETIC.pack(1082,501,-2775)), (0, b'')]:
            with self.subTest(valid=valid,extra=bool(extra)), tempfile.TemporaryDirectory() as root:
                b = capture.Broker(capture.MediaFiles(root), self.profile)
                b.poll(capture.POLL_BODY.pack(4, 2, 5, -11, 1087))
                job = b.job = capture.Job(b'12345678', 1, 0, 2, time.monotonic()+10, None, state='sent')
                jpeg = b'\xff\xd8\xffabc\xff\xd9'
                axes = (7,746,717) if valid else (0,0,0)
                body = capture.UPLOAD_BODY.pack(job.ticket, 1, 0, len(jpeg), valid, *axes) + extra
                request = (bytes([1,12,255,0,0,0,0,0,len(body)])+body).ljust(144,b'\0')
                with patch('capture.receive',return_value=jpeg):
                    self.assertTrue(b._report(None,None,request,b'',None))
                pose = job.result['orientation']
                self.assertLess(len(json.dumps(job.result)),2048)
                if not valid:
                    self.assertIsNone(pose)
                    continue
                self.assertEqual(pose['frame'],'screen')
                self.assertEqual(pose['tilt_quality'],'changed')
                self.assertAlmostEqual(pose['screen_inclination_deg'],49.1,delta=.3)
                self.assertIsNone(pose['heading_deg'])
                self.assertEqual(pose['magnetic_quality'],'heading_unverified' if extra else 'missing')
