"""Exercise real Codex ACP against a disposable loopback Responses endpoint."""
import asyncio
import json
import os
from pathlib import Path
import tempfile
from acp_client import Client


async def respond(reader, writer):
    try:
        head=await reader.readuntil(b'\r\n\r\n')
        size=int(next((x.split(b':')[1] for x in head.lower().splitlines() if x.startswith(b'content-length:')),b'0'))
        await reader.readexactly(size)
        if b'/responses ' not in head.splitlines()[0]:
            writer.write(b'HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n');return
        item=dict(type='message',role='assistant',id='msg_test',status='in_progress',content=[])
        writer.write(b'HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n')
        def event(name,**data):
            payload=json.dumps(dict(type='response.'+name,**data))
            writer.write(('event: response.'+name+'\ndata: '+payload+'\n\n').encode())
        event('created',response=dict(id='resp_test',status='in_progress',output=[]))
        event('output_item.added',output_index=0,item=item)
        for text in ['Metalio ','ready']:
            event('output_text.delta',output_index=0,content_index=0,item_id=item['id'],delta=text)
            await writer.drain();await asyncio.sleep(.08)
        item.update(status='completed',content=[dict(type='output_text',text='Metalio ready',annotations=[])])
        event('output_item.done',output_index=0,item=item)
        event('completed',response=dict(id='resp_test',status='completed',output=[item]))
        await writer.drain()
    finally: writer.close()


async def main():
    server=await asyncio.start_server(respond,'127.0.0.1',0)
    port=server.sockets[0].getsockname()[1]
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); (root/'work').mkdir(); (root/'codex').mkdir()
        (root/'codex/config.toml').write_text(f'''model = "gpt-5.4"
model_provider = "localtest"
[model_providers.localtest]
name = "Metalio local test"
base_url = "http://127.0.0.1:{port}/v1"
wire_api = "responses"
requires_openai_auth = false
request_max_retries = 0
stream_max_retries = 0
''')
        env=dict(PATH=os.environ['PATH'],HOME=td,CODEX_HOME=str(root/'codex'),LANG='C.UTF-8',HTTP_PROXY='http://127.0.0.1:1',HTTPS_PROXY='http://127.0.0.1:1',NO_PROXY='127.0.0.1,localhost')
        async with server:
            for n in range(2):
                c=Client(root/'state.db',['codex-acp'],root/'work',env)
                try:
                    if n==0:
                        ref=await c.new();sid=c.session(ref)['sid']
                    else:
                        from inbox import route
                        assert (await route(c,'list 0'))['unread']==1
                        query=f'window {ref} -1 8'
                        assert (await route(c,query))['revision']==revision
                        assert await c.restore(ref)==sid
                    assert c.prompt(ref,'Return readiness',str(n))
                    assert not c.prompt(ref,'Return readiness',str(n))
                    await asyncio.wait_for(c.tasks[ref],35)
                    records=c.history(ref)
                    print('turn',n+1,c.session(ref)['state'],[(e['kind'],len(e['body']),e['body'] if e['body'] in ['Metalio ','ready','Metalio ready'] else 'other') for e in records])
                    assert c.session(ref)['state']=='end_turn'
                    assert [e['body'] for e in records if e['body'] in ('Metalio ','ready')]==['Metalio ','ready']*(n+1)
                    assert sum(e['kind']=='user' for e in records)==n+1
                    if n==0:
                        revision=c.unread(ref)
                        assert revision
                    else:
                        latest=await route(c,query+' '+revision)
                        assert latest['revision']!=revision
                        for _ in range(2):
                            assert 'revision' not in await route(c,query+' '+latest['revision'])
                        assert (await route(c,'list 0'))['unread']==0
                        print('restart, stale receipt and duplicate receipt passed')
                finally:
                    await c.stop();c.db.close()


if __name__=='__main__': asyncio.run(main())
