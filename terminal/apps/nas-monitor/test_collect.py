import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import collect

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[2] / 'daemon'))
from sources import Collector, pack


class ContainerCollect(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.validator = Collector(ROOT).validator

    def check(self, data):
        self.validator.validate(data)
        raw = pack(data)  # Uses the service's real depth, node and UTF-8 byte limits.
        self.assertEqual(raw, collect.encode(data))
        self.assertLessEqual(len(raw), 3072)
        return data

    def sample(self, ps, stats=None):
        commands = []

        def invoke(args, **options):
            commands.append(args[:2])
            self.assertNotIn('shell', options)
            if args[:2] == ('docker', 'ps'):
                if ps is None:
                    raise FileNotFoundError
                return ps
            if args[:2] == ('docker', 'stats'):
                self.assertEqual(args, ('docker', 'stats', '--no-stream', '--format', '{{.Name}}\t{{.MemUsage}}'))
                self.assertLessEqual(options['timeout'], 5)
                if isinstance(stats, Exception):
                    raise stats
                return stats
            self.assertEqual(args[:2], ('systemctl', 'list-jobs'))
            return '1 demo\n'

        with patch('collect.subprocess.check_output', side_effect=invoke), patch('collect.time.sleep'), \
                patch('collect.disk', return_value=43):
            data = collect.sample()
        self.assertEqual(commands.count(('docker', 'stats')), int(stats is not None))
        self.assertEqual(data['jobs'], 1)
        return self.check(data)

    def test_fixture_and_schema(self):
        data = self.check(json.loads((ROOT / 'fixture.json').read_bytes()))
        data['containers'][0]['mem'] = '0B / 0B'
        self.assertFalse(self.validator.is_valid(data))

    def test_full_name_join_one_call_and_real_zero(self):
        prefix = 'demo-' + 'x' * 40
        data = self.sample(f'{prefix}a\trunning\tUp\n{prefix}b\trunning\tUp\n'
                           'idle\trunning\tUp\nold\texited\tExited (1)\npaused\tpaused\tUp\n',
                           'old\t99MiB / 1GiB\npaused\t30MiB / 1GiB\nidle\t0B / 1GiB\n'
                           f'{prefix}b\t1.25GiB / 4GiB\n{prefix}a\t254.6 MiB / 12.5 GiB\n')
        a, b, zero, stopped, paused = data['containers']
        self.assertNotEqual(a['name'], b['name'])
        self.assertLessEqual(len(a['name'].encode()), 32)
        self.assertEqual([a['mem'], b['mem'], zero['mem']], ['254.6 MiB', '1.25 GiB', '0 B'])
        self.assertNotIn('mem', stopped)
        self.assertNotIn('mem', paused)

    def test_missing_malformed_and_disappearing_containers(self):
        data = self.sample(''.join(f'demo{i}\trunning\tUp\n' for i in range(6)),
                           'demo0\t0B / 0B\ndemo1\t-- / --\ndemo2\tNaNMiB / 2GiB\n'
                           'demo3\t12MiB\ndemo4\t20KiB / 2GiB\nextra\t1MB / 3GB\n')
        self.assertEqual([x.get('mem') for x in data['containers']], [None]*4 + ['20 KiB', None])

    def test_stats_timeout_and_failure_keep_other_data(self):
        for exc in (subprocess.TimeoutExpired('docker', 5), subprocess.CalledProcessError(1, 'docker'), OSError()):
            with self.subTest(error=type(exc).__name__):
                data = self.sample('demo\trunning\tUp 2 hours', exc)
                self.assertEqual(data['containers'], [{'name': 'demo', 'state': 'running', 'status': 'Up 2 hours'}])

    def test_no_stats_when_nothing_running(self):
        self.assertNotIn('container_count', self.sample(None))
        self.assertEqual(self.sample('')['container_count'], 0)
        self.assertEqual(self.sample('old\texited\tExited (0)')['containers'][0]['state'], 'exited')

    def test_bytes_nodes_long_names_health_and_clipping(self):
        names = [f'demo{i}-'+'x'*40 for i in range(28)]
        ps = ''.join(f'{n}\trunning\tUp '+'y'*64+' (unhealthy)\n' for n in names)
        stats = ''.join(f'{n}\t123.78MiB / 4GiB\n' for n in names)
        data = self.sample(ps, stats)
        self.assertEqual(data['container_count'], 28)
        self.assertEqual(len(data['containers']), 24)
        self.assertTrue(all(x['status']=='(unhealthy)' and x['mem']=='123.78 MiB' for x in data['containers']))
        ps = ''.join(f'{n}\trunning\tUp '+'y'*60+'\n' for n in names)
        data = self.sample(ps, stats)
        self.assertEqual(len(data['containers']), 24)
        self.assertTrue(any('status' not in x for x in data['containers']))
        self.assertTrue(all(x['mem']=='123.78 MiB' for x in data['containers']))

    def test_utf8_and_escaped_values_respect_wire_budget(self):
        data = self.sample(''.join(f'{i}'+'测'*20+'\texited\t'+'字'*30+'\n' for i in range(24)))
        for item in data['containers']:
            self.assertLessEqual(len(item['name'].encode()), 32)
            self.assertLessEqual(len(item.get('status', '').encode()), 64)
        data = self.sample(''.join(f'{i}'+'\x01'*30+'\texited\tExited (1)\n' for i in range(24)))
        self.assertEqual(data['container_count'], 24)
        self.assertLess(len(data['containers']), 24)


if __name__ == '__main__':
    unittest.main()
