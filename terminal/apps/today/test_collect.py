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
        self.source = {'date':'2032-05-01','weather':{'ok':True,'location':'private','updated':'2032-05-01T08:15+08:00','days':[]},'body':{'ok':True}}
        self.dates = {'date':'2032-05-01','dates':{'ok':True,'holiday_valid_through':'2032-05-01','expired':False,'day_type':'劳动节（休息日）','recurring':['private']}}
        for i,(sky,night,rain) in enumerate(zip(['晴转多云','阵雨','晴','雷阵雨','多云','雾','阴'],['多云','小雨','晴','中雨','晴','阴','小雨'],[0,1.5,0,5.2,0,0,0.3])):
            self.source['weather']['days'].insert(0,dict(date=f'2032-05-0{i+1}',day_text=sky,night_text=night,low=16+i,high=25+i,precip_mm=rain,humidity_pct=60+i,uv=4))

    def test_command_and_fixture(self):
        output = io.StringIO()
        with patch('collect.subprocess.run') as run, contextlib.redirect_stdout(output):
            run.side_effect = [subprocess.CompletedProcess([],0,json.dumps(x).encode()) for x in (self.source,self.dates)]
            self.assertEqual(collect.main(),0)
            self.assertEqual([a.args[0] for a in run.call_args_list],[[str(Path.home()/'workspace/bin/today'),k,'--json'] for k in ('weather','date')])
            self.assertLess(sum(a.kwargs['timeout'] for a in run.call_args_list),12)
        self.assertLessEqual(len(output.getvalue().encode()),3072)
        self.assertEqual(json.loads(output.getvalue()),json.loads(Path('fixture.json').read_bytes()))

    def test_failure(self):
        for error in (subprocess.TimeoutExpired('test',8),OSError(),ValueError()):
            with patch('collect.subprocess.run',side_effect=error), contextlib.redirect_stdout(io.StringIO()) as log:
                self.assertEqual(collect.main(),1)
                self.assertEqual(log.getvalue(),'')
        with patch('collect.subprocess.run',side_effect=[subprocess.CompletedProcess([],0,json.dumps(self.source).encode()),OSError()]), contextlib.redirect_stdout(io.StringIO()) as log:
            self.assertEqual(collect.main(),0)
            self.assertNotIn('calendar',json.loads(log.getvalue()))
        for data in (None,[],{}, {'date':'2032-02-30'}):
            with self.assertRaises(ValueError): collect.collect(data)

    def test_calendar(self):
        dates = self.dates['dates']
        dates['day_type'] = '调休上班'
        self.assertEqual(collect.collect(self.source,self.dates)['calendar'],'调休上班')
        dates['holiday_valid_through'] = '2032-04-30'
        self.assertEqual(collect.collect(self.source,self.dates)['calendar'],'日历已过期')
        self.dates['date'] = '2032-05-02'
        self.assertNotIn('calendar',collect.collect(self.source,self.dates))

    def test_invalid_and_missing(self):
        self.source['weather']['days'] = [None,{'date':'2032-05-01','day_text':'无\0效','low':5,'high':4,'precip_mm':float('nan'),'humidity_pct':True,'uv':-1}, {'date':'2032-05-07','humidity_pct':0,'uv':0}, {'date':'2032-05-08','day_text':'雪'}]
        days = collect.collect(self.source)['days']
        self.assertEqual(len(days),7)
        self.assertEqual(days[0],{'label':'今天','date':'2032-05-01'})
        self.assertEqual(days[-1],{'label':'周五','date':'2032-05-07','humidity':0,'uv':0})
        self.source['weather']['ok'] = False
        self.assertEqual(collect.collect(self.source),{'date':'2032-05-01','weekday':'星期六'})
