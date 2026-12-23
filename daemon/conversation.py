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
    provider=settings.get('model_provider','openai')
    named=provider!='openai'
    spec=settings.get('model_providers',{}).get(provider,{}) if named else {}
    endpoint=spec.get('base_url','') if named else settings['openai_base_url']
    url=urlsplit(endpoint)
    if (url.hostname not in ('localhost','127.0.0.1','::1') or url.scheme not in ('http','https')
            or url.username is not None or url.password is not None or url.query or url.fragment
            or 'profile' in settings or spec.get('wire_api','responses')!='responses'
            or (named and not spec.get('experimental_bearer_token'))):
        raise ValueError('unsupported gateway')
    # RuntimeDirectory is private to this service. Only session history persists.
    config=dict(model=settings['model'],model_provider='metalio_loopback',sandbox_mode='read-only',
                approval_policy='on-request',web_search='disabled',cli_auth_credentials_store='file')
    quote=lambda v: json.dumps(v,ensure_ascii=False)
    local=dict(name='Local gateway',wire_api='responses',base_url=endpoint,requires_openai_auth=not named)
    if named: local['experimental_bearer_token']=spec['experimental_bearer_token']
    config_text=''.join(f'{k} = {quote(v)}\n' for k,v in config.items())+'[model_providers.metalio_loopback]\n'
    config_text+=''.join(f'{k} = {quote(v)}\n' for k,v in local.items())
    if spec.get('http_headers'):
        config_text+='[model_providers.metalio_loopback.http_headers]\n'
        config_text+=''.join(f'{quote(k)} = {quote(v)}\n' for k,v in spec['http_headers'].items())
    tomllib.loads(config_text)
    (runtime/'config.toml').write_text(config_text)
    if not named: (runtime/'auth.json').write_bytes((original/'auth.json').read_bytes())
    sessions=root/'sessions'
    sessions.mkdir(exist_ok=True,mode=0o700)
    link=runtime/'sessions'
    if not link.exists(): link.symlink_to(sessions,target_is_directory=True)
    if link.resolve()!=sessions.resolve(): raise ValueError('session path')
    return dict(CODEX_HOME=str(runtime),HTTP_PROXY='http://127.0.0.1:1',HTTPS_PROXY='http://127.0.0.1:1',NO_PROXY='127.0.0.1,localhost,::1')


def pages(c,ref):
    # Conservative width even for wide glyphs and hard line breaks. Preserve chunk boundaries only for roles.
    out=[];lines=[];line='';width=0;last=None
    labels={'user':'我','agent':'助手','tool':'工具','plan':'进度','error':'错误','notice':'提示'}
    def flush():
        nonlocal line,width,lines
        lines.append(line);line='';width=0
        if len(lines)==8:
            out.append('\n'.join(lines));lines=[]
    for kind,body in c.db.execute('SELECT kind,body FROM events WHERE ref=? ORDER BY seq',(ref,)):
        if kind not in labels: continue
        if kind=='notice': body='模型使用默认能力配置'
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


def tool_summary(body):
    # ACP stores title + status. Never copy command arguments or tool output into the bubble.
    title,sep,status=body.rpartition(' · ')
    if not sep: title=body
    title=' '.join(title.split())
    name=re.match(r'[\w.-]{1,32}(?=$|[ (:/])',title)
    label=name[0] if name else '工具'
    state={'pending':'等待中','in_progress':'进行中','failed':'失败','cancelled':'已取消'}.get(status)
    return f'{label} {state}' if state else label


def blocks(c,ref):
    # The client measures glyphs. Split only at transport boundaries and preserve hard breaks.
    roles={'user','agent','tool','plan','error','notice'}
    result=[];chunk='';last=None;used=0;breaks=0
    for kind,body in c.db.execute('SELECT kind,body FROM events WHERE ref=? ORDER BY seq',(ref,)):
        if kind not in roles: continue
        if kind=='notice': body='模型使用默认能力配置'
        if kind=='tool': body=tool_summary(body)
        if kind!='agent' or last!='agent':
            if chunk: result.append((last,chunk.removesuffix('\n')))
            chunk='';used=breaks=0
        last=kind
        for ch in body:
            if ch=='\r': continue
            if ch!='\n' and not ch.isprintable(): ch=' '
            cost=2 if ch in ('\n','"','\\') else len(ch.encode())
            if used+cost>480 or breaks>=8:
                cut=max(chunk.rfind(delim) for delim in ('\n',' ','。','，','！','？'))+1
                if cut<len(chunk)*0.65: cut=len(chunk)
                result.append((kind,chunk[:cut].removesuffix('\n')))
                chunk=chunk[cut:];breaks=chunk.count('\n')
                used=len(json.dumps(chunk,ensure_ascii=False).encode())-2
            chunk+=ch;used+=cost;breaks+=int(ch=='\n')
    if chunk: result.append((last,chunk.removesuffix('\n')))
    return result or [('empty','开始一段新对话')]


