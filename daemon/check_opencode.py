"""Probe OpenCode ACP against a disposable local OpenAI-compatible endpoint."""
import asyncio
import json
import os
import tempfile
from pathlib import Path
import sys

from agent_catalog import opencode_client


async def fake_chat(reader, writer):
    try:
        head = await reader.readuntil(b'\r\n\r\n')
        size = int(next(line.split(b':', 1)[1] for line in head.splitlines()
                        if line.lower().startswith(b'content-length:')))
        body = json.loads(await reader.readexactly(size))
        if body.get('model') != 'demo':
            writer.close()
            return
        chunks = [
            {'id':'metalio-demo','object':'chat.completion.chunk','created':1,'model':'demo',
             'choices':[{'index':0,'delta':{'role':'assistant','content':'Metalio '},'finish_reason':None}]},
            {'id':'metalio-demo','object':'chat.completion.chunk','created':1,'model':'demo',
             'choices':[{'index':0,'delta':{'content':'ready'},'finish_reason':None}]},
            {'id':'metalio-demo','object':'chat.completion.chunk','created':1,'model':'demo',
             'choices':[{'index':0,'delta':{},'finish_reason':'stop'}],
             'usage':{'prompt_tokens':1,'completion_tokens':2,'total_tokens':3}},
        ]
        payload=b''.join(b'data: '+json.dumps(chunk,separators=(',',':')).encode()+b'\n\n' for chunk in chunks)+b'data: [DONE]\n\n'
        writer.write(b'HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n'
                     b'Cache-Control: no-cache\r\nConnection: close\r\n\r\n'+payload)
        await writer.drain()
    finally:
        writer.close()


async def run():
    server = await asyncio.start_server(fake_chat, '127.0.0.1', 0)
    endpoint = f'http://127.0.0.1:{server.sockets[0].getsockname()[1]}/v1'
    with tempfile.TemporaryDirectory(prefix='metalio-opencode-') as td:
        root = Path(td)
        binary = root / 'opencode'
        binary.write_bytes(Path(os.environ['OPENCODE_BIN']).read_bytes())
        binary.chmod(0o700)
        client = opencode_client(root / 'client', binary, endpoint, 'demo')
        try:
            first = await client.new()
            sid = client.session(first)['sid']
            assert client.caps.get('sessionCapabilities', {}).get('resume') is not None
            assert client.prompt(first, 'Reply only with Metalio ready', 'demo-turn-1')
            await asyncio.wait_for(client.tasks[first], 35)
            assert client.session(first)['state'] == 'end_turn'
            assert 'Metalio ready' in ''.join(e['body'] for e in client.history(first))
            await client.stop()
        finally:
            client.db.close()
        client = opencode_client(root / 'client', binary, endpoint, 'demo')
        try:
            restored = await client.restore(first)
            assert restored == sid
            assert client.prompt(first, 'Reply only with Metalio ready', 'demo-turn-2')
            await asyncio.wait_for(client.tasks[first], 35)
            assert client.session(first)['state'] == 'end_turn'
            rows = client.history(first)
            assert sum(e['kind'] == 'user' for e in rows) == 2
            print('OpenCode ACP', client.caps.get('sessionCapabilities', {}), flush=True)
            print('text turns', sum(e['kind'] == 'user' for e in rows), 'restored', restored == sid, flush=True)
        finally:
            await client.stop()
            client.db.close()
    server.close()
    await server.wait_closed()


if __name__ == '__main__':
    if len(sys.argv) != 1 or 'OPENCODE_BIN' not in os.environ:
        raise SystemExit('Set OPENCODE_BIN to an OpenCode executable')
    asyncio.run(run())
