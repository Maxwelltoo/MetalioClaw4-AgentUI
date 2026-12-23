from concurrent.futures import ThreadPoolExecutor
import json
import os
from threading import Event
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import metalio as m
import queries
import sources
import test_metalio
import update


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()


class QueryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.app = self.root/'demo'
        self.app.mkdir()
        self.manifest = {'id': 'io.metalio.demo', 'capabilities': ['data.demo'],
                         'collector': {'ttl_s': 60, 'query': {
                             'devices': ['id', 'room', 'on', 'a', 'b', 'c', 'd', 'e'], 'rooms': []}}}
        self.rows = [{'id': i, 'room': '北' if i%2 else '南', 'on': bool(i%3)} for i in range(25)]
        props = dict.fromkeys(['a', 'b', 'c', 'd', 'e', 'extra'], {})
        props.update(id={'type': 'integer'}, room={'type': 'string'}, on={'type': 'boolean'})
        row = {'type':'object', 'properties':props, 'required':['id'], 'additionalProperties':False}
        self.schema = {'type':'object', 'properties':{
            view:{'type':'array', 'items':row} for view in ('devices','rooms')}}
        (self.app/'collect.py').write_text("print('{\"plain\":1}')")
        (self.app/'schema.json').write_text('{"type":"object"}')
        self.script = self.app/'query.py'
        self.emit(self.rows)
        self.service = m.Service(os.urandom(32))
        self.register()

    def register(self):
        (self.app/'manifest.json').write_bytes(compact(self.manifest))
        (self.app/'query.schema.json').write_bytes(compact(self.schema))
        self.source = sources.registry(self.root)['demo']
        self.service.sources[b'demo'] = self.source
        self.query = self.source.query

    def emit(self, rows):
        raw = compact({'devices':rows, 'rooms':[]})
        self.script.write_text('import sys\nassert sys.flags.isolated and len(sys.argv)==1 and not sys.stdin.read()\n'
                               f'sys.stdout.buffer.write({raw!r})')

    def request(self, obj, slug=b'demo'):
        body = obj if isinstance(obj, bytes) else compact(obj)
        return self.service.device(test_metalio.Tests.frame(5, slug + b'\0' + body))

    def page(self, **kw):
        status, data = self.request(dict({'view':'devices'}, **kw))
        self.assertEqual(status, m.OK)
        self.assertEqual(sources.pack(json.loads(data)), data)
        return json.loads(data)

    def test_wire_legacy_and_opt_in(self):
        wire = test_metalio.Tests()
        wire.setUp()
        wire.service.sources[b'demo'] = self.source
        self.assertEqual(wire.wire(wire.frame(5,b'demo')), (m.OK,b'{"plain":1}'))
        status, data = wire.wire(wire.frame(5,b'demo\0{"view":"devices"}'))
        self.assertEqual(status, m.OK)
        self.assertEqual(len(json.loads(data)['items']),8)
        del self.manifest['collector']['query']
        self.register()
        self.assertEqual(self.request({'view':'devices'}), (m.DENIED,b''))
        self.assertEqual(self.service.device(wire.frame(5,b'demo')), (m.OK,b'{"plain":1}'))
        self.assertEqual(self.request({'view':'devices'}, b'../demo'), (m.DENIED,b''))

    def test_reject_before_collecting(self):
        for body in (b'', b'\xff', b'[]', b'{"view":"devices","view":"rooms"}', b'{}',
                     b'{"view":"devices"}\0', b'{"view":"devices","room":"\\ud800"}',
                     {'view':'unknown'}, {'view':True}, {'view':'devices','extra':'unlisted'},
                     {'view':'devices','cmd':'ls'}, {'view':'devices','房间':'a'},
                     {'view':'devices','cursor':'abc','limit':1}, {'view':'devices','cursor':'abc','room':'a'},
                     dict(view='devices',a=1,b=1,c=1,d=1,e=1,on=True,id=4,room='南'),
                     {'view':'devices','a':'x'*32,'b':'é'*16,'c':1}):
            with self.subTest(body=body):
                self.assertEqual(self.request(body), (m.DENIED,b''))
        for value in (False, 0, 25, -1, 1.0, '2', None):
            self.assertEqual(self.request({'view':'devices','limit':value}), (m.DENIED,b''))
        for value in ([], {}, None, 2**31, -2**31-1, 1.0, '', '\x00', '\n', '灯'*11):
            self.assertEqual(self.request({'view':'devices','a':value}), (m.DENIED,b''))
        self.assertIsNone(self.query.snapshot)
        self.assertEqual(self.page(a='é'*16,b=-2**31,c=2**31-1)['total'],0)
        self.assertEqual(self.page(a=0,b=1,c=2,d=True,e=False,id=1,room='北')['total'],0)

    def test_exact_wire_boundaries(self):
        slug = b'a'*31
        long = self.root/slug.decode()
        self.app.rename(long)
        self.app = long
        self.manifest.update(id='io.metalio.'+slug.decode(),capabilities=['data.'+slug.decode()])
        (long/'manifest.json').write_bytes(compact(self.manifest))
        self.service.sources[slug] = sources.Collector(long)
        body = compact({'view':'devices','a':'x'*32,'b':'x'*32})
        self.assertEqual(len(body),96)
        self.assertEqual(self.request(body,slug)[0],m.OK)
        self.assertEqual(self.request(body+b' ',slug)[0],m.DENIED)
        self.assertEqual(self.request(body+b' ')[0],m.DENIED)

    def test_snapshot_filter_and_replay(self):
        one = self.page(room='北',limit=4)
        self.assertEqual(one['total'],12)
        self.assertEqual(one['items'],self.rows[1:8:2])
        self.script.write_text('raise RuntimeError')
        two = self.page(cursor=one['cursor'])
        self.assertEqual(two,self.page(cursor=one['cursor']))
        three = self.page(cursor=two['cursor'])
        self.assertEqual(one['revision'],three['revision'])
        self.assertEqual(one['items']+two['items']+three['items'],self.rows[1::2])
        self.assertNotIn('cursor',three)
        self.assertEqual(self.page(on=1)['total'],0)
        self.assertEqual(self.page(id=True)['items'],[])
        self.assertEqual(self.page(id=0)['items'],self.rows[:1])
        self.assertEqual(self.page(view='rooms'),dict(items=[],total=0,revision=one['revision']))

    def test_cursor_scope_expiry_and_eviction(self):
        first = self.page(limit=1)
        token = first['cursor']
        stale = {'error':'stale_cursor'}
        for invalid in ('', 'missing', None, 1, [], {}):
            self.assertEqual(self.page(cursor=invalid),stale)
        self.assertEqual(self.page(view='rooms',cursor=token), stale)
        from shutil import copytree
        other = copytree(self.app, self.root/'other')
        (other/'manifest.json').write_bytes(compact(dict(self.manifest, id='io.metalio.other',
                                                        capabilities=['data.other'])))
        self.service.sources[b'other'] = sources.Collector(other)
        self.assertEqual(self.request({'view':'devices','cursor':token}, b'other'), queries.STALE)
        self.assertIsNone(self.service.sources[b'other'].query.snapshot)
        with patch('queries.MAX_CURSORS',2):
            self.page(limit=2)
            self.page(limit=3)
            self.assertEqual(self.page(cursor=token),stale)
        new = self.page(limit=1)
        self.query.expiry = 0
        self.emit([])
        self.assertEqual(self.page(cursor=new['cursor']),stale)
        self.assertIsNone(self.query.snapshot)
        after = self.page()
        self.assertEqual(after['items'],[])
        self.assertNotEqual(after['revision'],new['revision'])
        self.assertEqual(self.page(cursor=new['cursor']),stale)

    def test_byte_and_node_adaptation(self):
        for field in ('灯'*165, list(range(24))):
            rows = [dict(id=i,extra=field) for i in range(32)]
            self.emit(rows)
            self.query.expiry = 0
            got = []
            page = self.page(limit=24)
            self.assertLess(len(page['items']),24)
            while True:
                self.assertEqual(page['total'],len(rows))
                self.assertTrue(page['items'])
                got.extend(page['items'])
                self.assertLessEqual(len(got),len(rows))
                if 'cursor' not in page:
                    break
                page = self.page(cursor=page['cursor'])
            self.assertEqual(got,rows)

    def test_oversize_row_never_skipped(self):
        self.emit([{'id':1},{'id':2,'extra':'x'*513},{'id':3}])
        first = self.page()
        self.assertEqual(first['items'],[{'id':1}])
        for _ in range(2):
            self.assertEqual(self.request({'view':'devices','cursor':first['cursor']}),(m.UNAVAILABLE,b''))

    def test_snapshot_and_process_failures(self):
        for script in ("print('x'*140000)", 'raise SystemExit(3)', "print('[]')",
                       "print('{\"devices\":[],\"rooms\":[],\"rooms\":[]}')",
                       "print('{\"devices\":[{\"id\":false}],\"rooms\":[]}')",
                       "print('{\"devices\":[{\"id\":1,\"private\":1}],\"rooms\":[]}')",
                       "print('{\"devices\":[]}')",
                       "import json;print(json.dumps(dict(devices=[{'id':0}]*1025,rooms=[])))"):
            self.script.write_text(script)
            self.query.expiry = 0
            with self.subTest(script=script):
                self.assertEqual(self.request({'view':'devices'}),(m.UNAVAILABLE,b''))
            self.assertIsNone(self.query.snapshot)
        self.script.write_text('import time;time.sleep(2)')
        self.query.expiry = 0
        with patch('queries.TIMEOUT',0.1):
            self.assertEqual(self.request({'view':'devices'}),(m.UNAVAILABLE,b''))
        self.emit([])
        self.assertEqual(self.request({'view':'devices'}),(m.UNAVAILABLE,b''))
        self.query.expiry = 0
        self.assertEqual(self.page()['total'],0)

    def test_nonblocking_and_independent(self):
        started, release = Event(), Event()
        def slow_collect(_script, env):
            self.assertIsNone(env)
            started.set()
            self.assertTrue(release.wait(3))
            return {'devices':self.rows, 'rooms':[]}
        with patch('queries._run',side_effect=slow_collect) as collect, ThreadPoolExecutor(1) as pool:
            first = pool.submit(self.page)
            try:
                self.assertTrue(started.wait(2))
                self.assertEqual(self.request({'view':'devices'}),(m.BUSY,b''))
                self.assertEqual(self.source.get(),(m.OK,b'{"plain":1}'))
            finally:
                release.set()
            self.assertEqual(first.result(),self.page())
            self.assertEqual(collect.call_count,1)

    def test_snapshot_size_and_count_limits(self):
        raw = compact({'devices':[{'id':i} for i in range(1024)], 'rooms':[]})
        def sized_script(length):
            return f'import sys\nsys.stdout.buffer.write({raw!r}.ljust({length}, b" "))'
        self.script.write_text(sized_script(queries.MAX_BYTES))
        self.assertEqual(self.page()['total'],1024)
        self.query.expiry = 0
        self.script.write_text(sized_script(queries.MAX_BYTES+1))
        self.assertEqual(self.request({'view':'devices'}),(m.UNAVAILABLE,b''))
        self.query.expiry = 0
        self.script.write_text("import json;print(json.dumps(dict(devices=[{'id':0}]*1024,rooms=[{'id':1}])))")
        self.assertEqual(self.request({'view':'devices'}),(m.UNAVAILABLE,b''))

    def test_invalid_configuration(self):
        for invalid in ({}, {'devices':['limit']}, {'devices':['missing'],'rooms':[]},
                        {'devices':['id','id'],'rooms':[]}, {'devices':'id','rooms':[]}):
            self.manifest['collector']['query'] = invalid
            with self.assertRaises(ValueError):
                self.register()
        self.manifest['collector']['query'] = {'devices':['id'],'rooms':[]}
        self.schema['properties']['devices']['items']['additionalProperties'] = True
        with self.assertRaises(ValueError):
            self.register()
        self.schema['properties']['devices']['items']['additionalProperties'] = False
        self.schema['$ref'] = 'file:///unknown'
        with self.assertRaises(ValueError):
            self.register()

    def test_bundle_only_declared_queries(self):
        root = self.root/'apps'
        for app in ('today','health','magpie','cards','nas-monitor','smart-home'):
            folder = root/app
            folder.mkdir(parents=True)
            for f in ('query.py','query.schema.json','schema.json','collect.py'):
                (folder/f).write_bytes((self.app/f).read_bytes())
            (folder/'manifest.json').write_bytes(compact(self.manifest if app=='today' else {'collector':{}}))
        with patch.object(update,'APPS',root):
            bundle = update.bundle()
        self.assertIn('queries.py',bundle)
        self.assertEqual(bundle['collectors/today/query.py'],self.script.read_bytes())
        self.assertIn('collectors/today/query.schema.json',bundle)
        self.assertNotIn('collectors/cards/query.py',bundle)
