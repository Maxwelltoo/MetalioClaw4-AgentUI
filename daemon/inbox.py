"""Local ACP host. Start explicitly with `inbox.py serve` in a separate user unit."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import struct
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from acp_client import Client
from agent_catalog import discover
import conversation


def address():
    return str(Path(os.environ['XDG_RUNTIME_DIR'])/'metalio-inbox.sock')


def exchange(data):
    with socket.socket(socket.AF_UNIX) as peer:
        peer.settimeout(12)
        peer.connect(address())
        peer.sendall(data+b'\n')
        with peer.makefile('rb') as stream:
            raw=stream.readline(3074)
            if not raw.endswith(b'\n') or len(raw)>3073: raise ValueError('frame')
            return raw[:-1]


def device(data):
    if not data or b'\n' in data or data.startswith(b'cli '): return 2,b''
    try:
        raw=exchange(data)
        return (0,raw) if raw else (2,b'')
    except (OSError,ValueError): return 1,b''


def config_summary(options):
    result=[]
    for source in options or []:
        item={k:source[k] for k in ('id','name','currentValue','category','type') if k in source}
        choices=source.get('options') or []
        if choices:
            current=source.get('currentValue')
            selected=[]
            for choice in choices:
                if choice.get('value')==current or len(selected)<12:
                    selected.append({k:choice[k] for k in ('value','name') if k in choice})
                if len(selected)>=12 and any(x.get('value')==current for x in selected): break
            item['options']=selected
        result.append(item)
    return result


def view(c,ref):
    row=c.session(ref)
    logs=c.db.execute('SELECT kind,body FROM events WHERE ref=? ORDER BY seq DESC LIMIT 32',(ref,)).fetchall()
    text=''.join(('\n' if r['kind']!='agent' else '')+r['body'] for r in reversed(logs)).strip()
    out=dict(ref=ref,state=row['state'],text=text[-145:] or '等待消息',profile=c.profile)
    details=c.db.execute("SELECT kind,body FROM events WHERE ref=? AND kind IN ('plan','tool','error') ORDER BY seq DESC LIMIT 16",(ref,)).fetchall()
    plans=[r['body'] for r in details if r['kind']=='plan']
    tools=[r['body'] for r in details if r['kind']=='tool']
    errors=[r['body'] for r in details if r['kind']=='error']
    if plans: out['plan']=plans[0]
    if tools: out['tools']=tools[:8]
    if errors: out['error']=errors[0]
    if row['state'] in ('end_turn','cancelled','interrupted'):
        out['stopReason']=row['state']
    if ref in c.options:
        out['configOptions']=config_summary(c.options[ref])
    if ref in c.permissions:
        req=c.permissions[ref]
        remaining=max(0,int((req['deadline']-asyncio.get_running_loop().time())*1000))
        out.update(token=req['token'],title=req['title'],allow='allow_once' in req['opts'] and len(req['title'])<=64,
                   permissionOptions=sorted(req['opts']),remainingMs=remaining,
                   confirmation='tool_call title and selected permission option')
    return out


async def route(c,line):
    if line.startswith(('create ','read ','send ','window ','part ')):
        return await conversation.command(c,line)
    if line.startswith('cli '):
        _,cmd,arg=line.split(' ',2)
        if cmd=='new': return view(c,await c.new())
        if cmd=='speak':
            if c.session(arg)['state']!='end_turn': raise ValueError('no completed reply')
            start=c.db.execute("SELECT max(seq) FROM events WHERE ref=? AND kind='user'",(arg,)).fetchone()[0]
            text=''
            for row in c.db.execute("SELECT body FROM events WHERE ref=? AND seq>? AND kind='agent' ORDER BY seq",(arg,start)):
                text+=row[0][:1024]
                if len(text)>=1024: break
            import re
            text=re.sub(r'```.*?(?:```|$)|`[^`]*`|https?://\S+', ' ', text, flags=re.S)
            text=' '.join(text.split())[:150]
            if not text: raise ValueError('no spoken content')
            return dict(text=text)
        if cmd=='prompt':
            ref,op,text=arg.split(' ',2)
            c.prompt(ref,text,op)
            return view(c,ref)
        raise ValueError('command')
    args=line.split(' ')
    if args==['notices']:
        rows=c.inbox_rows()
        waiting=sum(r['state']=='waiting' for r in rows)
        running=sum(r['state'] in ('running','cancelling') for r in rows)
        unread=sum(bool(r['revision']) for r in rows)
        # Order, activity and unrelated sessions must not retrigger a pending alert.
        # Include the approval identity so successive prompts on one turn are distinct.
        alerts=[]
        for row in rows:
            ref=row['ref']
            if row['revision']: alerts.append(('unread',ref,row['revision']))
            if row['state']=='waiting': alerts.append(('waiting',ref,c.permissions.get(ref,{}).get('token','')))
        material=json.dumps(sorted(alerts),separators=(',',':'))
        revision=int.from_bytes(hashlib.sha256(material.encode()).digest()[:8],'big')
        return dict(waiting=waiting,running=running,unread=unread,revision=f'{revision:016x}')
    if args==['agents']:
        return {'active': c.profile, 'agents': [{'id': name, 'available': True} for name in discover(Path.home())]}
    if len(args)==2 and args[0]=='options':
        c.session(args[1])
        try:
            await c.restore(args[1])
        except (RuntimeError,ValueError,KeyError,OSError,asyncio.TimeoutError):
            await c.start()
            result=await c.call('session/new',dict(cwd=c.cwd,mcpServers=[]))
            c.options[args[1]]=result.get('configOptions',[])
        return {'ref': args[1], 'profile': c.profile, 'configOptions': config_summary(c.options.get(args[1], []))}
    if len(args)==3 and args[0]=='mode':
        await c.set_mode(args[1],args[2])
        return view(c,args[1])
    if len(args)==4 and args[0]=='config':
        await c.set_config(args[1],args[2],args[3])
        return view(c,args[1])
    if args[0]=='list' and len(args)==2 and args[1].isdigit():
        rows=c.inbox_rows();start=int(args[1])*4
        items=[]
        for r in rows[start:start+4]:
            first=c.db.execute("SELECT body FROM events WHERE ref=? AND kind='user' ORDER BY seq LIMIT 1",(r['ref'],)).fetchone()
            title=' '.join(first[0].split())[:12] if first else '新会话'
            items.append(dict(ref=r['ref'],state=r['state'],title=title,unread=bool(r['revision'])))
        return dict(profile=c.profile,more=len(rows)>start+4,rows=items,op=secrets.token_hex(8),
                    waiting=sum(r['state']=='waiting' for r in rows),
                    running=sum(r['state'] in ('running','cancelling') for r in rows),
                    unread=sum(bool(r['revision']) for r in rows))
    if len(args)==2 and args[0]=='view': return view(c,args[1])
    if len(args)==2 and args[0]=='delete':
        c.delete_session(args[1])
        return {'deleted':args[1]}
    if len(args)==2 and args[0]=='cancel': c.cancel(args[1])
    elif len(args)==3 and args[0] in ('allow_once','cancel_permission'):
        c.decide(args[1],args[2],'allow_once' if args[0]=='allow_once' else 'cancel')
    else: raise ValueError('command')
    return view(c,args[1])


async def handle(c,reader,writer):
    try:
        peer=writer.get_extra_info('socket')
        if struct.unpack('3i',peer.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))[1]!=os.getuid(): return
        line=await asyncio.wait_for(reader.readuntil(b'\n'),2)
        obj=await route(c,line[:-1].decode())
        writer.write(conversation.wire_json(obj)+b'\n')
        await writer.drain()
    except Exception:
        writer.write(b'\n')
    finally: writer.close()


async def serve(profile='codex'):
    import fcntl
    os.umask(0o077)
    root=Path.home()/'.local/share/metalio-acp'
    lock=(root/'host.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    env=dict(HOME=str(root),CODEX_HOME=str(root/'codex'),LANG='C.UTF-8',PATH=f"{root}/adapter/node_modules/.bin:{Path.home()}/.local/bin:/usr/bin:/bin")
    state=root/'state.db'
    if os.environ.get('METALIO_TEST')=='1':
        # Keep all hardware acceptance sessions in the temporary service directory.
        test=Path(os.environ['RUNTIME_DIRECTORY'])/'acceptance'
        test.mkdir(mode=0o700,exist_ok=True)
        state=test/'test.db'
        env['HOME']=str(test)
        env.update(conversation.configure_gateway(test,test,Path.home()))
    elif os.environ.get('METALIO_LOOPBACK')=='1':
        env.update(conversation.configure_gateway(root,Path(os.environ['RUNTIME_DIRECTORY']),Path.home()))
    if profile not in ('codex','opencode'):
        raise ValueError('profile')
    if profile=='opencode':
        from agent_catalog import discover, opencode_client
        binary=discover(Path.home()).get('opencode')
        endpoint=os.environ.get('METALIO_OPENCODE_ENDPOINT','')
        model=os.environ.get('METALIO_OPENCODE_MODEL','metalio/demo')
        if not binary or not endpoint:
            raise RuntimeError('OpenCode requires discovered binary and explicit endpoint')
        c=opencode_client(root/'opencode',binary,endpoint,model)
    else:
        c=Client(state,['codex-acp'],root/'work',env,profile='codex')
    path=Path(address())
    if path.is_socket(): path.unlink()
    server=await asyncio.start_unix_server(lambda r,w:handle(c,r,w),path=path,limit=8192)
    try:
        async with server: await server.serve_forever()
    finally: await c.stop()


if __name__=='__main__':
    args=sys.argv[1:]
    if args and args[0]=='serve': asyncio.run(serve(args[1] if len(args)==2 else 'codex'))
    else:
        if args==['new']: args=['cli','new','-']
        elif args and args[0]=='prompt' and len(args)==4: args=['cli',*args]
        elif args==['list']: args.append('0')
        data=' '.join(args).encode()
        if not data or b'\n' in data: raise SystemExit('invalid input')
        result=exchange(data)
        if not result: raise SystemExit('request denied or unavailable')
        print(result.decode())
