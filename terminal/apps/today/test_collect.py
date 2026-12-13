import contextlib
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import collect


class TodayTests(unittest.TestCase):
    def setUp(self):
        self.data = {
            'date': '2032-05-01', 'weekday': '错误', 'day_type': '工作日',
            'dates': {'ok': True, 'expired': False, 'holiday_valid_through': '2032-05-01',
                      'day_type': '劳动节（休息日）', 'recurring': [{'who': 'private'}]},
            'weather': {'ok': True, 'updated': '2032-05-01T08:15+08:00', 'days': [
                {'date': '2032-04-30', 'day_text': '雾'},
                {'date': '2032-05-02', 'day_text': '阵雨', 'low': 14, 'high': 20},
                {'date': '2032-05-01', 'day_text': '晴转多云', 'low': 16, 'high': 25}]},
            'body': {'ok': True, 'steps': {'today': 6842, 'today_date': '2032-04-30'},
                     'sleep': {'asleep_min': 458, 'end': '07:45'},
                     'weight': {'kg': 61.8, 'date': '2032-05-01'}}}

    def test_command_and_fixture(self):
        output = io.StringIO()
        with patch('collect.subprocess.run') as run, contextlib.redirect_stdout(output):
            run.return_value.stdout = json.dumps(self.data).encode()
            self.assertEqual(collect.main(), 0)
            self.assertEqual(run.call_args.args[0], [str(Path.home() / 'workspace/bin/today'), '--json'])
            self.assertLess(run.call_args.kwargs['timeout'], 12)
        self.assertLessEqual(len(output.getvalue().encode()), 3072)
        self.assertEqual(json.loads(output.getvalue()), json.loads(Path('fixture.json').read_text()))

    def test_failure(self):
        for error in (subprocess.TimeoutExpired('test', 9), OSError(), ValueError()):
            with patch('collect.subprocess.run', side_effect=error), contextlib.redirect_stdout(io.StringIO()) as log:
                self.assertEqual(collect.main(), 1)
                self.assertEqual(log.getvalue(), '')
        for data in (None, [], {}, {'date': '2032-02-30'}):
            with self.assertRaises(ValueError):
                collect.collect(data)

    def test_unavailable(self):
        for section in ('dates', 'body', 'weather'):
            self.data[section]['ok'] = False
        self.assertEqual(collect.collect(self.data), {'date': '2032-05-01', 'weekday': '星期六'})

    def test_adjusted_weekend_and_expiry(self):
        dates = self.data['dates']
        dates['day_type'] = '调休上班'
        self.assertEqual(collect.collect(self.data)['calendar'], '调休上班')
        dates['holiday_valid_through'] = '2032-04-30'
        self.assertEqual(collect.collect(self.data)['calendar'], '日历已过期')
        dates['holiday_valid_through'] = None
        self.assertNotIn('calendar', collect.collect(self.data))

    def test_missing_and_invalid(self):
        self.data['body'].update(steps={'today': 99}, sleep={'asleep_min': -1},
                                 weight={'kg': float('nan'), 'date': '2032-05-01'})
        self.data['weather']['days'] = [None, {'date': '2032-05-01', 'day_text': '无\0效', 'low': 5, 'high': 4}]
        result = collect.collect(self.data)
        self.assertFalse({'weather', 'steps', 'sleep', 'weight'} & result.keys())

    def test_dated_zero_and_fallback(self):
        body = self.data['body']
        body['sleep'] = {'asleep_min': 0, 'end': '2032-04-30T10:00'}
        body['steps'] = {'today_date': '2032-05-01', 'today': 0,
                         'yesterday_date': '2032-04-30', 'yesterday': 2147483647}
        result = collect.collect(self.data)
        self.assertEqual(result['steps'], 0)
        self.assertEqual(result['sleep'], '0 小时 00 分')
        self.assertEqual(result['sleep_date'], '2032-04-30')
        for invalid in (True, -1, 2147483648, None):
            body['steps']['today'] = invalid
            result = collect.collect(self.data)
            self.assertEqual((result['steps'], result['steps_date']), (2147483647, '2032-04-30'))
