"""MCP stdio tools for the paired device. No agent config is modified."""
import asyncio
import base64
import json
from pathlib import Path
import sys
from typing import Annotated

sys.path.insert(0, str(Path.home()/'.local/share/metalio-mcp/deps'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult, ImageContent, TextContent, ToolAnnotations
from pydantic import Field, StrictBool
import capture
from metalio import socket_path

server = FastMCP('Metalio', log_level='ERROR')
readonly = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
recording = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True)


async def query(op, **kwargs):
    # Closing the socket on cancellation tells the daemon to abandon this request.
    try:
        async with asyncio.timeout(capture.CLIENT_TIMEOUT if op in capture.DEVICE_REQUESTS else 3):
            reader, writer = await asyncio.open_unix_connection(socket_path(), limit=4096)
            try:
                writer.write(json.dumps(dict(op=op, **kwargs)).encode() + b'\n')
                await writer.drain()
                reply = json.loads(await reader.readline())
            finally:
                writer.close()
            if op in capture.DEVICE_REQUESTS:
                return reply
            if not reply.get('online') or reply.get('status') != 'ok':
                return dict(status='unavailable', online=bool(reply.get('online')), age_s=reply.get('age_s'))
            return {k: v for k, v in reply.items() if k not in ('inbox', 'outbox', 'session')}
    except (OSError, ValueError, RuntimeError):
        return dict(status='unavailable', online=False, age_s=None)


@server.tool(annotations=readonly)
async def device_status() -> dict[str, object]:
    """Check the paired terminal (45 s), capture poll freshness (10 s), and reported auto permissions."""
    return await query('status')


@server.tool(annotations=readonly)
async def device_info() -> dict[str, object]:
    """Read the current terminal screen width and height in pixels when online."""
    return await query('device.info')


@server.tool(annotations=readonly)
async def battery_read() -> dict[str, object]:
    """Read battery charge in percent and charging state. Unavailable if stale or unknown."""
    return await query('battery.read')


@server.tool(annotations=readonly)
async def tilt_read() -> dict[str, object]:
    """Read raw mg and static tilt. With a board profile, screen_inclination_deg runs from 0 face up to 180 face down. Check tilt_quality. No heading."""
    return await query('tilt.read')


@server.tool(annotations=readonly)
async def magnetic_read() -> dict[str, object]:
    """Read the magnetometer on demand, in microtesla on uncalibrated sensor axes. No heading."""
    return await query('magnetic.read')


def jpeg_content(path):
    data = capture.read_photo(path, socket_path().parent / 'captures')
    return ImageContent(type='image', mimeType='image/jpeg', data=base64.b64encode(data).decode('ascii'))


@server.tool(annotations=recording)
async def camera_capture(include_image: StrictBool = False) -> CallToolResult:
    """Request one real photo. Device may ask for consent. Returns a temporary NAS path.

    Optional orientation describes screen tilt near shutter, never lens direction. Check tilt_quality.
    Set include_image only to return the same upright JPEG to the MCP client too. Do not retry automatically.
    """
    reply = await query('camera.capture')
    await asyncio.to_thread(capture.upright_photo, reply, socket_path().parent / 'captures')
    images = []
    if include_image and reply.get('status') == 'ok':
        try:
            images.append(jpeg_content(reply['path']))
        except (OSError, ValueError, KeyError):
            reply['image_unavailable'] = True
    return CallToolResult(structuredContent=reply, content=[TextContent(type='text', text=json.dumps(reply)), *images])


@server.tool(annotations=recording)
async def audio_record(seconds: Annotated[int, Field(strict=True, ge=1, le=15)] = 5) -> dict[str, object]:
    """Request real microphone recording (1–15 seconds). May require consent. Returns a temporary NAS WAV path.

    16 kHz mono signed 16-bit PCM. Do not retry automatically.
    """
    return await query('audio.record', seconds=seconds)


if __name__ == '__main__':
    server.run(transport='stdio')
