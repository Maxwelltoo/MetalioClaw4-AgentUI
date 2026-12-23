"""No network or private installation needed."""
import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

from sources import Collector
import update

APP = Path(__file__).resolve().parents[1]/'terminal/apps/smart-home'
project = runpy.run_path(str(APP/'query.py'))['project']


def light(n):
    return dict(kind='light', area='room', room='书房', entity=f'light.demo_{n}', name=f'台灯{n}',
                state='on', brightness=128, stamp=1767139200)


class Panel(unittest.TestCase):
    def test_projection(self):
        rows = [light(1), dict(light(2), state='unavailable'), dict(light(3), state='off', area=None, room=None),
                dict(light(4), kind='camera', entity='camera.example'),
                dict(light(5), kind='sensor', cls='temperature', entity='sensor.temp', state='24.25', unit='°C')]
        data = project(rows)
        self.assertEqual([r['count'] for r in data['rooms']], [3,1])
        self.assertEqual([r['online'] for r in data['rooms']], [2,1])
        self.assertEqual([r['value'] for r in data['devices']], ['开启 50%','24.2 C','离线','关闭'])
        self.assertNotIn('light.demo',json.dumps(data))
        self.assertEqual(data,project(rows))
        self.assertRaises(ValueError, project, [light(1), light(1)])

    def test_pm25_unit_variants(self):
        for unit in ('µg/m³','μg/m³','ug/m3'):
            row = dict(light(1),kind='sensor',cls='pm25',entity='sensor.pm',state='7',unit=unit)
            self.assertEqual(project([row])['devices'][0]['value'],'7 ug/m3')

    def test_pages_and_details(self):
        q = Collector(APP).query
        def page(**kw):
            status,raw = q.get(q.parse(b'smart-home', json.dumps(kw).encode()))
            self.assertEqual(status,0)
            return json.loads(raw)
        data = project([light(i) for i in range(52)])
        with patch('queries._run',return_value=data) as run:
            room = page(view='rooms')['items'][0]
            p = page(view='devices',room=room['id'],limit=4)
            ids = []
            while True:
                ids.extend(r['id'] for r in p['items'])
                if 'cursor' not in p:
                    break
                token = p['cursor']
                p = page(view='devices',cursor=token)
            self.assertEqual(ids,[r['id'] for r in data['devices']])
            d = page(view='detail',id=ids[-1])
            self.assertEqual((d['revision'],d['items'][0]['id']),(p['revision'],ids[-1]))
            self.assertEqual(run.call_count,1)
            q.expiry=0
            self.assertEqual(page(view='devices',cursor=token),dict(error='stale_cursor'))
            self.assertNotEqual(page(view='devices')['revision'],p['revision'])

    def test_first_install_without_home_assistant(self):
        initial = update.bundle(include_home=False)
        self.assertIn('queries.py',initial)
        self.assertIn('collectors/nas-monitor/collect.py',initial)
        self.assertFalse(any('smart-home' in name for name in initial))
        self.assertEqual(initial,{k:v for k,v in update.bundle().items() if not k.startswith('collectors/smart-home/')})

    def test_package(self):
        bundle = update.bundle()
        self.assertEqual({k.split('/')[-1] for k in bundle if k.startswith('collectors/smart-home/')},
                         {'query.py','query.schema.json','manifest.json','collect.py','schema.json'})
        self.assertEqual(json.loads((APP/'manifest.json').read_bytes())['capabilities'],['data.smart-home'])
        self.assertTrue(Collector(APP).validator.is_valid(json.loads((APP/'fixture.json').read_bytes())))
