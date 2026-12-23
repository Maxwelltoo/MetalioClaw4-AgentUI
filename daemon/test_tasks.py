"""M8 task lifecycle with disposable state, real Unix frames and a fake ACP process."""
import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from acp_client import Client
from inbox import device, handle, route
from sources import pack
from test_acp import FAKE


class Tasks(unittest.IsolatedAsyncioTestCase):
    def client(self, profile='codex'):
        c=Client(self.root/'db', [sys.executable,'-I','-c',FAKE], self.root, {}, profile=profile)
        self.addCleanup(c.db.close)
        self.addAsyncCleanup(c.stop)
        return c

    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.c=self.client()

    async def waiting(self, ref):
        async with asyncio.timeout(4):
            while ref not in self.c.permissions:
                await asyncio.sleep(.01)
        return self.c.permissions[ref]['token']

    async def test_delete_idle_session(self):
        c=self.c
        create='create 0123456789abcdef'
        ref=(await route(c,create))['ref']
        other=await c.new()
        c.event(ref,'agent','test')
        c.finish(ref,'end_turn')
        with self.assertRaises(ValueError): await route(c,'delete invalid')
        for state in ('running','waiting','cancelling'):
            c.state(ref,state)
            with self.assertRaises(ValueError): await route(c,'delete '+ref)
            self.assertTrue(c.history(ref) and c.unread(ref))
        c.state(ref,'end_turn')
        self.assertEqual(await route(c,'delete '+ref),{'deleted':ref})
        with self.assertRaises(ValueError): await route(c,create)
        self.assertNotIn(ref,c.live.values())
        self.assertNotIn(ref,c.options)
        self.assertIsNone(c.unread(ref))
        self.assertFalse(c.db.execute('SELECT 1 FROM events WHERE ref=?',(ref,)).fetchone())
        self.assertEqual([r['ref'] for r in c.rows()],[other])

    async def test_device_delete_receipt_and_rollback(self):
        c=self.c
        ref=await c.new()
        sid=c.session(ref)['sid']
        c.event(ref,'agent','test')
        c.finish(ref,'end_turn')
        path=str(self.root/'inbox.sock')
        message=('delete '+ref).encode()
        server=await asyncio.start_unix_server(lambda r,w:handle(c,r,w),path)
        async with server:
            with patch('inbox.address',return_value=path):
                c.db.execute("CREATE TRIGGER refuse BEFORE DELETE ON sessions BEGIN SELECT RAISE(ABORT,'test'); END")
                self.assertEqual(await asyncio.to_thread(device,message),(2,b''))
                self.assertEqual(c.live[sid],ref)
                self.assertTrue(c.history(ref) and c.unread(ref))
                c.db.execute('DROP TRIGGER refuse')
                self.assertEqual(await asyncio.to_thread(device,message),(0,pack({'deleted':ref})))
                self.assertEqual(json.loads((await asyncio.to_thread(device,b'list 0'))[1])['rows'],[])

    async def test_offline_receipts(self):
        c=self.c
        ref=await c.new()
        path=str(self.root/'inbox.sock')
        async def read(line):
            status,raw=await asyncio.to_thread(device,line.encode())
            self.assertEqual(status,0)
            obj=json.loads(raw)
            self.assertEqual(pack(obj),raw)
            return obj
        server=await asyncio.start_unix_server(lambda r,w:handle(c,r,w),path)
        async with server:
            with patch('inbox.address',return_value=path):
                line=f'send {ref} 0000000000000001 hello'
                await read(line)
                # No device connection while the adapter finishes the turn.
                token=await self.waiting(ref)
                c.decide(ref,token,'allow_once')
                await c.tasks[ref]
                await read(line)
                for _ in range(2):
                    result=await read('list 0')
                    self.assertEqual(result['unread'],1)
                    self.assertTrue(result['rows'][0]['unread'])
                query=f'window {ref} -1 8'
                v=await read(query)
                self.assertEqual(len([e for e in c.history(ref) if e['kind']=='user']),1)
                self.assertEqual(v['revision'],(await read(query))['revision'])
                self.assertEqual((await read('list 0'))['unread'],1)
                for _ in range(2):
                    self.assertNotIn('revision',await read(query+' '+v['revision']))
                self.assertEqual((await read('list 0'))['unread'],0)
        await c.stop()
        self.assertEqual((await route(self.client(),'list 0'))['unread'],0)

    async def test_restart_and_stale_receipt(self):
        c=self.c
        ref,other=await c.new(),await c.new()
        c.finish(ref,'end_turn')
        old=c.unread(ref)
        c.finish(other,'cancelled')
        c.state(ref,'waiting')
        await c.stop()
        fresh=self.client()
        self.assertEqual(fresh.session(ref)['state'],'interrupted')
        self.assertEqual((await route(fresh,'list 0'))['unread'],2)
        self.assertEqual((await route(self.client('other'),'list 0'))['unread'],0)
        for command in [f'allow_once {ref} {old}', f'window {ref} 0 8 {old}', f'window {ref} -1 9 {old}']:
            with self.assertRaises(ValueError): await route(fresh,command)
        revision=fresh.unread(ref)
        self.assertNotEqual(revision,old)
        await route(fresh,f'window {ref} -1 8 {old}')
        await route(fresh,f'window {other} -1 8 {revision}')
        self.assertEqual((await route(fresh,'list 0'))['unread'],2)
        self.assertEqual(self.client().unread(ref),revision)
        self.assertFalse(fresh.tasks)

    async def test_process_loss_while_waiting(self):
        # Exit without cleanup: the next service sees the exact WAL/DB state left by a crash.
        script="""
import asyncio,os,sys
from pathlib import Path
from acp_client import Client
from test_acp import FAKE
async def run():
    root=Path(sys.argv[1])
    c=Client(root/'db',[sys.executable,'-I','-c',FAKE],root,{})
    ref=await c.new()
    c.prompt(ref,'test','lost')
    async with asyncio.timeout(4):
        while ref not in c.permissions: await asyncio.sleep(.01)
    print(ref,c.permissions[ref]['token'],flush=True)
    os._exit(0)
asyncio.run(run())
"""
        proc=await asyncio.create_subprocess_exec(sys.executable,'-B','-c',script,str(self.root),
                cwd=Path(__file__).parent,stdout=asyncio.subprocess.PIPE)
        out,_=await asyncio.wait_for(proc.communicate(),8)
        self.assertEqual(proc.returncode,0)
        ref,token=out.decode().split()
        fresh=self.client()
        self.assertEqual(fresh.session(ref)['state'],'interrupted')
        self.assertEqual((await route(fresh,'list 0'))['unread'],1)
        self.assertNotIn('token',await route(fresh,f'window {ref} -1 8'))
        with self.assertRaises(ValueError): await route(fresh,f'allow_once {ref} {token}')
        self.assertFalse(fresh.prompt(ref,'test','lost'))
        self.assertFalse(fresh.tasks)

    async def test_priority_and_paging(self):
        c=self.c
        refs=[await c.new() for _ in range(7)]
        c.state(refs[2],'running')
        c.finish(refs[1],'end_turn')
        c.prompt(refs[0],'test','op')
        token=await self.waiting(refs[0])
        c.state(refs[-1],'idle')
        first=await route(c,'list 0')
        self.assertEqual([first[k] for k in ('waiting','unread','running')],[1,1,1])
        self.assertEqual([r['ref'] for r in first['rows'][:3]],refs[:3])
        self.assertNotIn(token,json.dumps(first))
        second=await route(c,'list 1')
        self.assertEqual({r['ref'] for r in first['rows']+second['rows']},set(refs))
        self.assertFalse(second['more'])
        c.cancel(refs[0])
        await c.tasks[refs[0]]

    async def test_notice_snapshot_is_anonymous_and_stable(self):
        c=self.c
        a,b=await c.new(),await c.new()
        c.finish(a,'end_turn'); c.finish(b,'cancelled')
        first=await route(c,'notices')
        self.assertEqual((first['waiting'],first['running'],first['unread']),(0,0,2))
        self.assertRegex(first['revision'],r'^[0-9a-f]{16}$')
        self.assertEqual(await route(c,'notices'),first)
        self.assertNotIn(a,json.dumps(first)); self.assertNotIn('token',json.dumps(first))
        c.acknowledge(a,c.unread(a))
        second=await route(c,'notices')
        self.assertEqual(second['unread'],1); self.assertNotEqual(second['revision'],first['revision'])

    async def test_alert_revision_tracks_only_pending_events(self):
        c=self.c
        ref,other=await c.new(),await c.new()
        c.finish(ref,'end_turn')
        async def version(): return (await route(c,'notices'))['revision']
        original=await version()
        c.state(other,'running')
        self.assertEqual((await route(c,'notices'))['running'],1)
        self.assertEqual(await version(),original)
        c.state(other,'idle')
        c.state(ref,'running')
        self.assertEqual(await version(),original)
        c.finish(ref,'end_turn')
        self.assertNotEqual(await version(),original)
        c.state(other,'waiting')
        with patch.dict(c.permissions,{other:{'token':'first-approval'}}):
            before=await version()
            c.permissions[other]['token']='second-approval'
            self.assertNotEqual(await version(),before)
            self.assertNotIn('approval',json.dumps(await route(c,'notices')))
        c.state(other,'idle')

    async def test_late_timer_cannot_grant(self):
        c=self.c
        ref=await c.new()
        c.prompt(ref,'test','op')
        token=await self.waiting(ref)
        # Deadline has passed even though the timer callback has not run.
        c.permissions[ref]['deadline']=asyncio.get_running_loop().time()-1
        with self.assertRaises(ValueError): await route(c,f'allow_once {ref} {token}')
        await c.tasks[ref]
        self.assertEqual(c.session(ref)['state'],'cancelled')
        self.assertFalse(c.permissions)
        self.assertTrue(c.unread(ref))

    async def test_crash_during_acceptance(self):
        c=self.c
        ref=await c.new()
        with patch.object(c,'event',side_effect=RuntimeError):
            with self.assertRaises(RuntimeError): c.prompt(ref,'test','op')
        self.assertEqual(c.session(ref)['state'],'idle')
        self.assertFalse(c.db.execute('SELECT * FROM turns').fetchall())
        self.assertFalse(c.tasks)
