import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import standby

HEADER = '1 0123456789abcdef 1000 1\n'
ROW = '1 2 0 1000 3 2 0 0 1 800 -16000 -64000000 500000 2 1 3900 4100 -12 -8'


class StandbyTest(unittest.TestCase):
    def test_report(self):
        snapshot = standby.decode(HEADER + ROW, 42)
        awake, grace, offline = standby.summarize(snapshot)
        self.assertEqual(snapshot['boot'], 42)
        self.assertIsNone(awake['mean_mw'])
        self.assertIsNone(grace['mah'])
        self.assertEqual(offline['mean_ma'], -10)
        self.assertEqual(offline['mean_mw'], -40)
        self.assertAlmostEqual(offline['mah'], -8/3600)
        self.assertEqual(offline['sleep'], 0.5)
        self.assertEqual(offline['missing_ms'], 200)
        self.assertEqual(list(standby.summarize(snapshot, 0.81))[2]['excluded'], 1)

    def test_filters_and_weighting(self):
        rows = [ROW, '2 2 1000 1200 2 2 0 0 0 200 -8000 -32000000 0 0 0 4000 4000 -20 -20',
                '3 2 1200 1300 3 2 1 0 0 90 -900 -3600000 0 0 0 4000 4000 -5 -5',
                '4 2 1300 1400 3 2 0 1 0 90 -900 -3600000 0 0 0 4000 4000 -5 -5',
                '5 3 1400 1500 2 2 0 0 0 90 -900 -3600000 0 0 0 4000 4000 -5 -5',
                '6 0 1500 1600 1 1 0 0 0 0 0 0 0 0 0 4000 4000 -5 -5']
        snapshot = standby.decode('1 0123456789abcdef 1600 6\n' + '\n'.join(rows), 1)
        awake, _, offline = standby.summarize(snapshot, 0)
        self.assertIsNone(awake['mean_ma'])
        self.assertEqual(offline['excluded'], 2)
        self.assertEqual(offline['mean_ma'], -12)
        self.assertEqual(offline['mean_mw'], -48)

    def test_empty_transition(self):
        snapshot = standby.decode(HEADER + '49 3 1000 1000 ' + '0 ' * 15, 42)
        self.assertTrue(all(row['mean_ma'] is None for row in standby.summarize(snapshot)))

    def test_invalid(self):
        report = HEADER + ROW
        for bad in (report[:-3], report.replace('abcdef', 'ABCDEF'), report.replace('1 2 ', '1 4 ', 1),
                    report.replace('3 2 0', '4 2 0'), report.replace(' 800 ', ' 1001 '), HEADER):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                standby.decode(bad, 1)

    def test_offline_snapshots_are_independent(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'test.json'
            path.write_text(json.dumps(standby.decode(HEADER + ROW, 7)), encoding='utf-8')
            output = io.StringIO()
            with patch.object(sys, 'argv', ['standby.py', 'compare', str(path), str(path)]), contextlib.redirect_stdout(output):
                standby.main()
            self.assertEqual(output.getvalue().count('covered_ms=800/1000'), 2)

    def test_authenticated_export(self):
        try:
            import client
        except ImportError as exc:
            self.skipTest(str(exc))
        self.assertEqual(client.OPS.index('standby'), 15)
        with tempfile.TemporaryDirectory() as folder, patch('wireless.load', return_value=('mock', bytes(32))), \
                patch('client.pair') as pair, patch.object(client.Client, 'call', autospec=True) as call:
            def reply(instance, op):
                self.assertEqual(op, 'standby')
                instance.boot = 42
                return {'detail': HEADER + ROW}, b''
            call.side_effect = reply
            path = Path(folder) / 'report.json'
            standby.export(path)
            self.assertEqual(json.loads(path.read_text(encoding='utf-8')), standby.decode(HEADER + ROW, 42))
            call.side_effect = RuntimeError('private detail')
            with self.assertRaises(SystemExit) as error:
                standby.export(path)
            self.assertNotIn('private detail', str(error.exception))
            pair.assert_not_called()


if __name__ == '__main__':
    unittest.main()
