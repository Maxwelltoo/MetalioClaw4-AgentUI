"""One paired device, one short-lived capture request. Never log media or tickets."""
from dataclasses import dataclass
from orientation import estimate, measure_tilt as tilt
import os
from pathlib import Path
import re
import secrets
import select
import stat
import struct
import subprocess
import tempfile
import threading
import time
import wave

from cryptography.exceptions import InvalidTag
from voice_wire import receive, seal

POLL, UPLOAD, DOWNLOAD = 11, 12, 13
REMINDERS = {"audio.play": 4, "motor.vibrate": 5}
MAX_PCM = 30 * 32000
POLL_BODY = struct.Struct('!BBhhh')
POLICY_FLAG = 128
# kind -> (public name, automatic bit in flags, deny bit in extension)
PERMISSIONS = {1: ('camera', 1, 1), 2: ('microphone', 2, 2),
               4: ('playback', 16, 4), 5: ('vibration', 32, 8)}
JOB_BODY = struct.Struct('!8sBB')
UPLOAD_BODY = struct.Struct('!8sBBIBhhh')
MAGNETIC = struct.Struct('!hhh')
DEVICE_REQUESTS = {'camera.capture': 1, 'audio.record': 2, 'magnetic.read': 3}
RESULTS = ('ok', 'denied', 'cancelled', 'busy', 'failed', 'expired')
FRESH, QUEUE, EXECUTION = 10, 8, 45
MAGNETIC_EXECUTION = 6  # No permission dialog or media payload for a sensor snapshot.
PLAY_EXECUTION = 70  # Consent (15s), connection and download, 30s audio, final receipt.
CLIENT_TIMEOUT = QUEUE + max(EXECUTION, PLAY_EXECUTION) + 3
MAX_JPEG = 524288
MAX_FILES, TTL = 8, 600
MEDIA_NAME = re.compile(r'[0-9a-f]{32}\.(jpg|wav)')


def valid_poll(payload):
    if len(payload) == POLL_BODY.size:
        return not payload[0] & POLICY_FLAG
    if len(payload) != POLL_BODY.size + 1:
        return False
    flags, deny = payload[0], payload[-1]
    return bool(flags & POLICY_FLAG and flags & 64 and not deny & ~15 and not any(
        flags & auto and deny & bit for _, auto, bit in PERMISSIONS.values()))


def playback_block(status):
    """Skip synthesis/decoding on denial or stale data. Device still decides at use."""
    if (status.get('status') != 'ok' or not status.get('online') or not status.get('capture_online')
            or not status.get('reminders_available')):
        return 'unavailable'
    # 0.2.6 advertised reminders but no three-state policy. Keep its device prompt.
    permissions = status.get('permissions')
    if permissions is not None:
        if permissions.get('playback') == 'deny':
            return 'denied'
        if permissions.get('playback') not in ('ask', 'allow'):
            return 'unavailable'
    return None


def photo_rotation(sample):
    """Clockwise pixel rotation. Screen right is +X, top is +Y."""
    if not isinstance(sample, dict) or sample.get('tilt_quality') not in ('consistent', 'single_sample', 'changed'):
        return None
    axes = sample.get('corrected_mg', [sample.get(k) for k in ('x_mg', 'y_mg', 'z_mg')])
    if not isinstance(axes, (tuple, list)) or len(axes) != 3 or not all(
            isinstance(v, (int, float)) and -1100 <= v <= 1100 for v in axes):
        return None
    x, y, _ = axes
    # Near flat or within a few degrees of the diagonal, keep the original.
    if max(abs(x), abs(y)) < 400 or abs(abs(x) - abs(y)) < 100:
        return None
    if abs(y) > abs(x):
        return 0 if y > 0 else 180
    return 270 if x > 0 else 90


def read_photo(path, directory):
    path = Path(path)
    if (path.parent != directory.absolute() or path.suffix != '.jpg'
            or not MEDIA_NAME.fullmatch(path.name)):
        raise ValueError('unexpected media path')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077
                or info.st_nlink != 1 or not 5 <= info.st_size <= MAX_JPEG):
            raise ValueError('unsafe media file')
        data = stream.read(MAX_JPEG + 1)
        if len(data) != info.st_size:
            raise ValueError('changed media file')
        return data


