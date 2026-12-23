import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from acp_client import Client
from inbox import route, device

FAKE='''
import sys,json
def send(**kw):print(json.dumps(dict(jsonrpc='2.0',**kw)),flush=True)
turns={}
count=0
for line in sys.stdin:
 m=json.loads(line); method=m.get('method'); i=m.get('id'); p=m.get('params',{}); sid=p.get('sessionId')
 if method=='initialize':send(id=i,result=dict(protocolVersion=1,agentCapabilities=dict(loadSession=True)))
 elif method=='session/new':
  count+=1;send(id=i,result=dict(sessionId=str(count)))
 elif method=='session/load':
  send(method='session/update',params=dict(sessionId=sid,update=dict(sessionUpdate='agent_message_chunk',content=dict(type='text',text='replay'))))
  send(id=i,result={})
 elif method=='session/prompt':
  turns[sid]=i
  for typ,state in [('tool_call','pending'),('tool_call_update','completed')]:
   send(method='session/update',params=dict(sessionId=sid,update=dict(sessionUpdate=typ,toolCallId='x',status=state,title='Demo')))
  send(id='ask'+sid,method='session/request_permission',params=dict(sessionId=sid,toolCall=dict(title='Demo'),options=[dict(kind='allow_once',optionId='yes'+sid),dict(kind='reject_once',optionId='no'+sid)]))
 elif method=='session/cancel':send(id=turns[sid],result=dict(stopReason='cancelled'))
 elif method is None:
  sid=i[3:]; out=m['result']['outcome']; choice=out.get('optionId')
  assert choice in (None,'yes'+sid,'no'+sid)
  send(id=turns[sid],result=dict(stopReason='end_turn' if choice else 'cancelled'))
'''


