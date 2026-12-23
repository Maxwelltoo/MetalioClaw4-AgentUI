"""Exercise the real Lua binding and daemon in one test without a device or NAS."""
from pathlib import Path
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / 'daemon'))
from metalio import Service
from sources import Collector


def run(binary, example=False):
    service = Service(bytes(32))
    service.sources[b'query-demo'] = Collector(HERE.parents[1] / 'examples/query-demo')
    count = 0
    args = [binary, HERE.parents[1] / 'examples/query-demo/main.lua', 'demo'] if example else [binary, HERE / 'query.lua']
    with subprocess.Popen(args, stdout=subprocess.PIPE, stdin=subprocess.PIPE) as child:
        try:
            while size := child.stdout.read(1):
                assert 1 <= size[0] <= 128
                payload = child.stdout.read(size[0])
                assert len(payload) == size[0]
                header = struct.pack('!BBBBHHB', 1, 5, 255, 0, 720, 720, len(payload))
                status, reply = service.device((header + payload).ljust(144, b'\0'))
                if not example and count == 10:
                    # An older server must deny the unknown, full-size request.
                    assert len(payload) == 128 and status == 2
                if not example and count == 11:
                    assert status == 0
                    reply = b'{"items":[],"total":1,"revision":"x"}'
                child.stdin.write(bytes([status]) + reply + b'\n')
                child.stdin.flush()
                count += 1
            assert child.wait(timeout=2) == 0 and count == (5 if example else 12), count
        finally:
            if child.poll() is None:
                child.kill()
    print('Lua/daemon query bridge passed:', count, 'requests')


if __name__ == '__main__':
    run(sys.argv[1])
    run(sys.argv[1], example=True)
