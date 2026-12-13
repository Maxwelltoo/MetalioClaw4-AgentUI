import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from acp_client import Client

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

    async def test_timeout(self):
        c=self.c;c.ttl=.1;ref=await c.new();c.prompt(ref,'test','X')
        await asyncio.wait_for(c.tasks[ref],3)
        self.assertFalse(c.permissions);self.assertEqual(c.session(ref)['state'],'cancelled')

    async def test_disconnect(self):
        c=self.c;ref=await c.new();c.prompt(ref,'test','X');token=await self.wait(ref)
        await c.stop()
        self.assertEqual(c.session(ref)['state'],'interrupted')
        with self.assertRaises(ValueError):c.decide(ref,token,'allow_once')