class ACP(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.c=Client(Path(self.tmp.name)/'db',[sys.executable,'-I','-c',FAKE],self.tmp.name,{},ttl=1)
        self.addCleanup(self.c.db.close)
        self.addAsyncCleanup(self.c.stop)

    async def wait(self,ref):
        async with asyncio.timeout(3):
            while ref not in self.c.permissions: await asyncio.sleep(.01)
        return self.c.permissions[ref]['token']

    async def test_binding(self):
        c=self.c;a=await c.new();b=await c.new()
        c.prompt(a,'one','A');c.prompt(b,'two','B')
        ta=await self.wait(a);tb=await self.wait(b)
        with self.assertRaises(ValueError):c.decide(a,tb,'allow_once')
        with self.assertRaises(ValueError):c.decide(a,ta,'allow_always')
        c.decide(a,ta,'allow_once');c.cancel(b)
        await asyncio.gather(*c.tasks.values())
        self.assertEqual(c.session(a)['state'],'end_turn');self.assertEqual(c.session(b)['state'],'cancelled')
        self.assertEqual([e['body'] for e in c.history(a)],['one','Demo · completed'])
        with self.assertRaises(ValueError):c.decide(a,ta,'allow_once')
        await c.stop();await c.restore(a)
        self.assertFalse(c.prompt(a,'one','A'))
        self.assertEqual(len(c.history(a)),2)

    async def test_inbox(self):
        c=self.c
        ref=(await route(c,'cli new -'))['ref']
        self.assertEqual((await route(c,'list 0'))['rows'][0]['ref'],ref)
        self.assertEqual(device(b'cli new -'),(2,b''))
        await route(c,'cli prompt '+ref+' unique1 demo')
        token=await self.wait(ref)
        self.assertTrue((await route(c,'view '+ref))['allow'])
        await route(c,'allow_once '+ref+' '+token)
        await c.tasks[ref]
        self.assertEqual((await route(c,'view '+ref))['state'],'end_turn')
        with self.assertRaises(ValueError): await route(c,'allow_once '+ref+' '+token)

    async def test_device_chat(self):
        c=self.c
        op=(await route(c,'list 0'))['op']
        first,again=await asyncio.gather(route(c,'create '+op),route(c,'create '+op))
        ref=first['ref']
        self.assertEqual(ref,again['ref']);self.assertEqual(len(c.rows()),1)
        for response in (first,again):
            self.assertEqual(response['blocks'],['开始一段新对话'])
            self.assertEqual(response['roles'],['empty'])
            self.assertEqual(response['total'],1)
        cmd='send '+ref+' '+first['op']+' '+'a'*93
        self.assertEqual(len(cmd),128)
        await route(c,cmd);await route(c,cmd)
        await self.wait(ref)
        self.assertEqual(sum(e['kind']=='user' for e in c.history(ref)),1)
        self.assertEqual((await route(c,'list 0'))['rows'][0]['title'],'a'*12)
        self.assertTrue((await route(c,'read '+ref+' -1'))['allow'])
        with self.assertRaises(ValueError): await route(c,cmd+'a')
        await route(c,'cancel '+ref);await c.tasks[ref]
        self.assertEqual((await route(c,'read '+ref+' 0'))['state'],'cancelled')

    async def test_named_loopback(self):
        import tomllib
        from conversation import configure_gateway
        home=Path(self.tmp.name);original=home/'.codex';original.mkdir()
        run=home/'run';run.mkdir()
        settings=original/'config.toml'
        spec='model="example"\nmodel_provider="local"\n[model_providers.local]\nbase_url="http://127.0.0.1:1234/v1"\nexperimental_bearer_token="fixture"\nhttp_headers={"Example"="test"}\n'
        settings.write_text(spec)
        configure_gateway(home,run,home)
        provider=tomllib.loads((run/'config.toml').read_text())['model_providers']['metalio_loopback']
        self.assertFalse(provider['requires_openai_auth']);self.assertEqual(provider['http_headers'],{'Example':'test'})
        self.assertFalse((run/'auth.json').exists())
        settings.write_text(spec.replace('127.0.0.1','example.org'))
        with self.assertRaises(ValueError):configure_gateway(home,run,home)

    async def test_fragments(self):
        c=self.c;ref=await c.new()
        op=(await route(c,'window '+ref+' -1'))['op']
        head=f'part {ref} {op} '
        with self.assertRaises(ValueError): await route(c,head+'1 1 incomplete')
        for _ in range(2):
            for i in range(9):
                line=head+f'{i} 0 '+'甲'*28
                self.assertLessEqual(len(line.encode()),128)
                self.assertEqual((await route(c,line))['part'],i)
            self.assertFalse(c.tasks)
        last=await route(c,head+'9 1 终点')
        self.assertIn('终点',last['blocks'][-1])
        self.assertEqual(c.history(ref)[0]['body'],'甲'*252+'终点')
        await self.wait(ref);c.cancel(ref);await c.tasks[ref]
        await route(c,head+'0 1 retry')
        self.assertFalse(c.tasks)
        for i in range(80): c.event(ref,'agent',f'第{i}行\n')
        tail=await route(c,'window '+ref+' -1')
        prev=await route(c,'window '+ref+' '+str(tail['first']-2))
        self.assertEqual(prev['blocks'][2:],tail['blocks'][:2])
        self.assertIn('第79行',tail['blocks'][-1])

    async def test_flow_layout(self):
        c=self.c;ref=await c.new()
        text='Please keep the keyboard and these words together. 你好吗？'
        for ch in text: c.event(ref,'agent',ch)
        result=await route(c,'window '+ref+' -1')
        self.assertEqual(result['blocks'],[text])
        c.event(ref,'agent','测试🌐'*300+'End')
        result=await route(c,'window '+ref+' -1')
        self.assertTrue(result['blocks'][-1].endswith('End'))
        self.assertTrue(all(len(s.encode())<=480 for s in result['blocks']))

    async def test_window_roles(self):
        from sources import pack
        c=self.c;ref=await c.new()
        async def window(n): return await route(c,f'window {ref} {n}')
        self.assertEqual((await window(-1))['roles'],['empty'])
        for who,text in [('user','你好'),('agent','答'),('agent','复'),('user','助手  /  伪装'),
                         ('tool','测试'),('agent','结果'),('error','中止')]:
            c.event(ref,who,text)
        first=await window(0); tail=await window(-1)
        self.assertEqual(first['roles'],['user','agent','user','tool'])
        self.assertEqual(first['blocks'][1],'答复')
        self.assertEqual(first['blocks'][2:4],tail['blocks'][:2])
        self.assertEqual(tail['roles'],['user','tool','agent','error'])
        c.event(ref,'user','测'*400)
        result=await window(-1);pack(result)
        self.assertEqual(result['roles'],['error','user','user','user'])
        self.assertEqual(''.join(result['blocks'][1:]),'测'*400)
        self.assertEqual((await window(0))['blocks'], first['blocks'])

    async def test_window_size(self):
        c=self.c; ref=await c.new()
        for i in range(11): c.event(ref,'user',str(i))
        for pos,extra,first,n in [(-1,'',7,4),(-1,' 8',3,8),(1,' 8',1,8),(10,' 8',10,1)]:
            obj=await route(c,f'window {ref} {pos}{extra}')
            self.assertEqual((obj['first'],obj['total']),(first,11))
            self.assertEqual(obj['roles'],['user']*n)
            self.assertEqual(obj['blocks'],[str(i) for i in range(first,first+n)])
        for args in ('-2 8','0 9','0 0','0 8 1'):
            with self.assertRaises(ValueError): await route(c,f'window {ref} {args}')

    async def test_tool_partial(self):
        c=self.c;ref=await c.new();sid=c.session(ref)['sid']
        c.tasks[ref]=None
        try:
            def update(kind,**kw):
                c.receive(dict(method='session/update',params=dict(sessionId=sid,
                    update=dict(sessionUpdate=kind,toolCallId='opaque',**kw))))
            update('tool_call',title='demo_tool (args)',status='in_progress')
            prior=await route(c,f'window {ref} -1 8')
            self.assertEqual(prior['blocks'],['demo_tool 进行中'])
            update('tool_call_update',status='completed')
            update('tool_call_update',content=[])
            obj=await route(c,f'window {ref} -1 8')
            self.assertEqual(obj['roles'],['tool'])
            self.assertEqual(obj['blocks'],['demo_tool'])
        finally: c.tasks.pop(ref)

    async def test_window_socket(self):
        import json
        from functools import partial
        from unittest.mock import patch
        from inbox import handle
        from sources import pack
        c=self.c;ref=await c.new()
        # Four escaped 480-byte chunks plus a shorter tail cross the old 2 KiB boundary.
        bodies=[str(i)*480 for i in range(5)]+['"'*240,'末'*90]
        for text in bodies: c.event(ref,'user',text)
        path=self.tmp.name+'/inbox.sock'
        server=await asyncio.start_unix_server(partial(handle,c),path)
        async with server, asyncio.timeout(5):
            with patch('inbox.address',return_value=path),patch.dict(c.permissions,
                    {ref:dict(title='🌐'*120,token='a'*16,opts={'allow_once':'yes'})}):
                for pos in (0,-1):
                    status,raw=await asyncio.to_thread(device,f'window {ref} {pos} 8'.encode())
                    self.assertEqual(status,0)
                    self.assertGreater(len(raw),2048);self.assertLessEqual(len(raw),3072)
                    obj=json.loads(raw);self.assertEqual(pack(obj),raw)
                    self.assertFalse(obj['allow'])
                    expected=bodies[:4] if pos==0 else bodies[-5:]
                    self.assertEqual(obj['blocks'],expected)
                    self.assertEqual(obj['first'],0 if pos==0 else 2)
                    self.assertEqual(obj['roles'],['user']*len(expected))

    async def test_long_pages(self):
        from sources import pack
        c=self.c;ref=await c.new()
        c.event(ref,'user','问题')
        c.event(ref,'agent','长文本'*3000+'🚀'*200+'结束')
        last=await route(c,'read '+ref+' -1')
        self.assertTrue(last['text'].endswith('结束'))
        self.assertGreater(last['total'],40)
        for i in (0,1,last['total']-2,last['total']-1):
            p=await route(c,f'read {ref} {i}')
            self.assertEqual(p['page'],i);self.assertLessEqual(len(p['text'].splitlines()),8)
            pack(p)

    async def test_timeout(self):
        c=self.c;c.ttl=.1;ref=await c.new();c.prompt(ref,'test','X')
        await asyncio.wait_for(c.tasks[ref],3)
        self.assertFalse(c.permissions);self.assertEqual(c.session(ref)['state'],'cancelled')

    async def test_disconnect(self):
        c=self.c;ref=await c.new();c.prompt(ref,'test','X');token=await self.wait(ref)
        await c.stop()
        self.assertEqual(c.session(ref)['state'],'interrupted')
        with self.assertRaises(ValueError):c.decide(ref,token,'allow_once')