def upright_photo(reply, directory):
    """Finalize a fresh camera result once before exposing its path or bytes."""
    if reply.get('status') != 'ok' or 'rotation_applied_deg' in reply:
        return
    angle = photo_rotation(reply.get('tilt'))
    reply['rotation_applied_deg'] = 0
    if angle is None:
        reply['rotation_status'] = 'uncertain'
        return
    if not angle:
        reply['rotation_status'] = 'upright'
        return
    filters = {90: 'transpose=clock', 180: 'hflip,vflip', 270: 'transpose=cclock'}
    reply['rotation_status'] = 'fallback'
    try:
        path = Path(reply['path'])
        data = read_photo(path, directory)
        result = subprocess.run([
            '/usr/bin/ffmpeg', '-v', 'error', '-nostdin', '-threads', '1', '-filter_threads', '1',
            '-max_pixels', '921600', '-f', 'mjpeg', '-noautorotate', '-i', 'pipe:0',
            '-frames:v', '1', '-vf', filters[angle], '-threads', '1', '-q:v', '2',
            '-f', 'mjpeg', 'pipe:1'], input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=3, check=True, env={'LC_ALL': 'C'})
        jpeg = result.stdout
        if not (5 <= len(jpeg) <= MAX_JPEG and jpeg.startswith(b'\xff\xd8\xff') and jpeg.endswith(b'\xff\xd9')):
            return
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as tmp:
            try:
                tmp.write(jpeg)
                tmp.close()
                os.replace(tmp.name, path)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        reply.update(bytes=len(jpeg), rotation_applied_deg=angle, rotation_status='rotated')
    except (KeyError, OSError, ValueError, subprocess.SubprocessError):
        pass  # Keep the camera JPEG if transformation is unavailable.


def magnetic(raw):
    x, y, z = MAGNETIC.unpack(raw)
    return dict(frame='sensor', calibrated=False, x_uT=x/10, y_uT=y/10, z_uT=z/10, heading_deg=None)


class MediaFiles:
    def __init__(self, directory):
        self.directory = Path(directory).absolute()
        self.lock = threading.Lock()

    def _prune(self, limit):
        info = self.directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise PermissionError('unsafe media directory')
        files = []
        for path in self.directory.iterdir():
            if MEDIA_NAME.fullmatch(path.name):
                st = path.lstat()
                if stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid():
                    files.append((st.st_mtime, path))
        cutoff = time.time() - TTL
        for index, (mtime, path) in enumerate(sorted(files, reverse=True)):
            if mtime <= cutoff or index >= limit:
                path.unlink(missing_ok=True)

    def cleanup(self):
        with self.lock:
            if self.directory.exists():
                self._prune(MAX_FILES)

    def maintain(self):
        while True:
            try:
                self.cleanup()
            except OSError:
                pass  # A bad media directory must not stop other device requests.
            time.sleep(30)

    def save(self, kind, data):
        jpeg = kind == 1
        if jpeg and not (data.startswith(b'\xff\xd8\xff') and data.endswith(b'\xff\xd9')):
            raise ValueError('bad JPEG markers')
        with self.lock:
            self.directory.mkdir(mode=0o700, exist_ok=True)
            self._prune(MAX_FILES - 1)
            path = self.directory / (secrets.token_hex(16) + ('.jpg' if jpeg else '.wav'))
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            try:
                with os.fdopen(fd, 'wb') as stream:
                    if jpeg:
                        stream.write(data)
                    else:
                        with wave.open(stream, 'wb') as output:
                            output.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
                            output.writeframes(data)
                return {'path': str(path), 'bytes': path.stat().st_size,
                        'mime': 'image/jpeg' if jpeg else 'audio/wav',
                        'expires_at': int(time.time()) + TTL}
            except BaseException:
                path.unlink(missing_ok=True)
                raise


def discard(result):
    if result and 'path' in result:
        Path(result['path']).unlink(missing_ok=True)


@dataclass
class Job:
    ticket: bytes
    kind: int
    seconds: int
    session: int
    deadline: float
    peer: object
    state: str = 'queued'
    result: dict | None = None
    pcm: bytes = b''
    amount: int = 0

    def disconnected(self):
        # The local protocol permits exactly one input line. EOF or extra bytes cancel it.
        return self.peer is not None and bool(select.select([self.peer], [], [], 0)[0])


