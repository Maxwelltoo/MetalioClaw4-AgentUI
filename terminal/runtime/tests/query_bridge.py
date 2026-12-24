"""Exercise the real Lua binding and daemon in one test without a device or NAS."""
from pathlib import Path
import struct
import subprocess
import sys
import json
from unittest.mock import patch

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


def panel(binary):
    folder = HERE.parents[1]/'apps/smart-home'
    fixture = json.loads((folder/'query.fixture.json').read_bytes())
    service = Service(bytes(32))
    reader = Collector(folder)
    service.sources[b'smart-home'] = reader
    views = []
    with patch('queries._run',return_value=fixture), subprocess.Popen(
            [binary,folder/'main.lua','smart-home'],stdout=subprocess.PIPE,stdin=subprocess.PIPE) as child:
        while n := child.stdout.read(1):
            payload = child.stdout.read(n[0])
            slug, body = payload.split(b'\0')
            assert slug==b'smart-home'
            args = json.loads(body)
            views.append(args['view'])
            header = struct.pack('!BBBBHHB',1,5,255,0,720,720,len(payload))
            if len(views)==7:
                reader.query.expiry = 0
            status, reply = service.device((header+payload).ljust(144,b'\0'))
            assert status==0
            if len(views)==7:
                assert json.loads(reply)==dict(error='stale_cursor')
            if len(views)==8:
                assert 'room' in args and 'cursor' not in args
            if len(views)==9:
                status, reply = 1,b''
            child.stdin.write(bytes([status])+reply+b'\n')
            child.stdin.flush()
        assert child.wait(timeout=2)==0
    assert views==['devices','devices','detail','devices','rooms']+['devices']*6, views
    print('Smart home native panel passed:',len(views),'requests')


def controls(binary, watch):
    folder = HERE.parents[1]/'examples/controls-demo'
    fixture = json.loads((folder/'query.fixture.json').read_bytes())
    script = HERE/'watch.lua' if watch else folder/'main.lua'
    expected = ['hidden','one','one',None,None,'two','late'] if watch else ['one']
    with subprocess.Popen([binary,script,'watch' if watch else 'controls'],
                          stdout=subprocess.PIPE,stdin=subprocess.PIPE) as child:
        for revision in expected:
            n = child.stdout.read(1)
            assert n, revision
            slug,body = child.stdout.read(n[0]).split(b'\0')
            assert slug==b'controls-demo' and json.loads(body)['view']=='presets'
            data = dict(revision=revision,total=2,items=fixture['presets'])
            child.stdin.write((b'\x00'+json.dumps(data).encode() if revision else b'\x01')+b'\n')
            child.stdin.flush()
        child.stdin.close()
        assert child.wait(timeout=2)==0 and not child.stdout.read()
    print('Foreground watch' if watch else 'Controls demo', 'passed')


if __name__ == '__main__':
    controls(sys.argv[1], False)
    controls(sys.argv[1], True)
    run(sys.argv[1])
    run(sys.argv[1], example=True)
    panel(sys.argv[1])
