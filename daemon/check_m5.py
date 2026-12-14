"""Opt-in test of the installed M5 module across two fresh runtime directories."""
import asyncio
import os
from pathlib import Path
import secrets
import sys
import tempfile

sys.path.insert(0,str(Path.home()/'.local/lib/metalio'))
from inbox import Client, route
from conversation import configure_gateway


async def main():
    os.umask(0o077)
    home=Path.home()
    adapter=home/'.local/share/metalio-acp/adapter/node_modules/.bin'
    with tempfile.TemporaryDirectory(dir='/dev/shm',prefix='metalio-m5-') as td:
        base=Path(td)
        work=base/'work';work.mkdir()
        marker=secrets.token_hex(4)
        for i in range(2):
            runtime=base/str(i);runtime.mkdir()
            env=dict(HOME=td,PATH=f'{adapter}:{home}/.local/bin:/usr/bin:/bin',LANG='C.UTF-8')
            env.update(configure_gateway(base,runtime,home))
            c=Client(base/'test.db',['codex-acp'],work,env,ttl=2)
            try:
                if i==0:
                    op=(await route(c,'list 0'))['op']
                    ref=(await route(c,'create '+op))['ref']
                    sid=c.session(ref)['sid']
                    prompt=f'No tools. Remember {marker}. Reply only ACK.'
                else:
                    assert (await route(c,'create '+op))['ref']==ref
                    assert await c.restore(ref)==sid
                    prompt='No tools. Reply only with the previous code.'
                query=f'read {ref} -1'
                view=await route(c,query)
                line=f"send {ref} {view['op']} {prompt}"
                assert len(line.encode())<=128
                await route(c,line)
                await asyncio.wait_for(c.tasks[ref],90)
                await route(c,line)
                result=await route(c,query)
                expected='ACK' if not i else marker
                history=c.history(ref)
                last=max(j for j,e in enumerate(history) if e['kind']=='user')
                answer=''.join(e['body'] for e in history[last+1:] if e['kind']=='agent').strip()
                print('state',result['state'],'reply length',len(answer),'contains',expected in answer,'session files',len(list((base/'sessions').rglob('*.jsonl'))),'db count',len(list(runtime.glob('*.sqlite'))))
                ok=answer==expected and result['text'].strip().endswith(expected)
                print('turn',i+1,'matched',ok,'pages',result['total'],flush=True)
                assert ok and result['state']=='end_turn' and not c.tasks
            finally:
                await c.stop();c.db.close()
                await asyncio.sleep(1)
            (runtime/'auth.json').unlink(missing_ok=True)
            runtime.rename(base/f'previous-{i}')


if __name__=='__main__':
    if sys.argv[1:]!=['--live']: raise SystemExit('Pass --live for two real calls')
    try: asyncio.run(main())
    except Exception as exc: raise SystemExit(type(exc).__name__)
