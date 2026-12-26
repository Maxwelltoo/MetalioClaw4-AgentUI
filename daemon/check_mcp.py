"""Run with the official MCP Python SDK on the NAS after installing the service."""
import asyncio
from pathlib import Path
import sys
import tempfile
sys.path.insert(0,str(Path.home()/'.local/share/metalio-mcp/deps'))
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client


async def verify(runtime,offline):
    spec=StdioServerParameters(command=sys.executable,args=['-I','-B',str(Path(__file__).with_name('hardware_mcp.py'))],env={'XDG_RUNTIME_DIR':runtime})
    async with stdio_client(spec) as (r,w),ClientSession(r,w) as session:
        init=await session.initialize()
        tools=(await session.list_tools()).tools
        media = {'camera_capture', 'audio_record', 'audio_speak', 'audio_play', 'motor_vibrate'}
        assert {t.name for t in tools} == media | {'device_status','device_info','battery_read','tilt_read','magnetic_read'}
        print(init.protocolVersion,'offline' if offline else 'live')
        for t in tools:
            assert not t.annotations.destructiveHint
            if t.name in media:
                assert not t.annotations.readOnlyHint and not t.annotations.idempotentHint
                continue  # This diagnostic must never trigger capture.
            assert t.annotations.readOnlyHint
            if t.name in ('magnetic_read', 'tilt_read'):
                continue  # Optional hardware, on-demand reads tested with synthetic data.
            result=await session.call_tool(t.name,{})
            assert not result.isError
            data=result.structuredContent
            print(t.name,data)
            assert data['online']!=offline
            if offline: assert data['status']=='unavailable' and 'level' not in data and 'width' not in data
            elif t.name=='device_info': assert data['width']==data['height']==720
            elif t.name=='battery_read' and data['status']=='ok': assert 0<=data['level']<=100
        assert (await session.call_tool('session_send',{})).isError


async def main():
    import os
    with tempfile.TemporaryDirectory() as temp: await verify(temp,True)
    await verify(os.environ['XDG_RUNTIME_DIR'],False)


if __name__=='__main__': asyncio.run(main())
