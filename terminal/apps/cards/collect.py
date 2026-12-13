"""Bounded A2UI v0.8 snapshot -> Metalio display rows. No remote code or URLs."""
from datetime import datetime
import json
from pathlib import Path
import re


def text(v):
    if not isinstance(v,str) or not 1<=len(v)<=20 or not v.isprintable():
        raise ValueError('label')
    return v


def sample():
    with open('/proc/uptime') as f:
        hours=int(float(f.read().split()[0])/3600)
    return {'summary':'NAS 运行概览','messages':[
        {'surfaceUpdate':{'surfaceId':'panel','components':[
            {'id':'root','component':{'Column':{'children':{'explicitList':['clock','card','reload']}}}},
            {'id':'clock','component':{'Text':{'text':{'path':'/time'}}}},
            {'id':'card','component':{'Card':{'child':'uptime'}}},
            {'id':'uptime','component':{'Text':{'text':{'path':'/uptime'}}}},
            {'id':'reload','component':{'Button':{'child':'label','action':{'name':'refresh'}}}},
            {'id':'label','component':{'Text':{'text':{'literalString':'刷新'}}}}]}},
        {'dataModelUpdate':{'surfaceId':'panel','path':'/','contents':[
            {'key':'time','valueString':datetime.now().strftime('NAS   %m-%d  %H:%M')},
            {'key':'uptime','valueString':f'已运行   {hours} 小时'}]}},
        {'beginRendering':{'surfaceId':'panel','root':'root'}}]}


def render(doc):
    summary=text(doc['summary'])
    try:
        nodes,values,seen,rows={},{},set(),[]
        root=None
        messages=doc['messages']
        if not isinstance(messages,list) or len(messages)>12: raise ValueError
        for msg in messages:
            (kind,p),=msg.items()
            if p['surfaceId']!='panel': raise ValueError
            if kind=='surfaceUpdate':
                for n in p['components']:
                    nodes[n['id']]=n['component']
                    if len(nodes)>16: raise ValueError
            elif kind=='dataModelUpdate' and p.get('path','/')=='/':
                for e in p['contents']:
                    if not re.fullmatch('[a-zA-Z_][a-zA-Z0-9_]{0,31}',e['key']): raise ValueError
                    values['/'+e['key']]=text(e['valueString'])
            elif kind=='beginRendering' and root is None and set(p)=={'surfaceId','root'}:
                root=p['root']
            else: raise ValueError
        def visit(key,style='text',depth=1):
            if key in seen or depth>4: raise ValueError
            seen.add(key)
            (kind,spec),=nodes[key].items()
            if kind=='Column' and depth==1:
                for child in spec['children']['explicitList']: visit(child,depth=depth+1)
            elif kind=='Card' and style=='text': visit(spec['child'],'card',depth+1)
            elif kind=='Button' and style=='text' and spec['action']=={'name':'refresh'}:
                visit(spec['child'],'refresh',depth+1)
            elif kind=='Text':
                (binding,v),=spec['text'].items()
                if binding=='path': v=values[v]
                elif binding!='literalString': raise ValueError
                rows.append(dict(kind=style,label=text(v)))
            else: raise ValueError
        visit(root)
        if not 1<=len(rows)<=4 or len(seen)!=len(nodes): raise ValueError
        return dict(summary=summary,rows=rows,fallback=False)
    except (TypeError,KeyError,ValueError,AttributeError):
        return dict(summary=summary,rows=[],fallback=True)


if __name__=='__main__':
    source=Path.home()/'.local/share/metalio/cards.json'
    if source.exists():
        with source.open('rb') as f: raw=f.read(16385)
        if len(raw)>16384: raise SystemExit(1)
        document=json.loads(raw)
    else: document=sample()
    print(json.dumps(render(document),ensure_ascii=False,separators=(',',':')))
