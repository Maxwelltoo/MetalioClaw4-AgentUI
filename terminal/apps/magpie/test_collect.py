import csv
import io
import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import collect

NOW = datetime.fromisoformat('2026-01-01T02:30:00+08:00')


def sample(*rows, line=''):
    stream = io.StringIO()
    defaults = dict(time=NOW.isoformat(), model='qwen-3', served_model='', status=200,
                    input_tokens=20, output_tokens=8, reasoning_tokens=5, cache_write_tokens=3,
                    cache_read_tokens=15, handed_on='false', cost_usd='0.02', error='false',
                    provider_account='private@example.invalid', tries='')
    writer = csv.DictWriter(stream, defaults.keys())
    writer.writeheader()
    for row in rows:
        writer.writerow(defaults | row)
    return collect.summarize(stream.getvalue(), line, NOW)


class Tests(unittest.TestCase):
    def test_retry(self):
        d = sample(dict(handed_on='true', error='true', status=502),
                   dict(tries=2, served_model='glm-5'), dict(status=0),
                   dict(status=200, error='true', cost_usd=''))
        self.assertEqual(d['total'], dict(calls=3, tokens='184', usd='0.060', missing=1))
        self.assertEqual((d['failed'], d['forwarded']), (1, 1))
        self.assertEqual(d['models'][1]['name'], 'glm-5')

    def test_empty_missing_zero(self):
        self.assertEqual(sample()['total'], dict(calls=0, missing=0))
        self.assertEqual(sample(dict(cost_usd='', input_tokens=''))['total'], dict(calls=1, missing=1))
        self.assertEqual(sample(dict(cost_usd='0'))['total']['usd'], '0.000')
        self.assertEqual(sample(dict(cost_usd='0.000001'))['total']['usd'], '<0.001')

    def test_timezones(self):
        d = sample(*(dict(time=(NOW-timedelta(hours=i)).astimezone(collect.timezone.utc).isoformat())
                     for i in (0, 5, 6, 12, 18, 24)))
        self.assertEqual([v['calls'] for v in d['trend']], [2, 1, 1, 2])
        with self.assertRaises(ValueError):
            sample(dict(time=(NOW-timedelta(hours=25)).isoformat()))

    def test_privacy_and_limits(self):
        d = sample(dict(model='private-alias'), *(dict(model=f'glm-{n}', cost_usd=n) for n in range(8)),
                   line='private* 5h 0% 7d 82% | private 5h 98% 7d 110% 30d 82%')
        self.assertEqual((d['peak_5h'], d['seen_5h'], d['peak_7d'], d['seen_7d']), (98, 2, 82, 1))
        self.assertEqual(len(d['models']), 4)
        self.assertNotIn('private', json.dumps(d))
        self.assertLess(len(json.dumps(d).encode()), 3072)
        self.assertEqual(collect.quotas('5h ∞ 7d --'), {})

    def test_invalid(self):
        for row in (dict(cost_usd='NaN'), dict(output_tokens=-2), dict(time='invalid')):
            with self.assertRaises(ValueError):
                sample(row)
        with self.assertRaises(ValueError):
            collect.summarize('', '', NOW)

    def test_quota_accounts(self):
        rows = [dict(agent='codex',user='private@example.invalid',windows=[
            dict(name='5 hours',used=0),dict(name='7 days',used=41.5),dict(name='private',used=None)])]*12
        data = collect.subscriptions(rows)
        self.assertEqual(len(data['accounts']), 12)
        self.assertEqual(data['accounts'][-1], dict(name='codex-12',windows=['5h 0%', '7d 41.5%', 'W3 --']))
        self.assertNotIn('private',json.dumps(data))

    def test_quota_rejects_unbounded_labels(self):
        self.assertEqual(collect.quotas('account 5h 12% status 7d 18%').get('accounts', []), [])

    def test_schema(self):
        try:
            from jsonschema import Draft202012Validator as Validator
        except ImportError:
            self.skipTest('install jsonschema for schema validation')
        schema = json.loads(Path('schema.json').read_text())
        Validator.check_schema(schema)
        validator = Validator(schema)
        for d in (json.loads(Path('fixture.json').read_text()), sample(), sample({}, line='5h 0%')):
            validator.validate(d)
            self.assertFalse(validator.is_valid(d | {'simulated': True}))
