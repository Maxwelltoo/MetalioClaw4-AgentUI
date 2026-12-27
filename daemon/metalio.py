#!/usr/bin/python3 -I
"""Single-device LAN service and same-user CLI. Python 3.11+."""
import argparse
import collections
import ipaddress
import json
import os
from pathlib import Path
import secrets
import socket
import stat
import struct
import subprocess
import sys
import threading
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
if sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from actions import ActionError, ActionRegistry, strict_object
import capture

PORT = 18793
CLOCK = 9  # Optional short LAN operation. No changes to v1 heartbeat, RPC or voice.
TAIPEI_MINUTES = 8 * 60  # Device wall time, independent of NAS process timezone.
OK, UNAVAILABLE, DENIED, EMPTY, BUSY = range(5)
STATUS = ('ok', 'unavailable', 'denied', 'empty', 'busy')
FIELDS = ('cpu', 'memory', 'vol1', 'vol2', 'hours', 'running', 'total', 'unhealthy', 'failed', 'jobs')
OPS = ('status', 'health', 'device.info', 'battery.read', 'session.recv', 'session.send', 'tilt.read', *capture.DEVICE_REQUESTS)
QUEUE_LIMIT = 16
CONFIG = Path.home() / '.config/metalio'


def configuration(directory=CONFIG):
    address = ipaddress.IPv4Address((directory / 'address').read_text().strip())
    if not any(address in ipaddress.ip_network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
        raise ValueError('RFC1918 address required')
    path = directory / 'key'
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or
            info.st_mode & 0o077 or info.st_size != 32):
        raise ValueError('expected a private 32-byte key file')
    return str(address), path.read_bytes()