class Broker:
    def __init__(self, files=None, profile=None):
        self.files = files
        self.profile = profile
        self.cv = threading.Condition()
        self.job = None
        self.last_poll = None
        self.session = None
        self.flags = self.deny = 0
        self.tilt = None

    def _fresh(self, now):
        return self.last_poll is not None and now - self.last_poll <= FRESH

    def read_tilt(self):
        with self.cv:
            now = time.monotonic()
            age = None if self.last_poll is None else int(now - self.last_poll)
            if not self._fresh(now) or self.tilt is None:
                return dict(status='unavailable', online=self._fresh(now), age_s=age)
            return dict(status='ok', online=True, age_s=age, **self.tilt)

    def _denied(self, kind):
        return kind in PERMISSIONS and bool(self.deny & PERMISSIONS[kind][2])

    def policy(self):
        with self.cv:
            if not self._fresh(time.monotonic()):
                return dict(capture_online=False, permissions=None)
            result = dict(capture_online=True, permissions=None, camera_auto=bool(self.flags & 1),
                          audio_auto=bool(self.flags & 2), magnetic_available=bool(self.flags & 8))
            if self.flags & POLICY_FLAG:
                result['permissions'] = {
                    name: 'deny' if self.deny & bit else 'allow' if self.flags & auto else 'ask'
                    for name, auto, bit in PERMISSIONS.values()}
            if self.flags & 64:
                result.update(reminders_available=True, playback_auto=bool(self.flags & 16),
                              vibration_auto=bool(self.flags & 32))
            return result

    def _finish(self, job, status, **fields):
        job.result = dict(status=status, **fields)
        self.job = None
        self.cv.notify_all()

    def request(self, op, seconds, peer, *, pcm=b'', ms=0):
        kind = REMINDERS.get(op) or DEVICE_REQUESTS[op]
        if kind == 4:
            if not isinstance(pcm, bytes) or not 2 <= len(pcm) <= MAX_PCM or len(pcm) % 2:
                return {'status': 'denied'}
            seconds = (len(pcm) + 31999) // 32000
        elif kind == 5:
            if type(ms) is not int or not 50 <= ms <= 2000:
                return {'status': 'denied'}
            seconds = 0
        elif type(seconds) is not int or not (1 <= seconds <= 15 if kind == 2 else seconds == 0):
            return {'status': 'denied'}
        with self.cv:
            now = time.monotonic()
            if self._fresh(now) and self._denied(kind):
                return {'status': 'denied'}
            if self.job is not None:
                return {'status': 'busy'}
            supported = bool(self.flags & 8) if kind == 3 else self.files is not None
            if kind in (4, 5):
                supported = bool(self.flags & 64)
            if not self._fresh(now) or not supported:
                return {'status': 'unavailable'}
            self.job = job = Job(secrets.token_bytes(8), kind, seconds, self.session, now + QUEUE, peer,
                                 pcm=pcm, amount=len(pcm) if kind == 4 else ms)
            self.cv.notify_all()
            try:
                while job.result is None:
                    left = job.deadline - time.monotonic()
                    if left <= 0:
                        self._finish(job, 'expired')
                    elif job.disconnected():
                        self._finish(job, 'cancelled')
                    else:
                        self.cv.wait(min(left, .2))
                return job.result
            finally:
                if self.job is job:
                    self._finish(job, 'cancelled')

    def poll(self, payload):
        if not valid_poll(payload):
            raise ValueError('invalid poll')
        flags, session, x, y, z = POLL_BODY.unpack_from(payload)
        with self.cv:
            now = time.monotonic()
            prior = self.tilt if self.session == session and self._fresh(now) else None
            self.last_poll = now
            self.session, self.flags = session, flags
            self.deny = payload[-1] if flags & POLICY_FLAG else 0
            self.tilt = tilt(x, y, z, self.profile, prior) if flags & 4 else None
            job = self.job
            if job is not None and self._denied(job.kind):
                self._finish(job, 'denied')
            elif job is not None and job.state == 'queued':
                if (job.session != session or (job.kind == 3 and not flags & 8)
                        or (job.kind in (4, 5) and not flags & 64)):
                    self._finish(job, 'unavailable')
                elif now >= job.deadline:
                    self._finish(job, 'expired')
                elif job.disconnected():
                    self._finish(job, 'cancelled')
                else:
                    duration = {3: MAGNETIC_EXECUTION, 4: PLAY_EXECUTION}.get(job.kind, EXECUTION)
                    job.state, job.deadline = 'sent', now + duration
                    body = JOB_BODY.pack(job.ticket, job.kind, job.seconds)
                    return body + struct.pack('!I', job.amount) if job.kind in (4, 5) else body
            return b''

    def dispatch_failed(self, payload):
        with self.cv:
            job = self.job
            if job is not None and job.state == 'sent' and job.ticket == payload[:8]:
                self._finish(job, 'unavailable')

    def download(self, conn, cipher, request, aad):
        # A second authenticated request after local consent prevents stale
        # reminders from starting when the requesting client has gone away.
        if (request[:9] != bytes([1, DOWNLOAD, 255, 0, 0, 0, 0, 0, 8]) or any(request[17:])):
            return
        with self.cv:
            job = self.job
            if (not job or job.kind not in (4, 5) or job.state != 'sent' or job.ticket != request[9:17]
                    or time.monotonic() >= job.deadline or job.disconnected()):
                return
            job.state = 'playing'
        conn.settimeout(2)
        conn.sendall(seal(cipher, aad + b'R', 0, struct.pack('!I', job.amount)))
        for at in range(0, len(job.pcm), 4096):
            with self.cv:
                if self.job is not job or time.monotonic() >= job.deadline or job.disconnected():
                    return
            conn.sendall(seal(cipher, aad + b'R', 1 + at // 4096, job.pcm[at:at+4096]))

    def _report(self, conn, cipher, request, aad, read):
        size_header = request[8]
        ticket, kind, result, size, valid, x, y, z = UPLOAD_BODY.unpack_from(request, 9)
        with self.cv:
            job = self.job
            if job is None or job.state not in ('sent', 'playing') or ticket != job.ticket:
                return False
            if (kind != job.kind or request[0] != 1 or any(request[9 + size_header:])
                    or size_header not in (UPLOAD_BODY.size, UPLOAD_BODY.size + MAGNETIC.size)
                    or (request[2] > 100 and request[2] != 255) or request[3] > 1):
                self._finish(job, 'failed')
                return False
            if time.monotonic() >= job.deadline or job.disconnected():
                self._finish(job, 'expired')
                return False
            extra = request[9 + UPLOAD_BODY.size:9 + size_header]
            if kind in (4, 5):
                if (valid or x or y or z or extra or size or result >= len(RESULTS)
                        or (not result and job.state != 'playing')):
                    self._finish(job, 'failed')
                    return False
                fields = {} if result else {'duration_ms': (job.amount+31)//32 if kind == 4 else job.amount}
                self._finish(job, RESULTS[result], **fields)
                return True
            if result:
                size_ok = not extra and size == 0
            elif kind == 1:
                size_ok = 5 <= size <= MAX_JPEG
            elif kind == 2:
                size_ok = not extra and size == job.seconds * 32000
            else:
                size_ok = bool(extra) and size == 0
            if valid > 1 or result >= len(RESULTS) or not size_ok:
                self._finish(job, 'failed')
                return False
            if result:
                self._finish(job, RESULTS[result])
                return True
            prior = self.tilt if self.session == job.session and self._fresh(time.monotonic()) else None
            sensors = dict(tilt=tilt(x, y, z, self.profile, prior) if valid else None,
                           magnetic=magnetic(extra) if extra else None)
            if kind in (1, 3):
                sensors['orientation'] = estimate(sensors['tilt'], sensors['magnetic'], self.profile)
            if kind == 3:
                self._finish(job, 'ok', **sensors)
                return True
            job.state = 'receiving'
        # Never hold the broker or main service lock while reading or writing files.
        saved = None
        try:
            def bounded_read(sock, count, deadline):
                return read(sock, count, min(deadline, job.deadline))
            data = receive(conn, cipher, aad + b'U', size, bounded_read)
            saved = self.files.save(kind, data)
            with self.cv:
                if self.job is not job or time.monotonic() >= job.deadline or job.disconnected():
                    return False
                if kind == 2:
                    saved['seconds'] = job.seconds
                self._finish(job, 'ok', **sensors, **saved)
                saved = None  # The requesting client owns this result now.
                return True
        except (OSError, EOFError, InvalidTag, ValueError, wave.Error):
            return False
        finally:
            with self.cv:
                if self.job is job:
                    self._finish(job, 'failed')
            discard(saved)

    def upload(self, conn, cipher, request, aad, read):
        accepted = self._report(conn, cipher, request, aad, read)
        conn.settimeout(2)
        conn.sendall(seal(cipher, aad + b'R', 0, struct.pack('!I', accepted)))
