"""ACP v1 stdio client. One local profile, multiple persistent sessions."""
import asyncio
import json
import os
import re
import secrets
import signal
import sqlite3
import time
from pathlib import Path


class Client:
    def __init__(self, db, argv, cwd, env, profile='codex', ttl=90):
        self.argv, self.cwd, self.env = argv, str(Path(cwd).resolve()), env
        self.profile, self.ttl = profile, ttl
        self.db = sqlite3.connect(db, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS sessions(ref TEXT PRIMARY KEY, profile TEXT, cwd TEXT,
                sid TEXT, state TEXT, touched INTEGER, UNIQUE(profile,cwd,sid));
            CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, ref TEXT, kind TEXT, body TEXT, tag TEXT);
            CREATE INDEX IF NOT EXISTS by_ref ON events(ref,seq);
            CREATE TABLE IF NOT EXISTS creations(op TEXT PRIMARY KEY, ref TEXT);
            CREATE TABLE IF NOT EXISTS turns(op TEXT PRIMARY KEY, ref TEXT);
            CREATE TABLE IF NOT EXISTS unread(ref TEXT PRIMARY KEY, revision TEXT NOT NULL);
        ''')
        # A lost adapter cannot safely resume an in-flight tool or approval.
        for row in self.rows():
            if row['state'] in ('running', 'waiting', 'cancelling'):
                self.finish(row['ref'], 'interrupted')
        self.rpc, self.live, self.permissions, self.tasks = {}, {}, {}, {}
        self.options = {}
        self.serial, self.proc, self.reader = 0, None, None
        self.lock = asyncio.Lock()
        self.creation_lock = asyncio.Lock()

    def rows(self):
        return [dict(row) for row in self.db.execute('SELECT ref,profile,state,touched FROM sessions WHERE profile=? AND cwd=? ORDER BY touched DESC',(self.profile,self.cwd))]

    def inbox_rows(self):
        return self.db.execute("""
            SELECT s.ref,s.state,u.revision FROM sessions s LEFT JOIN unread u ON s.ref=u.ref
            WHERE s.profile=? AND s.cwd=?
            ORDER BY (s.state='waiting') DESC, (u.revision IS NOT NULL) DESC,
                     (s.state IN ('running','cancelling')) DESC, s.touched DESC, s.ref
        """, (self.profile,self.cwd)).fetchall()

    def finish(self, ref, status):
        # Coalesce notifications per conversation, retaining all turns in events.
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self.state(ref, status)
            self.db.execute('INSERT OR REPLACE INTO unread VALUES(?,?)', (ref,secrets.token_hex(8)))
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise

    def unread(self, ref):
        row=self.db.execute('SELECT revision FROM unread WHERE ref=?',(ref,)).fetchone()
        return row[0] if row else None

    def acknowledge(self, ref, revision):
        self.session(ref)
        self.db.execute('DELETE FROM unread WHERE ref=? AND revision=?',(ref,revision))

    def session(self, ref):
        row=self.db.execute('SELECT * FROM sessions WHERE profile=? AND cwd=? AND ref=?',(self.profile,self.cwd,ref)).fetchone()
        if not row:
            raise ValueError('unknown session')
        return row

    def delete_session(self, ref):
        if not re.fullmatch('[0-9a-f]{12}',ref): raise ValueError('invalid session')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            row=self.session(ref)
            if ref in self.tasks or ref in self.permissions or row['state'] in ('running','waiting','cancelling'):
                raise ValueError('busy')
            # Retain operation IDs so replay cannot recreate a deleted conversation.
            self.db.execute('UPDATE creations SET ref=NULL WHERE ref=?',(ref,))
            self.db.execute('DELETE FROM unread WHERE ref=?',(ref,))
            self.db.execute('DELETE FROM events WHERE ref=?',(ref,))
            self.db.execute('DELETE FROM sessions WHERE ref=?',(ref,))
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise
        self.live.pop(row['sid'],None)
        self.options.pop(ref,None)
        for key,part in list(getattr(self,'pending_parts',{}).items()):
            if part[1]==ref: del self.pending_parts[key]

    def history(self, ref, after=0, limit=100):
        self.session(ref)
        return [dict(row) for row in self.db.execute('SELECT seq,kind,body FROM events WHERE ref=? AND seq>? ORDER BY seq LIMIT ?',(ref,after,min(100,max(1,limit))))]

    def state(self, ref, value):
        self.db.execute('UPDATE sessions SET state=?,touched=? WHERE ref=?',(value,time.time_ns(),ref))

    def event(self, ref, kind, body, tag=None):
        if not isinstance(body,str) or not body:
            return
        if tag:
            self.db.execute('DELETE FROM events WHERE ref=? AND tag=?',(ref,tag))
        self.db.execute('INSERT INTO events(ref,kind,body,tag) VALUES(?,?,?,?)',(ref,kind,body.replace('\0',''),tag))

    def send(self, **data):
        self.proc.stdin.write(json.dumps(dict(jsonrpc='2.0',**data),allow_nan=False).encode()+b'\n')

    async def call(self, method, params, timeout=30):
        self.serial += 1
        i=self.serial
        future=self.rpc[i]=asyncio.get_running_loop().create_future()
        try:
            self.send(id=i,method=method,params=params)
            await self.proc.stdin.drain()
            return await asyncio.wait_for(future,timeout)
        finally:
            self.rpc.pop(i,None)

    async def start(self):
        async with self.lock:
            if self.proc and self.proc.returncode is None and not self.reader.done():
                return
            if self.reader:
                await self.reader
            self.proc=await asyncio.create_subprocess_exec(*self.argv,cwd=self.cwd,env=self.env,
                stdin=-1,stdout=-1,stderr=-3,limit=2**20,start_new_session=True)
            self.reader=asyncio.create_task(self.read())
            try:
                result=await self.call('initialize',dict(protocolVersion=1,clientCapabilities={},clientInfo=dict(name='metalio',version='0.1.0')))
                if result['protocolVersion']!=1:
                    raise ValueError('unsupported ACP version')
                self.caps=result.get('agentCapabilities',{})
            except BaseException:
                await self.stop()
                raise

    async def read(self):
        try:
            while line:=await self.proc.stdout.readline():
                msg=json.loads(line)
                if 'method' in msg:
                    self.receive(msg)
                elif (f:=self.rpc.get(msg.get('id'))) and not f.done():
                    if 'error' in msg:
                        f.set_exception(RuntimeError('ACP error '+str(msg['error'].get('code'))))
                    else:
                        f.set_result(msg['result'])
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            pass
        finally:
            for f in self.rpc.values():
                if not f.done(): f.set_exception(ConnectionError('ACP exited'))
            for item in self.permissions.values(): item['timer'].cancel()
            self.permissions.clear()
            self.live.clear()
            self.terminate(signal.SIGTERM)

    def terminate(self, sig):
        try: os.killpg(self.proc.pid,sig)
        except ProcessLookupError: pass

    async def stop(self):
        if self.proc:
            self.terminate(signal.SIGTERM)
            try: await asyncio.wait_for(self.proc.wait(),3)
            except asyncio.TimeoutError:
                self.terminate(signal.SIGKILL)
                await self.proc.wait()
            await self.reader
            await asyncio.gather(*list(self.tasks.values()),return_exceptions=True)
            self.proc=self.reader=None

    def receive(self, msg):
        params=msg.get('params',{})
        ref=self.live.get(params.get('sessionId'))
        if 'id' in msg:
            if msg['method']!='session/request_permission':
                self.send(id=msg['id'],error=dict(code=-32601,message='Not supported'))
                return
            opts={v['kind']:v['optionId'] for v in params['options'] if v['kind'] in ('allow_once','reject_once')}
            if ref not in self.tasks or ref in self.permissions or self.session(ref)['state']!='running':
                self.send(id=msg['id'],result={'outcome':{'outcome':'cancelled'}})
                return
            token=secrets.token_hex(8)
            loop=asyncio.get_running_loop()
            deadline=loop.time()+self.ttl
            timer=loop.call_at(deadline,self.decide,ref,token,'cancel')
            self.permissions[ref]=dict(token=token,id=msg['id'],timer=timer,deadline=deadline,opts=opts,title=params['toolCall'].get('title','Tool')[:120],confirmation='tool_call title and selected permission option')
            self.state(ref,'waiting')
            return
        if msg['method']!='session/update' or not ref or ref not in self.tasks: return
        u=params['update']; kind=u['sessionUpdate']
        if kind=='agent_message_chunk' and u['content']['type']=='text':
            chunk=u['content']['text']
            # Codex ACP emits a separate metadata notice for custom model aliases.
            # Keep this visible but never read it aloud as part of the model answer.
            if (chunk.lower().lstrip().startswith('warning: model metadata for ') and
                    'defaulting to fallback metadata' in chunk.lower() and len(chunk)<256):
                self.event(ref,'notice',chunk)
            else: self.event(ref,'agent',chunk)
        elif kind in ('tool_call','tool_call_update'):
            tag='tool:'+u['toolCallId']
            old=self.db.execute('SELECT body FROM events WHERE ref=? AND tag=?',(ref,tag)).fetchone()
            # Partial updates may omit either title or status. toolCallId is opaque.
            prior,_,state=old[0].rpartition(' · ') if old else ('','','')
            title=u.get('title') or prior or u.get('kind') or '工具'
            status=u.get('status') or state or 'pending'
            self.event(ref,'tool',title[:120]+' · '+status,tag)
        elif kind=='plan':
            self.event(ref,'plan',' '.join(e['content'] for e in u['entries'] if e['status']=='in_progress') or '—','plan')

    def decide(self,ref,token,kind):
        req=self.permissions.get(ref)
        if not req or req['token']!=token or (kind!='cancel' and kind not in req['opts']):
            raise ValueError('invalid permission')
        # Timers can run late if the event loop was blocked.
        expired=kind!='cancel' and asyncio.get_running_loop().time()>=req['deadline']
        if expired: kind='cancel'
        req['timer'].cancel()
        del self.permissions[ref]
        outcome={'outcome':'cancelled'} if kind=='cancel' else dict(outcome='selected',optionId=req['opts'][kind])
        self.send(id=req['id'],result=dict(outcome=outcome))
        self.state(ref,'running')
        if expired: raise ValueError('expired permission')

    async def new(self):
        await self.start()
        result=await self.call('session/new',dict(cwd=self.cwd,mcpServers=[]))
        sid=result['sessionId']
        ref=secrets.token_hex(6)
        self.db.execute('INSERT INTO sessions VALUES(?,?,?,?,?,?)',(ref,self.profile,self.cwd,sid,'idle',time.time_ns()))
        self.live[sid]=ref
        self.options[ref]=result.get('configOptions',[])
        return ref

    async def restore(self,ref):
        sid=self.session(ref)['sid']
        await self.start()
        if sid not in self.live:
            if 'resume' in self.caps.get('sessionCapabilities',{}): method='session/resume'
            elif self.caps.get('loadSession'): method='session/load'
            else: raise ValueError('read only')
            result=await self.call(method,dict(sessionId=sid,cwd=self.cwd,mcpServers=[]))
            self.live[sid]=ref
            self.options[ref]=result.get('configOptions',self.options.get(ref,[]))
        return sid

    def _option(self, ref, option_id):
        for option in self.options.get(ref,[]):
            if option.get('id') == option_id:
                return option
        raise ValueError('unknown config option')

    async def set_mode(self, ref, value):
        self.session(ref)
        option=self._option(ref,'mode')
        values={item.get('value') for item in option.get('options',[])}
        if value not in values: raise ValueError('unknown mode')
        await self.start()
        sid=await self.restore(ref)
        result=await self.call('session/set_mode',dict(sessionId=sid,modeId=value))
        self.options[ref]=result.get('configOptions',self.options.get(ref,[]))

    async def set_config(self, ref, option_id, value):
        self.session(ref)
        option=self._option(ref,option_id)
        values={item.get('value') for item in option.get('options',[])}
        if value not in values: raise ValueError('unknown config value')
        await self.start()
        sid=await self.restore(ref)
        result=await self.call('session/set_config_option',dict(sessionId=sid,configId=option_id,value=value))
        self.options[ref]=result.get('configOptions',self.options.get(ref,[]))

    def prompt(self,ref,text,op):
        self.session(ref)
        if not isinstance(text,str) or not text.strip() or len(text)>4096 or not op: raise ValueError('invalid turn')
        seen=self.db.execute('SELECT ref FROM turns WHERE op=?',(op,)).fetchone()
        if seen:
            if seen[0]!=ref: raise ValueError('operation conflict')
            return False
        if ref in self.tasks: raise ValueError('busy')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self.db.execute('INSERT INTO turns VALUES(?,?)',(op,ref))
            self.state(ref,'running')
            self.event(ref,'user',text)
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise
        self.tasks[ref]=asyncio.create_task(self.turn(ref,text))
        return True

    async def turn(self,ref,text):
        status='interrupted'
        try:
            sid=await self.restore(ref)
            if self.session(ref)['state']=='cancelling':
                status='cancelled';return
            result=await self.call('session/prompt',dict(sessionId=sid,prompt=[dict(type='text',text=text)]),None)
            status=result['stopReason']
        except (RuntimeError,ValueError,KeyError,OSError,asyncio.TimeoutError):
            self.event(ref,'error','ACP unavailable')
        finally:
            if ref in self.permissions: self.decide(ref,self.permissions[ref]['token'],'cancel')
            self.finish(ref,status)
            self.tasks.pop(ref,None)

    def cancel(self,ref):
        if ref not in self.tasks: raise ValueError('not running')
        if ref in self.permissions: self.decide(ref,self.permissions[ref]['token'],'cancel')
        self.state(ref,'cancelling')
        sid=self.session(ref)['sid']
        if sid in self.live: self.send(method='session/cancel',params=dict(sessionId=sid))