def wire_json(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()


def window(c,ref,start,count=4):
    if start < -1 or not 1 <= count <= 8: raise ValueError('window bounds')
    row=c.session(ref)
    # Keep one bounded projection per recently opened conversation, skip idle rescans.
    seq=c.db.execute('SELECT max(seq) FROM events WHERE ref=?',(ref,)).fetchone()[0]
    if not hasattr(c,'windows'): c.windows={}
    cached=c.windows.get(ref)
    if cached and cached[0]==seq: history=cached[1]
    else:
        history=blocks(c,ref)
        if len(c.windows)>=4: c.windows.pop(next(iter(c.windows)))
        if len(history)<=512: c.windows[ref]=(seq,history)
    first=len(history) if start==-1 else min(start,len(history)-1)
    result=dict(ref=ref,first=first,total=len(history),blocks=[],roles=[],state=row['state'],op=secrets.token_hex(8))
    revision=c.unread(ref)
    if revision: result['revision']=revision
    if ref in c.permissions:
        req=c.permissions[ref]
        result.update(token=req['token'],title=req['title'],allow='allow_once' in req['opts'] and len(req['title'])<=64)
    # Grow backwards at the tail, so shrinking for bytes never drops the latest reply.
    candidates=(reversed(history[max(0,first-count):first]) if start==-1
                else history[first:first+count])
    used=0
    for role,block in candidates:
        used+=len(wire_json(block))-2
        if used>2200: break
        index=0 if start==-1 else len(result['blocks'])
        result['roles'].insert(index,role)
        result['blocks'].insert(index,block)
        if start==-1: result['first']-=1
        if len(wire_json(result))>3072:
            result['roles'].pop(index);result['blocks'].pop(index)
            if start==-1: result['first']+=1
            break
    if not result['blocks']: raise ValueError('window envelope')
    return result


def fragment(c,line):
    # Stop-and-wait over the existing authenticated channel. Commit only a complete turn.
    _,ref,op,number,last,text=line.split(' ',5)
    c.session(ref)
    key=token(op)
    if (len(line.encode())>128 or not text or not text.isprintable() or last not in ('0','1')
            or not number.isdecimal() or int(number)>15): raise ValueError('part')
    now=asyncio.get_running_loop().time()
    if not hasattr(c,'pending_parts'): c.pending_parts={}
    parts=c.pending_parts
    for k in list(parts):
        if parts[k][0]<now: del parts[k]
    if number=='0':
        if len(parts)>=16 and key not in parts: raise ValueError('busy')
        parts[key]=(now+60,ref,[])
    entry=parts.get(key)
    if not entry or ref!=entry[1] or int(number)!=len(entry[2]): raise ValueError('sequence')
    entry[2].append(text)
    if last=='0': return {'part':int(number)}
    msg=''.join(parts.pop(key)[2])
    if len(msg.encode())>1024: raise ValueError('length')
    c.prompt(ref,msg,key)
    return window(c,ref,-1)


async def command(c,line):
    if line.startswith('part '): return fragment(c,line)
    if line.startswith('window '):
        _,ref,start,*size=line.split(' ')
        if len(size)>2: raise ValueError('window size')
        count=int(size[0]) if size else 4
        if len(size)==2:
            # Only a previously displayed tail may acknowledge its own revision.
            if start!='-1' or not 1<=count<=8 or not re.fullmatch('[0-9a-f]{16}',size[1]):
                raise ValueError('invalid receipt')
            c.acknowledge(ref,size[1])
        return window(c,ref,int(start),count)
    args=line.split(' ',3)
    if args[0]=='create' and len(args)==2:
        op=token(args[1])
        async with c.creation_lock:
            found=c.db.execute('SELECT ref FROM creations WHERE op=?',(op,)).fetchone()
            if found:
                if not found[0]: raise ValueError('creation outcome unknown')
                return window(c,found[0],-1)
            c.db.execute('INSERT INTO creations VALUES(?,NULL)',(op,))
            ref=await c.new()
            c.db.execute('UPDATE creations SET ref=? WHERE op=?',(ref,op))
            return window(c,ref,-1)
    if args[0]=='read' and len(args)==3:
        return reading(c,args[1],int(args[2]))
    if args[0]=='send' and len(args)==4:
        _,ref,op,text=args
        if len(line.encode())>128 or not text.isprintable(): raise ValueError('message')
        c.prompt(ref,text,token(op))
        return reading(c,ref)
    raise ValueError('unknown command')
