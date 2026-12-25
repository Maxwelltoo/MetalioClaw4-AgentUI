import csv
import gzip
import io
import json
import tempfile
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
    def test_jsonl_live_archive_and_probe_filter(self):
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp)
            archive = config/'usage-archive'
            archive.mkdir()
            archived = dict(t=(NOW-timedelta(hours=12)).isoformat(), model='glm-5',
                            provider='p', **{'in':10,'out':4,'cache_read':0,'cache_write':0})
            with gzip.open(archive/'usage-000001.jsonl.gz', 'wb') as stream:
                stream.write(json.dumps(archived).encode()+b'\n')
            live = config/'usage.jsonl'
            current = dict(t=NOW.isoformat(), model='glm-5', provider='p', **{
                'in':20,'out':8,'cache_read':2,'cache_write':0,'cost':0.25})
            probe = current | {'source':'probe'}
            live.write_bytes(b'\n'.join(json.dumps(row).encode() for row in (current,probe)) + b'\npartial')
            prices_file = config/'catalog-asks-v1.json'
            ask_key = '\0'.join(['p', 'p', 'glm-5', '', '', '', '', '0', '0'])
            prices_file.write_text(json.dumps({
                'Asks': {
                    ask_key: json.dumps({
                        'p': {'input': 1000.0, 'output': 2000.0, 'cache_read': 100.0, 'cache_write': 0.0}
                    })
                }
            }))
            old=(collect.CONFIG,collect.LEDGER,collect.PRICE_CACHE)
            collect.CONFIG,collect.LEDGER,collect.PRICE_CACHE=config,live,prices_file
            try:
                rows=list(collect._jsonl_rows(NOW))
                self.assertEqual(len(rows),2)
                result=collect.summarize(rows,'',NOW)
                self.assertEqual(result['total']['calls'],2)
                self.assertEqual(result['total']['tokens'],'44')
                self.assertEqual(result['usage']['input'],'30')
                self.assertEqual(result['usage']['write'],'0')
                self.assertEqual(result['total']['usd'],'0.268')
            finally:
                collect.CONFIG,collect.LEDGER,collect.PRICE_CACHE=old

    def test_direct_empty_ledger_and_quota_filtering(self):
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp)
            live = config/'usage.jsonl'
            live.write_bytes(b'')
            quotas_file = config/'quotas.json'
            quotas_file.write_text(json.dumps({
                'codex|private@example.invalid': {
                    'at': NOW.isoformat(),
                    'quota': {'provider': 'codex', 'windows': [{'name': '5 hours', 'used': 25}]}
                },
                'stale|old@example.invalid': {
                    'at': (NOW - timedelta(days=3)).isoformat(),
                    'quota': {'provider': 'claude', 'windows': [{'name': '7 days', 'used': 90}]}
                },
                'balance|user@example.invalid': {
                    'at': NOW.isoformat(),
                    'quota': {'provider': 'other', 'windows': []}
                },
            }))
            old = (collect.CONFIG, collect.LEDGER, collect.QUOTAS, collect.PRICE_CACHE)
            collect.CONFIG, collect.LEDGER, collect.QUOTAS, collect.PRICE_CACHE = (
                config, live, quotas_file, config/'missing.json')
            try:
                rows = list(collect._jsonl_rows(NOW))
                self.assertEqual(rows, [])
                result = collect.summarize(rows, '', NOW)
                self.assertEqual(result['total'], dict(calls=0, missing=0))
                qrows = collect._quota_rows(NOW)
                self.assertEqual(len(qrows), 1)
                self.assertEqual(qrows[0]['agent'], 'codex')
                subs = collect.subscriptions(qrows)
                self.assertEqual(subs['accounts'], [dict(name='codex-01', windows=['5h 25%'])])
                self.assertNotIn('private', json.dumps(subs))
            finally:
                collect.CONFIG, collect.LEDGER, collect.QUOTAS, collect.PRICE_CACHE = old

    def test_streaming_csv(self):
        header = sorted(collect.REQUIRED)
        row = dict.fromkeys(header, '1')
        row.update(time=NOW.isoformat(), model='glm-5', handed_on='false', error='false')
        lines = iter([','.join(header), ','.join(row[k] for k in header)])
        self.assertEqual(collect.summarize(lines, '', NOW)['total']['calls'], 1)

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
        self.assertEqual(len(d['models']), 9)
        self.assertNotIn('private', json.dumps(d))
        self.assertLess(len(json.dumps(d).encode()), 3072)
        self.assertEqual(collect.quotas('5h ∞ 7d --'), {})

    def test_counts_and_weighted_hit_rate(self):
        d = sample({}, dict(input_tokens=0, cache_read_tokens=12, cache_write_tokens=0))
        self.assertEqual(d['usage'], dict(input='20', output='16', read='27', write='3', hit='54.0%'))
        self.assertNotIn('hit', sample(dict(input_tokens=0, cache_write_tokens=0, cache_read_tokens=0))['usage'])
        self.assertNotIn('hit', sample(dict(input_tokens=''))['usage'])
        self.assertEqual(sample(dict(output_tokens=''))['usage']['hit'], '39.5%')

    def test_public_models(self):
        d = sample(*(dict(served_model=n) for n in ('ab-minimax-m4','gemini-4-neon',
                    'qwen/qwen3.8-27b','deepseek-v4.1-flash','grok-4.7@500k',
                    'private-a','private-b','deepseek/deepseek-v4.1-flash')))
        self.assertEqual(d['model_count'],7)
        self.assertEqual(d['models'][0]['name'], 'deepseek-v4.1-flash')
        self.assertEqual(d['models'][0]['calls'],2)
        self.assertNotIn('private', json.dumps(d))
        self.assertEqual(sum('未识别' in v['name'] for v in d['models']),2)

    def test_budget(self):
        for count, accounts, windows in [(16,11,3),(88,24,32),(40,0,0)]:
            d = sample(*(dict(model=f'glm-{i}',cost_usd='') for i in range(count)))
            d.update(collect.subscriptions([dict(agent='codex', windows=[dict(used=2)]*windows)]*accounts))
            raw=collect.encode(d)
            data=json.loads(raw)
            self.assertLessEqual(len(raw),3072)
            self.assertLessEqual(collect.nodes(data),160)
            self.assertEqual(data['model_count'],count)
            self.assertEqual(data['total']['calls'],count)
            self.assertEqual(len({len(data[k]) for k in ('names','costs','calls','tokens')}),1)
            self.assertEqual(data['partial'], (1<<len(data['names']))-1)
            if count==16:
                self.assertEqual(len(data['names']),count)
                self.assertEqual(len(data['accounts']),accounts)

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
        for d in (json.loads(Path('fixture.json').read_text()), sample(), sample({}, line='5h 0%'),json.loads(collect.encode(sample({})))):
            validator.validate(d)
            self.assertFalse(validator.is_valid(d | {'simulated': True}))
