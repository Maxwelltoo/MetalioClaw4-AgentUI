import json
import unittest
from pathlib import Path
from unittest.mock import patch
import secrets
import metalio
from sources import Collector, pack


class SourceTests(unittest.TestCase):
    def test_limits(self):
        for obj in [{'a':[1]*33},{'a':'A'*513},{'a':None},{'x':float('nan')},{'x':2**31},
                    {'bad.name':1},{'simulated':True},{'x':'\0'},{'x':[[[[[1]]]]]}, {'x':['X'*511]*7}]:
            with self.assertRaises(ValueError):
                pack(obj)

    def test_plugins(self):
        service = metalio.Service(secrets.token_bytes(32))
        def read(name):
            return service.device((bytes([1,5,45,1,2,208,2,208,len(name)])+name).ljust(144,b'\0'))
        self.assertEqual(read(b'../today')[0], metalio.DENIED)
        for name in ('today','health','magpie'):
            c = Collector(Path(__file__).resolve().parents[1]/'terminal/apps'/name)
            fixture = json.loads((c.directory/'fixture.json').read_bytes())
            service.sources[name.encode()] = c
            with patch('sources.subprocess.run') as run:
                run.return_value.stdout = pack(fixture)
                for _ in range(2):
                    self.assertEqual(read(name.encode()),(0,pack(fixture)))
                self.assertEqual(run.call_count,1)
                c.day = None
                run.return_value.stdout = b'{}'
                self.assertEqual(read(name.encode()),(1,b''))
                self.assertEqual(run.call_count,2)