def socket_path():
    base = Path(os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}')
    directory = base / 'metalio'
    directory.mkdir(mode=0o700, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError('unsafe runtime directory')
    return directory / 'control.sock'


def encode(sample):
    values = []
    for i, name in enumerate(FIELDS):
        n = sample.get(name)
        if n is None and i >= 2:
            n = 65535
        elif type(n) is not int or not 0 <= n <= (100 if i < 4 else 65534):
            raise ValueError('invalid sample')
        values.append(n)
    return struct.pack('!B10H', 1, *values)


def collect():
    # Fixed, local, trusted collector. Device and CLI supply no arguments.
    script = Path(__file__).resolve().with_name('collect.py')
    data = subprocess.check_output(['/usr/bin/python3', '-I', str(script)], timeout=9,
                                   stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return encode(json.loads(data))


def valid_text(data):
    return 0 < len(data) <= 128 and '\x00' not in data.decode('utf-8')


def read_exact(conn, size, deadline):
    buf = bytearray()
    while len(buf) < size:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        conn.settimeout(remaining)
        block = conn.recv(size - len(buf))
        if not block:
            raise EOFError
        buf.extend(block)
    return bytes(buf)


class Service:
    def __init__(self, key, sampler=collect, *, media=None):
        from health import Health
        self.health = Health()
        self.capture = capture.Broker(media)
        self.cipher = AESGCM(key)
        self.lock = threading.Lock()
        self.sampler = sampler
        self.sources = {}
        self.releases = None
        self.cards = None
        self.sample_lock = threading.Lock()
        self.sample = None
        self.expiry = 0
        self.seen = None
        self.width = self.height = self.battery = self.charging = None
        self.inbox = collections.deque()
        self.outbox = collections.deque()
        self.actions = ActionRegistry()

    def metrics(self):
        if not self.sample_lock.acquire(blocking=False):
            return BUSY, b''
        try:
            if time.monotonic() >= self.expiry:
                try:
                    self.sample = self.sampler()
                except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
                    self.sample = None
                self.expiry = time.monotonic() + (10 if self.sample else 2)
            return (OK, self.sample) if self.sample else (UNAVAILABLE, b'')
        finally:
            self.sample_lock.release()

    def action(self, payload):
        try:
            if not payload or not 1 <= payload[0] <= 31:
                return DENIED, b''
            end = 1 + payload[0]
            slug = payload[1:end].decode('ascii')
            if not slug or not slug[0].islower() or not slug.replace('-', 'a').isalnum() or slug.lower()!=slug:
                return DENIED, b''
            if not 0 < len(payload)-end <= 96:
                return DENIED, b''
            request = json.loads(payload[end:].decode('utf-8'), object_pairs_hook=strict_object)
            if not isinstance(request, dict) or request.get('phase') not in ('prepare', 'confirm'):
                return DENIED, b''
            fields = {'phase', 'args'} if request['phase']=='prepare' else {'phase', 'nonce', 'client_token'}
            if set(request) != fields:
                return DENIED, b''
            name = 'action.' + slug
            uid = 'io.metalio.' + slug
            if request['phase'] == 'prepare':
                if not isinstance(request['args'], dict):
                    return DENIED, b''
                result = self.actions.prepare(name, request['args'], uid)
            else:
                result = self.actions.confirm(name, request.get('nonce'), request.get('client_token'), uid)
            raw = json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode()
            return (OK, raw) if len(raw) <= 128 else (UNAVAILABLE, b'')
        except ActionError as exc:
            if str(exc) in ('timeout', 'unavailable', 'busy', 'replayed'):
                return OK, json.dumps({'status': str(exc)}).encode()
            return DENIED, b''
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
            return DENIED, b''

    def enable_cards(self, store):
        store.register(self.actions)
        self.cards = store

    def device(self, request):
        version, op, level, charging, width, height, size = struct.unpack_from('!BBBBHHB', request)
        payload = request[9:9+size]
        if (version != 1 or (op > 6 and op not in (CLOCK, 10, capture.POLL)) or (level > 100 and level != 255) or charging > 1 or
                size > 128 or any(request[9+size:]) or (op not in (0,1,3,5,6,10,capture.POLL) and size)):
            return DENIED, b''
        if op == capture.POLL and not capture.valid_poll(payload):
            return DENIED, b''
        if op in (0, 1) and size and not self.health.ingest(payload):
            return DENIED, b''
        panel = None
        if op == 5:
            slug, separator, body = payload.partition(b'\0')
            source = self.sources.get(slug)
            if source is None:
                return DENIED, b''
            if separator and slug == b'cards' and self.cards is not None:
                if len(body) > 96:
                    return DENIED, b''
                try:
                    params = json.loads(body.decode('utf-8'), object_pairs_hook=strict_object)
                except (ValueError, RecursionError):
                    return DENIED, b''
                if isinstance(params, dict) and params.get('view') == 'panels':
                    if set(params) - {'view','index','page'} or any(
                            type(n) is not int or not 1 <= n <= 2147483647
                            for n in (params.get('index',1),params.get('page',1))):
                        return DENIED, b''
                    panel = (params.get('index',1),params.get('page',1))
            if separator and panel is None:
                query = getattr(source, 'query', None)
                if query is None:
                    return DENIED, b''
                try:
                    params = query.parse(slug, body)
                except ValueError:
                    return DENIED, b''
        if op == 3:
            try:
                if not valid_text(payload):
                    return DENIED, b''
            except UnicodeError:
                return DENIED, b''
        with self.lock:
            self.seen = time.monotonic()
            self.width, self.height = width, height
            self.battery = None if level == 255 else level
            self.charging = bool(charging) if level != 255 else None
            if op == 3:
                if len(self.inbox) >= QUEUE_LIMIT:
                    return BUSY, b''
                self.inbox.append(payload)
            if op == 4:
                return (OK, self.outbox.popleft()) if self.outbox else (EMPTY, b'')
        if op == capture.POLL:
            job = self.capture.poll(payload)
            return (OK if job else EMPTY), job
        if op == 10:
            return self.action(payload)
        if op == 6:
            from inbox import device
            return device(payload)
        if op == 5:
            if panel is not None:
                import sqlite3
                from sources import pack
                try:
                    return OK, pack(self.cards.panel(*panel))
                except (OSError, ValueError, sqlite3.Error):
                    return UNAVAILABLE, b''
            return query.get(params) if separator else source.get()
        if op == 1:
            return self.metrics()
        if op == 2:
            return OK, struct.pack('!I', int(time.clock_gettime(time.CLOCK_BOOTTIME)) & 0xffffffff)
        if op == CLOCK:
            # UTC epoch milliseconds, then signed minutes east of UTC. Refuse an unset NAS clock.
            ms = time.time_ns() // 1_000_000
            if not 1_735_689_600_000 <= ms < 4_102_444_800_000:  # 2025..2099 UTC
                return UNAVAILABLE, b''
            return OK, struct.pack('!Qh', ms, TAIPEI_MINUTES)
        return OK, b''

    def tcp(self, conn):
        challenge = secrets.token_bytes(16)
        conn.settimeout(2)
        conn.sendall(challenge)
        packet = read_exact(conn, 172, time.monotonic() + 3)
        nonce = packet[:12]
        request = self.cipher.decrypt(nonce, packet[12:], challenge)
        if request[1] == capture.DOWNLOAD:
            return self.capture.download(conn, self.cipher, request, challenge + nonce)
        if request[1] == capture.UPLOAD:
            return self.capture.upload(conn, self.cipher, request, challenge + nonce, read_exact)
        if request[1] in (7,8):
            from voice_wire import handle
            return handle(conn,self.cipher,request,challenge+nonce,read_exact)
        status, payload = self.device(request)
        if request[1] in (5,6):
            response = (struct.pack('!BBBH', 1, request[1], status, len(payload)) + payload).ljust(3077, b'\x00')
        else:
            response = (bytes((1, request[1], status, len(payload))) + payload).ljust(144, b'\x00')
        reply_nonce = secrets.token_bytes(12)
        conn.settimeout(2)
        try:
            conn.sendall(reply_nonce + self.cipher.encrypt(reply_nonce, response, challenge + nonce))
        except OSError:
            if request[1] == capture.POLL and payload:
                self.capture.dispatch_failed(payload)
            raise

    def command(self, cmd, peer=None):
        op = cmd.get('op')
        if op in capture.REMINDERS and cmd.get('session', 'default') == 'default':
            if op == 'motor.vibrate' and not set(cmd) - {'op','session','ms'}:
                return self.capture.request(op, 0, peer, ms=cmd.get('ms'))
            if op == 'audio.play' and not set(cmd) - {'op','session','pcm'}:
                import base64
                data = cmd.get('pcm')
                if isinstance(data, str) and len(data) <= 1280000:
                    try:
                        pcm = base64.b64decode(data, validate=True)
                    except ValueError:
                        return {'status':'denied'}
                    return self.capture.request(op, 0, peer, pcm=pcm)
            return {'status':'denied'}
        if op not in OPS or cmd.get('session', 'default') != 'default':
            return {'status': 'denied'}
        if op == 'health':
            return self.health.read()
        if op in capture.DEVICE_REQUESTS or op == 'tilt.read':
            allowed = {'op', 'session'}
            if op == 'audio.record':
                allowed.add('seconds')
            if set(cmd) - allowed:
                return {'status': 'denied'}
            if op == 'tilt.read':
                return self.capture.read_tilt()
            return self.capture.request(op, cmd.get('seconds', 5 if op == 'audio.record' else 0), peer)
        with self.lock:
            age = None if self.seen is None else int(time.monotonic() - self.seen)
            result = {'status': 'ok', 'session': 'default'}
            if op == 'session.send':
                text = cmd.get('text')
                if not isinstance(text, str) or not valid_text(text.encode()):
                    return {'status': 'denied'}
                if len(self.outbox) >= QUEUE_LIMIT:
                    return {'status': 'busy'}
                self.outbox.append(text.encode())
            elif op == 'session.recv':
                if not self.inbox:
                    return {'status': 'empty'}
                result['text'] = self.inbox.popleft().decode()
            else:
                result.update(age_s=age, online=age is not None and age < 45)
                if op == 'status':
                    result.update(inbox=len(self.inbox), outbox=len(self.outbox), **self.capture.policy())
                elif op == 'device.info':
                    result.update(width=self.width, height=self.height)
                else:
                    result.update(level=self.battery, charging=self.charging)
                if op != 'status' and (not result['online'] or (op == 'battery.read' and self.battery is None)):
                    result['status'] = 'unavailable'
            return result

    def unix(self, conn):
        _, uid, _ = struct.unpack('3i', conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid != os.getuid():
            return
        deadline = time.monotonic() + 2
        data = bytearray()
        # Do not consume the binary collector body after its header line.
        while len(data) < 1281024:
            conn.settimeout(max(.001, deadline - time.monotonic()))
            available = conn.recv(min(32768, 1281024 - len(data)), socket.MSG_PEEK)
            if not available:
                return
            line, sep, _ = available.partition(b'\n')
            data.extend(read_exact(conn, len(line) + len(sep), deadline))
            if sep:
                break
        else:
            return
        cmd = json.loads(data)
        if not isinstance(cmd, dict) or (len(data) > 1024 and cmd.get('op') != 'audio.play'):
            return
        if cmd.get('op')=='collector' and self.releases is not None:
            reply = self.releases.control(cmd,conn,read_exact)
        else:
            reply = self.command(cmd, conn)
        try:
            conn.settimeout(2)
            conn.sendall(json.dumps(reply, ensure_ascii=False).encode() + b'\n')
        except OSError:
            if cmd.get('op') in capture.DEVICE_REQUESTS:
                capture.discard(reply)
            raise


def listen(listener, handler, limit):
    slots = threading.BoundedSemaphore(limit)

    def worker(conn):
        try:
            with conn:
                handler(conn)
        except (OSError, EOFError, InvalidTag, ValueError, RecursionError):
            pass
        finally:
            slots.release()

    while True:
        conn, _ = listener.accept()
        if not slots.acquire(blocking=False):
            conn.close()
            continue
        threading.Thread(target=worker, args=(conn,), daemon=True).start()


def serve():
    os.umask(0o077)
    address, key = configuration()
    path = socket_path()
    media = capture.MediaFiles(path.parent / 'captures')
    from orientation import load_profile
    service = Service(key, media=media)
    service.capture.profile = load_profile(CONFIG)
    base = Path(__file__).resolve().parent
    sys.path.insert(0, str(base))
    from sources import registry
    from collector_releases import Releases
    from card_store import CardStore
    service.enable_cards(CardStore())
    for name in list(os.environ):
        if name.startswith('METALIO_APP_'):
            os.environ.pop(name)
    service.sources = {name.encode(): src for name, src in registry(base/'collectors').items()}
    # Only the registered smart-home reader needs these. Keep unrelated subprocesses clean.
    home = {k: os.environ.pop(k) for k in ('HASS_SERVER','HASS_TOKEN') if k in os.environ}
    if os.environ.get('METALIO_HA_LIGHTS'):
        from home_actions import configure
        service.sources[b'home-lights'] = configure(service.actions)
        os.environ.pop('METALIO_HA_TOKEN', None)  # Never pass the credential to collectors.
    if b'smart-home' in service.sources:
        reader = service.sources[b'smart-home']
        reader.env = dict(os.environ, **home)
        if reader.query:
            reader.query.env = reader.env
    service.releases = Releases(service.sources, base/'collectors', CONFIG, home)
    with socket.socket() as tcp, socket.socket(socket.AF_UNIX) as local:
        tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        tcp.bind((address, PORT))
        tcp.listen(8)
        if path.exists():
            if not stat.S_ISSOCK(path.lstat().st_mode):
                raise ValueError('unexpected socket path')
            path.unlink()
        local.bind(str(path))
        path.chmod(0o600)
        local.listen(4)
        threading.Thread(target=media.maintain, daemon=True).start()
        threading.Thread(target=listen, args=(local, service.unix, 4), daemon=True).start()
        listen(tcp, service.tcp, 8)


def local_query(cmd, timeout=4):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(timeout)
        client.connect(str(socket_path()))
        client.sendall(json.dumps(cmd, ensure_ascii=False).encode() + b'\n')
        return json.loads(client.makefile('rb').readline(2048))


def main():
    parser = argparse.ArgumentParser()
    if sys.argv[1:2] == ['cards']:
        from card_cli import main as cards_main
        return cards_main(sys.argv[2:])
    outputs = ('audio.speak', 'audio.play', 'motor.vibrate')
    parser.add_argument('op', choices=('serve', 'cards') + OPS + outputs,
                        help='use cards --help for A2UI commands')
    parser.add_argument('text', nargs='?', help='session.send message (default stdin), audio.speak text '
                        '(up to 300 characters), or audio.play file (4 MiB, 30 seconds max, - for stdin)')
    parser.add_argument('--ms', type=int, metavar='50..2000', help='motor.vibrate milliseconds (default 300)')
    parser.add_argument('--session', choices=['default'], default='default')
    parser.add_argument('--seconds', type=int, choices=range(1, 16), metavar='1..15',
                        help='audio.record duration in seconds (default 5)')
    args = parser.parse_args()
    if args.seconds is not None and args.op != 'audio.record':
        parser.error('--seconds requires audio.record')
    if args.ms is not None and (args.op != 'motor.vibrate' or not 50 <= args.ms <= 2000):
        parser.error('--ms requires motor.vibrate and a value from 50 to 2000')
    if args.op in ('audio.speak', 'audio.play'):
        if args.text is None:
            parser.error('expected text for audio.speak or file path / - for audio.play')
    elif args.op != 'session.send' and args.text is not None:
        parser.error('unexpected argument')
    if args.op == 'serve':
        serve()
        return
    cmd = {'op': args.op, 'session': args.session}
    if args.op == 'motor.vibrate':
        cmd['ms'] = args.ms if args.ms is not None else 300
    if args.op in ('audio.speak', 'audio.play'):
        import base64
        import playback
        blocked = capture.playback_block(local_query({'op': 'status'}))
        if blocked:
            print(json.dumps({'status': blocked}))
            return 1
        try:
            if args.op == 'audio.speak':
                pcm = playback.prepare(text=args.text)
            else:
                if args.text == '-':
                    data = sys.stdin.buffer.read(playback.MAX_INPUT + 1)
                else:
                    with open(args.text, 'rb') as stream:
                        data = stream.read(playback.MAX_INPUT + 1)
                pcm = playback.prepare(data=data)
        except (ValueError, OSError) as exc:
            print(json.dumps({'status': str(exc) if isinstance(exc, ValueError) else 'unreadable_audio'}))
            return 1
        cmd.update(op='audio.play', pcm=base64.b64encode(pcm).decode('ascii'))
    if args.op == 'audio.record':
        cmd['seconds'] = args.seconds if args.seconds is not None else 5
    if args.op == 'session.send':
        text = args.text if args.text is not None else sys.stdin.readline(130).rstrip('\n')
        if not valid_text(text.encode()):
            parser.error('expected 1-128 UTF-8 bytes without NUL')
        cmd['text'] = text
    long_request = args.op in capture.DEVICE_REQUESTS or args.op in outputs
    result = local_query(cmd, capture.CLIENT_TIMEOUT if long_request else 4)
    if args.op == 'camera.capture':
        capture.upright_photo(result, socket_path().parent / 'captures')
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['status'] in ('ok', 'empty') else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError):
        sys.exit('metalio: check configuration, runtime socket and service state')
