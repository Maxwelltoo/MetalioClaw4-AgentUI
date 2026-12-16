import contextlib
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import collect


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.body = {'ok': True,'steps': {'today': 0,'today_date':'2032-05-01','yesterday':6842,'yesterday_date':'2032-04-30'},
                     'sleep': {'asleep_min':458,'start':'23:40','end':'07:45'},
                     'weight': {'kg':61.8,'date':'2032-05-01','lean_kg':52.0},'error':'private'}
        self.source = {'date':'2032-05-01','body':self.body,'weather':{'ok':True}}

    def test_command_and_fixture(self):
        with patch('collect.subprocess.run') as run, contextlib.redirect_stdout(io.StringIO()) as log:
            run.return_value.stdout=json.dumps(self.source).encode()
            self.assertEqual(collect.main(),0)
            self.assertEqual(run.call_args.args[0],[str(Path.home()/'workspace/bin/today'),'health','--json'])
            self.assertLess(run.call_args.kwargs['timeout'],12)
        self.assertEqual(json.loads(log.getvalue()),json.loads(Path('fixture.json').read_bytes()))

    def test_missing(self):
        self.body.update(steps={'today':20,'today_date':'2032-04-30'},sleep={'asleep_min':True},weight={'kg':float('nan'),'date':'2032-05-01'})
        self.assertEqual(collect.collect(self.source),{'date':'2032-05-01','weekday':'星期六'})
        for data in (None,[],{}, {'date':'2032-02-30'}):
            with self.assertRaises(ValueError): collect.collect(data)

    def test_no_fallback_to_yesterday(self):
        self.body['sleep'].update(asleep_min=0,end='2032-04-30T10:00')
        for v in (True,-1,2147483648,None):
            self.body['steps']['today']=v
            result=collect.collect(self.source)
            self.assertNotIn('steps',result)
            self.assertEqual(result['yesterday'],6842)
            self.assertEqual(result['sleep_date'],'2032-04-30')
            self.assertEqual(result['sleep'],'0 小时 00 分')

    def test_failure(self):
        for error in (subprocess.TimeoutExpired('test',9),OSError(),ValueError()):
            with patch('collect.subprocess.run',side_effect=error), contextlib.redirect_stdout(io.StringIO()) as log:
                self.assertEqual(collect.main(),1)
                self.assertEqual(log.getvalue(),'')
