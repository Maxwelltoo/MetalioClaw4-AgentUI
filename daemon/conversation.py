"""Device projections and idempotent commands for the 128-byte Inbox transport."""
import asyncio
import json
from pathlib import Path
import re
import secrets
import tomllib
from urllib.parse import urlsplit


def configure_gateway(root, runtime, home):
    original=home/'.codex'
    settings=tomllib.loads((original/'config.toml').read_text())
    url=urlsplit(settings['openai_base_url'])
    if (url.hostname not in ('localhost','127.0.0.1','::1') or url.scheme not in ('http','https')
            or url.username or url.password or url.query or url.fragment
            or settings.get('model_provider','openai')!='openai' or 'profile' in settings):
        raise ValueError('unsupported gateway')
    # RuntimeDirectory is private to this service. Only session history persists.
    config=dict(model=settings['model'],model_provider='metalio_loopback',sandbox_mode='read-only',
                approval_policy='on-request',web_search='disabled',cli_auth_credentials_store='file')
    (runtime/'config.toml').write_text(''.join(f'{k} = {json.dumps(v)}\n' for k,v in config.items()) +
        '[model_providers.metalio_loopback]\nname = "Local gateway"\nwire_api = "responses"\nrequires_openai_auth = true\nbase_url = '+json.dumps(settings['openai_base_url'])+'\n')
    (runtime/'auth.json').write_bytes((original/'auth.json').read_bytes())
    sessions=root/'sessions'
    sessions.mkdir(exist_ok=True,mode=0o700)
    link=runtime/'sessions'
    if not link.exists(): link.symlink_to(sessions,target_is_directory=True)
    if link.resolve()!=sessions.resolve(): raise ValueError('session path')
    return dict(CODEX_HOME=str(runtime),HTTP_PROXY='http://127.0.0.1:1',HTTPS_PROXY='http://127.0.0.1:1',NO_PROXY='127.0.0.1,localhost,::1')


def pages(c,ref):
    # Conservative width even for wide glyphs and hard line breaks. Preserve chunk boundaries only for roles.
    out=[];lines=[];line='';width=0;last=None
    labels={'user':'我','agent':'助手','tool':'工具','plan':'进度','error':'错误'}
    def flush():
        nonlocal line,width,lines
        lines.append(line);line='';width=0
        if len(lines)==8:
            out.append('\n'.join(lines));lines=[]
    for kind,body in c.db.execute('SELECT kind,body FROM events WHERE ref=? ORDER BY seq',(ref,)):
        if kind not in labels: continue
        if kind!='agent' or last!='agent':
            if line: flush()
            line=labels[kind]+'  /  ';width=10
        last=kind
        for char in body:
            if char=='\n': flush();continue
            if char=='\r': continue
            if not char.isprintable(): char=' '
            cost=1 if char in ' il.,:;!|0123456789abcdefghijklmnopqrstuvwxyz' else 2
            if ord(char)>65535: cost=3
            if width+cost>36: flush()
            line+=char;width+=cost
    if line: flush()
    if lines: out.append('\n'.join(lines))
    return out or ['开始一段新对话']


def reading(c,ref,index=-1):
    row=c.session(ref)
    history=pages(c,ref)
    page=len(history)-1 if index<0 else min(index,len(history)-1)
    data=dict(ref=ref,state=row['state'],page=page,total=len(history),text=history[page],op=secrets.token_hex(8))
    if ref in c.permissions:
        req=c.permissions[ref]
        data.update(token=req['token'],title=req['title'],allow='allow_once' in req['opts'] and len(req['title'])<=64)
    return data


def token(value):
    if not re.fullmatch('[0-9a-f]{16}',value): raise ValueError('operation id')
    return 'device:'+value


async def command(c,line):
    args=line.split(' ',3)
    if args[0]=='create' and len(args)==2:
        op=token(args[1])
        async with c.creation_lock:
            found=c.db.execute('SELECT ref FROM creations WHERE op=?',(op,)).fetchone()
            if found:
                if not found[0]: raise ValueError('creation outcome unknown')
                return reading(c,found[0])
            c.db.execute('INSERT INTO creations VALUES(?,NULL)',(op,))
            ref=await c.new()
            c.db.execute('UPDATE creations SET ref=? WHERE op=?',(ref,op))
            return reading(c,ref)
    if args[0]=='read' and len(args)==3:
        return reading(c,args[1],int(args[2]))
    if args[0]=='send' and len(args)==4:
        _,ref,op,text=args
        if len(line.encode())>128 or not text.isprintable(): raise ValueError('message')
        c.prompt(ref,text,token(op))
        return reading(c,ref)
    raise ValueError('unknown command')
