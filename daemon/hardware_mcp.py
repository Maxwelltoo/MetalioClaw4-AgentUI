"""Read-only MCP stdio tools for the paired device. No agent config is modified."""
from pathlib import Path
import json
import socket
import sys

sys.path.insert(0,str(Path.home()/'.local/share/metalio-mcp/deps'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from metalio import socket_path

server=FastMCP('Metalio',log_level='ERROR')
readonly=ToolAnnotations(readOnlyHint=True,destructiveHint=False,idempotentHint=True,openWorldHint=False)


def query(op,fields):
    try:
        with socket.socket(socket.AF_UNIX) as peer:
            peer.settimeout(3)
            peer.connect(str(socket_path()))
            peer.sendall(json.dumps({'op':op}).encode()+b'\n')
            with peer.makefile('rb') as stream:
                reply=json.loads(stream.readline(2048))
        if not reply.get('online') or reply.get('status')!='ok':
            return dict(status='unavailable',online=bool(reply.get('online')),age_s=reply.get('age_s'))
        return {k:reply[k] for k in ('status','online','age_s',*fields)}
    except (OSError,ValueError,KeyError,RuntimeError):
        return dict(status='unavailable',online=False,age_s=None)


@server.tool(annotations=readonly)
def device_status() -> dict[str, object]:
    """Check whether the paired Metalio terminal reported within 45 seconds. Age in seconds."""
    return query('status',())


@server.tool(annotations=readonly)
def device_info() -> dict[str, object]:
    """Read the current terminal screen width and height in pixels when online."""
    return query('device.info',('width','height'))


@server.tool(annotations=readonly)
def battery_read() -> dict[str, object]:
    """Read battery charge in percent and charging state. Unavailable if stale or unknown."""
    return query('battery.read',('level','charging'))


if __name__=='__main__': server.run(transport='stdio')
