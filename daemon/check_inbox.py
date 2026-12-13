"""Temporary hardware test. Requires the regular Inbox host to be stopped."""
import asyncio
import os
from pathlib import Path
import sys
import tempfile
from inbox import Client, address, handle
from test_acp import FAKE


async def test():
    os.umask(0o077)
    path=Path(address())
    if path.exists(): raise SystemExit('Inbox already active')
    with tempfile.TemporaryDirectory() as td:
        fake=FAKE.replace("  send(id='ask'+sid", "  if sid=='1':continue\n  send(id='ask'+sid")
        c=Client(':memory:',[sys.executable,'-I','-c',fake],td,{},profile='TEST',ttl=240)
        try:
            a=await c.new();b=await c.new()
            c.prompt(a,'Task A','1');c.prompt(b,'Task B','2')
            server=await asyncio.start_unix_server(lambda r,w:handle(c,r,w),path=path)
            async with server:
                print('Inbox test ready',flush=True)
                await asyncio.wait_for(asyncio.gather(*list(c.tasks.values())),245)
                print('results',c.session(a)['state'],c.session(b)['state'],flush=True)
                assert c.session(a)['state']=='cancelled' and c.session(b)['state']=='end_turn'
                await asyncio.sleep(6)
        finally:
            await c.stop();path.unlink(missing_ok=True)


if __name__=='__main__':asyncio.run(test())
