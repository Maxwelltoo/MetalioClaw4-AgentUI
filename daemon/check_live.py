"""Opt-in two-turn Codex ACP test against an existing loopback gateway on Linux."""
import asyncio
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time
import tomllib
from urllib.parse import urlsplit

sys.path.insert(0,str(Path.home()/'.local/lib/metalio'))
from inbox import Client, handle, exchange


async def request(line):
    raw=await asyncio.to_thread(exchange,line.encode())
    if not raw: raise RuntimeError('inbox request rejected')
    return json.loads(raw)


async def main():
    os.umask(0o077)
    home=Path.home()
    original=home/'.codex'
    settings=tomllib.loads((original/'config.toml').read_text())
    url=urlsplit(settings['openai_base_url'])
    if url.hostname not in ('localhost','127.0.0.1','::1') or url.scheme not in ('http','https') or url.username or url.password or url.query or url.fragment:
        raise ValueError('expected loopback gateway')
    if settings.get('model_provider','openai')!='openai' or 'profile' in settings:
        raise ValueError('unsupported provider override')
    adapter=home/'.local/share/metalio-acp/adapter/node_modules/.bin'
    with tempfile.TemporaryDirectory(dir='/dev/shm',prefix='metalio-live-') as td:
        root=Path(td); codex=root/'codex';codex.mkdir();work=root/'work';work.mkdir()
        config={k:settings[k] for k in ('model','openai_base_url')}
        config.update(sandbox_mode='read-only',approval_policy='never',web_search='disabled',cli_auth_credentials_store='file')
        config['model_provider']='metalio_loopback'
        endpoint=config.pop('openai_base_url')
        (codex/'config.toml').write_text(''.join(f'{k} = {json.dumps(v)}\n' for k,v in config.items()) +
            '[model_providers.metalio_loopback]\nname = "Local gateway"\nwire_api = "responses"\nrequires_openai_auth = true\nbase_url = '+json.dumps(endpoint)+'\n')
        (codex/'auth.json').write_bytes((original/'auth.json').read_bytes())
        env=dict(PATH=f'{adapter}:{home}/.local/bin:/usr/bin:/bin',HOME=td,CODEX_HOME=str(codex),TMPDIR=td,LANG='C.UTF-8',HTTP_PROXY='http://127.0.0.1:1',HTTPS_PROXY='http://127.0.0.1:1',NO_PROXY='127.0.0.1,localhost,::1')
        # Both exchange() and our temporary server see this process-private path.
        os.environ['XDG_RUNTIME_DIR']=td
        marker=secrets.token_hex(5)
        prompts=[f'Do not use tools. Remember the code {marker} in this conversation. Reply only ACK.', 'Do not use tools. Reply only with the exact code I gave you in the previous message.']
        for n,prompt in enumerate(prompts):
            c=Client(root/'test.db',['codex-acp'],work,env,ttl=2)
            server=await asyncio.start_unix_server(lambda r,w:handle(c,r,w),path=root/'metalio-inbox.sock',limit=8192)
            try:
                if n==0:
                    ref=(await request('cli new -'))['ref'];sid=c.session(ref)['sid']
                elif await c.restore(ref)!=sid: raise RuntimeError('session mismatch')
                before=c.history(ref);cursor=before[-1]['seq'] if before else 0
                started=time.monotonic()
                await request(f'cli prompt {ref} live-{n} {prompt}')
                if ref in c.tasks: await asyncio.wait_for(asyncio.shield(c.tasks[ref]),100)
                listing=await request('list 0')
                if [r['ref'] for r in listing['rows']] != [ref]: raise RuntimeError('listing mismatch')
                events=c.history(ref,cursor);view=await request('view '+ref)
                chunks=[e['body'] for e in events if e['kind']=='agent']
                answer=''.join(chunks).strip();expected='ACK' if n==0 else marker
                ok=(answer==expected and expected in view['text'] and view['state']=='end_turn'
                    and not any(e['kind']=='tool' for e in events))
                print('turn',n+1,'state',view['state'] if view['state'] in ('end_turn','cancelled','interrupted') else 'other','seconds',round(time.monotonic()-started,2),'chunks',len(chunks),'inbox_match',ok,'tools',sum(e['kind']=='tool' for e in events),flush=True)
                if not ok:
                    print('chunk lengths',[len(x) for x in chunks], 'expected present',expected in answer,'diagnostics', [k for k in ['error','unauthorized','401','403','429','quota','model','connection','retry','stream','sandbox','network','disabled','login','auth','timeout','proxy','unsupported','failed','invalid','usage','limit','warning'] if k in answer.lower()])
                    raise RuntimeError('unexpected reply')
                await request(f'cli prompt {ref} live-{n} {prompt}')
                if ref in c.tasks or c.history(ref,cursor)!=events: raise RuntimeError('duplicate turn')
            finally:
                server.close()
                await server.wait_closed()
                group=c.proc.pid if c.proc else None
                await c.stop()
                c.db.close()
                # Codex can briefly finish populating its skill cache after Node exits.
                # Keep the private directory alive until all inherited workers exit.
                for _ in range(50):
                    if not group: break
                    try: os.killpg(group,0)
                    except ProcessLookupError: break
                    await asyncio.sleep(.1)
                await asyncio.sleep(.5)
    print('isolated directory removed',not root.exists())


if __name__=='__main__':
    if sys.argv[1:]!=['--live']: raise SystemExit('Pass --live to make two model calls')
    try: asyncio.run(main())
    except Exception as err:
        print('test failed',type(err).__name__)
        raise SystemExit(1)
