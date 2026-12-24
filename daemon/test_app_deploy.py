"""Isolated deployment tests with the actual same-user socket and synthetic sources."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import app_deploy as cli
import collector_releases as releases
import metalio
import sources
import update


class Deployment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = self.root/'data/collectors'
        self.base = self.root/'service/collectors'
        self.config = self.root/'config'
        self.config.mkdir(mode=0o700)
        self.app = self.root/'demo'
        self.fixture(self.app,1)
        self.fixture(self.base/'other',9)
        self.restart()

    def fixture(self, folder, number, keys=None, query=False):
        folder.mkdir(parents=True,exist_ok=True)
        manifest = dict(id='io.metalio.'+folder.name,version=f'0.{number}.0',
                        capabilities=['data.'+folder.name],collector={'ttl_s':60})
        if keys is not None:
            manifest['collector']['config']=keys
        schema = dict(type='object',properties={'v':{'type':'integer'}},required=['v'],additionalProperties=False)
        if query:
            manifest['collector']['query']={'rows':[]}
            qs = dict(type='object',properties=dict(rows=dict(type='array',items=schema)))
            (folder/'query.schema.json').write_bytes(cli.encoded(qs))
            (folder/'query.py').write_text('import json\nprint(json.dumps(dict(rows=[dict(v=1),dict(v=2)])))')
        (folder/'manifest.json').write_bytes(cli.encoded(manifest))
        (folder/'schema.json').write_bytes(cli.encoded(schema))
        (folder/'collect.py').write_text(f'import json\nprint(json.dumps(dict(v={number})))')

    def restart(self):
        self.service=metalio.Service(bytes(32))
        self.service.sources={s.encode():r for s,r in sources.registry(self.base).items()}
        self.service.releases=releases.Releases(self.service.sources,self.base,self.config,{},self.store)

    def request(self, action, folder=None, *, raw=None, expect='ok'):
        folder = folder or self.app
        body = raw if raw is not None else (cli.package(folder) if action in ('install','update') else b'')
        a,b = socket.socketpair()
        with a,b:
            a.settimeout(4)
            a.sendall(cli.request(action,folder.name,body))
            self.service.unix(b)
            reply=json.loads(a.recv(1024))
            self.assertEqual(reply['status'],expect)
            return reply

    def read(self, query=None, slug=b'demo'):
        body=slug if query is None else slug+b'\0'+cli.encoded(query)
        status, raw=self.service.device((bytes([1,5,80,0,2,208,2,208,len(body)])+body).ljust(144,b'\0'))
        self.assertEqual(status,0)
        return json.loads(raw)

    def test_install_update_rollback_remove_preserves_other_sources_and_session(self):
        other=self.service.sources[b'other']
        self.service.outbox.append(b'pending')
        self.assertEqual(self.request('status')['active'],'absent')
        self.request('update',expect='missing')
        one=self.request('install')['active']
        self.assertEqual(self.read(),{'v':1})
        first=self.service.sources[b'demo']
        self.fixture(self.app,2)
        two=self.request('update')['active']
        self.assertNotEqual(one,two)
        self.assertEqual(self.request('update')['previous'],one)
        self.assertEqual(self.read(),{'v':2})
        self.assertEqual(first.run(),b'{"v":1}')
        self.assertEqual(self.request('rollback')['active'],one)
        self.assertEqual(self.read(),{'v':1})
        self.assertIs(self.service.sources[b'other'],other)
        self.assertEqual(list(self.service.outbox),[b'pending'])
        self.assertEqual(self.request('remove')['active'],'absent')
        self.assertNotIn(b'demo',self.service.sources)
        self.request('rollback',expect='no_previous')
        self.restart()
        self.assertNotIn(b'demo',self.service.sources)

    def test_override_survives_core_replacement_and_falls_back_to_new_builtin(self):
        self.fixture(self.base/'demo',3)
        self.restart()
        self.assertEqual(self.read(),{'v':3})
        active=self.request('install')['active']
        self.base=self.root/'upgraded/collectors'
        self.fixture(self.base/'demo',5)
        self.restart()
        self.assertEqual(self.request('status')['active'],active)
        self.assertEqual(self.read(),{'v':1})
        self.assertEqual(self.request('rollback')['active'],'builtin')
        self.assertEqual(self.read(),{'v':5})
        self.assertIn('collector_releases.py',update.bundle())
        self.assertIn('app_deploy.py',update.bundle(include_home=False))

    def test_preflight_failure_and_torn_write_keep_last_good(self):
        active=self.request('install')['active']
        old=self.service.sources[b'demo']
        self.fixture(self.app,2,query=True)
        (self.app/'query.py').write_text('print(42)')
        self.request('update',expect='unavailable')
        self.fixture(self.app,3)
        (self.app/'collect.py').write_text('print(42)')
        self.request('update',expect='unavailable')
        self.fixture(self.app,4)
        with patch('collector_releases.os.replace',side_effect=OSError()):
            self.request('update',expect='unavailable')
        self.assertIs(self.service.sources[b'demo'],old)
        self.restart()
        self.assertEqual(self.request('status')['active'],active)
        self.assertEqual(self.read(),{'v':1})

    def test_private_config_both_scripts_and_rotation(self):
        self.fixture(self.app,1,keys=['CHANNEL'],query=True)
        check = ('import os\nassert os.environ["METALIO_APP_CHANNEL"] in ("red","blue")\n'
                 'assert "HASS_TOKEN" not in os.environ and "METALIO_APP_OTHER" not in os.environ\n')
        for script in ['collect.py','query.py']:
            path=self.app/script
            path.write_text(check+path.read_text())
        self.request('install',expect='unavailable')
        directory=self.config/'apps'
        directory.mkdir(mode=0o700)
        path=directory/'demo.json'
        path.write_bytes(cli.encoded(dict(CHANNEL='red')))
        path.chmod(0o644)
        self.request('install',expect='unavailable')
        path.chmod(0o600)
        with patch.dict(os.environ,HASS_TOKEN='mock',METALIO_APP_OTHER='ignored'):
            result=self.request('install')
            self.assertNotIn('red',str(result))
            self.assertNotIn('METALIO_APP_CHANNEL',os.environ)
        self.assertEqual(self.read(),{'v':1})
        first=self.read(dict(view='rows',limit=1))
        self.assertNotIn('red',str(first))
        source=self.service.sources[b'demo']
        self.assertIsNone(self.service.sources[b'other'].env)
        path.write_bytes(b'{"CHANNEL":"green"}')
        self.request('reload',expect='unavailable')
        self.assertIs(self.service.sources[b'demo'],source)
        self.assertEqual(source.env['METALIO_APP_CHANNEL'],'red')
        path.write_bytes(b'{"CHANNEL":"blue"}')
        self.request('reload')
        self.assertEqual(self.service.sources[b'demo'].env['METALIO_APP_CHANNEL'],'blue')
        self.assertEqual(self.read(dict(view='rows',cursor=first['cursor'])),dict(error='stale_cursor'))
        self.restart()
        self.assertEqual(self.read(),{'v':1})
        path.chmod(0o640)
        self.restart()
        self.assertNotIn(b'demo',self.service.sources)
        self.assertEqual(self.read(slug=b'other'),{'v':9})
        self.request('status',expect='unavailable')

    def test_reject_paths_extra_files_duplicate_config_and_symlinks(self):
        self.assertRaises(ValueError,cli.request,'status','../demo')
        self.assertRaises(ValueError,cli.request,'status','home-lights')
        (self.app/'app.env').write_text('unused')
        self.assertNotIn(b'pending',cli.package(self.app))
        self.assertNotIn(b'app.env',cli.package(self.app))
        bad=cli.load(cli.package(self.app))
        bad['../outside']='oops'
        self.request('install',raw=cli.encoded(bad),expect='unavailable')
        self.assertFalse((self.store/'outside').exists())
        self.fixture(self.app,1,keys=['CHANNEL','CHANNEL'])
        self.assertRaises(ValueError,cli.package,self.app)
        self.fixture(self.app,1,keys=['CHANNEL'])
        private=self.config/'apps'
        private.mkdir(mode=0o700)
        path=private/'demo.json'
        path.write_bytes(b'{"CHANNEL":"blue","CHANNEL":"red"}')
        path.chmod(0o600)
        self.request('install',expect='unavailable')
        path.rename(private/'other.json')
        path.symlink_to(private/'other.json')
        self.request('install',expect='unavailable')
        script=self.app/'collect.py'
        script.rename(self.app/'extra.py')
        script.symlink_to(self.app/'extra.py')
        self.assertRaises(ValueError,cli.package,self.app)

    def test_parallel_deploy_and_device_request(self):
        self.request('install')
        self.fixture(self.app,2)
        started,go=threading.Event(),threading.Event()
        def wait(source):
            started.set()
            self.assertTrue(go.wait(4))
        with ThreadPoolExecutor(1) as pool, patch.object(releases,'preflight',wait):
            result=pool.submit(self.request,'update')
            try:
                self.assertTrue(started.wait(2))
                self.request('remove',expect='busy')
                self.assertEqual(self.read(),{'v':1})
                self.assertEqual(self.read(slug=b'other'),{'v':9})
            finally:
                go.set()
            result.result()
        self.assertEqual(self.read(),{'v':2})
        with releases.writer(self.config):
            self.request('update',expect='busy')

    def test_remote_receiver_and_no_config_in_result(self):
        # Simulate the remote command exactly. Only stdin and the Unix socket are used.
        program=Path(cli.__file__).resolve()
        self.fixture(self.app,1,keys=['CHANNEL'])
        folder=self.config/'apps'
        folder.mkdir(mode=0o700)
        config=folder/'demo.json'
        config.write_bytes(cli.encoded(dict(CHANNEL='test-only-value')))
        config.chmod(0o600)
        with patch.dict(os.environ,XDG_RUNTIME_DIR=str(self.root)),socket.socket(socket.AF_UNIX) as sock:
            sock.bind(str(metalio.socket_path()))
            sock.listen()
            sock.settimeout(5)
            def one():
                with sock.accept()[0] as conn:
                    self.service.unix(conn)
            with ThreadPoolExecutor(1) as pool:
                pending=pool.submit(one)
                proc=subprocess.run([sys.executable,'-I','-B',program,'--receive'],
                                    input=cli.request('install','demo',cli.package(self.app)),
                                    capture_output=True,timeout=8)
                pending.result()
            self.assertEqual(proc.returncode,0,proc.stderr)
            self.assertNotIn(b'test-only-value',proc.stdout+proc.stderr)
            self.assertEqual(json.loads(proc.stdout)['status'],'ok')
            self.assertEqual(self.read(),{'v':1})

    def test_bad_release_does_not_block_other_sources_after_restart(self):
        active=self.request('install')['active']
        (self.store/'demo'/active/'demo/collect.py').write_text('print(0)')
        self.restart()
        self.assertNotIn(b'demo',self.service.sources)
        self.assertEqual(self.read(slug=b'other'),{'v':9})
        self.request('status',expect='unavailable')
        self.assertEqual(self.request('rollback')['active'],'absent')

    def test_damaged_pointer_can_be_removed(self):
        self.request('install')
        (self.store/'demo/active.json').write_text('invalid')
        self.restart()
        self.assertEqual(self.read(slug=b'other'),{'v':9})
        self.request('status',expect='unavailable')
        self.assertEqual(self.request('remove')['active'],'absent')
        self.restart()
        self.assertEqual(self.request('status')['active'],'absent')

    def test_output_limit_and_oversize_later_query_row(self):
        self.fixture(self.app,1,query=True)
        (self.app/'collect.py').write_text('print(" "*3073+\'{"v":1}\')')
        self.request('install',expect='unavailable')
        self.fixture(self.app,2,query=True)
        schema=cli.load((self.app/'query.schema.json').read_bytes())
        schema['properties']['rows']['items']['properties']['v']={}
        (self.app/'query.schema.json').write_bytes(cli.encoded(schema))
        (self.app/'query.py').write_text('import json\nprint(json.dumps(dict(rows=[dict(v=1),dict(v="x"*513)])))')
        self.request('install',expect='unavailable')
        self.assertEqual(self.request('status')['active'],'absent')

    def test_local_cli_and_old_daemon(self):
        program=Path(cli.__file__).resolve()
        with patch.dict(os.environ,XDG_RUNTIME_DIR=str(self.root)),socket.socket(socket.AF_UNIX) as sock:
            sock.bind(str(metalio.socket_path()))
            sock.listen()
            sock.settimeout(5)
            def one():
                with sock.accept()[0] as conn:
                    self.service.unix(conn)
            for op,rc in [('install',0),('status',1)]:
                with ThreadPoolExecutor(1) as pool:
                    pending=pool.submit(one)
                    proc=subprocess.run([sys.executable,'-I','-B',program,op,self.app if op=='install' else 'demo','--local'],
                                        capture_output=True,timeout=8)
                    pending.result()
                    self.assertEqual(proc.returncode,rc,proc.stderr)
                    self.assertEqual(json.loads(proc.stdout)['status'],'denied' if rc else 'ok')
                    self.service.releases=None
