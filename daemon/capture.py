"""One paired device, one short-lived capture request. Never log media or tickets."""
from dataclasses import dataclass
import math
import os
from pathlib import Path
import re
import secrets
import select
import stat
import struct
import threading
import time
import wave

from cryptography.exceptions import InvalidTag
from voice_wire import receive, seal

POLL, UPLOAD = 11, 12
POLL_BODY = struct.Struct('!BBhhh')
JOB_BODY = struct.Struct('!8sBB')
UPLOAD_BODY = struct.Struct('!8sBBIBhhh')
MAGNETIC = struct.Struct('!hhh')
DEVICE_REQUESTS = {'camera.capture': 1, 'audio.record': 2, 'magnetic.read': 3}
RESULTS = ('ok', 'denied', 'cancelled', 'busy', 'failed', 'expired')
FRESH, QUEUE, EXECUTION = 10, 8, 45
MAGNETIC_EXECUTION = 6  # No permission dialog or media payload for a sensor snapshot.
CLIENT_TIMEOUT = QUEUE + EXECUTION + 3
MAX_JPEG = 524288
MAX_FILES, TTL = 8, 600
MEDIA_NAME = re.compile(r'[0-9a-f]{32}\.(jpg|wav)')


def tilt(x, y, z):
    """Static gravity estimate in sensor coordinates. Yaw is unobservable."""
    if not 700 <= math.hypot(x, y, z) <= 1300:
        return None
    return dict(frame='sensor', x_mg=x, y_mg=y, z_mg=z,
                pitch_deg=round(math.degrees(math.atan2(-x, math.hypot(y, z))), 1),
                roll_deg=round(math.degrees(math.atan2(y, z)), 1) if y or z else None,
                yaw_deg=None)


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

    def disconnected(self):
        # The local protocol permits exactly one input line. EOF or extra bytes cancel it.
        return self.peer is not None and bool(select.select([self.peer], [], [], 0)[0])


class Broker:
    def __init__(self, files=None):
        self.files = files
        self.cv = threading.Condition()
        self.job = None
        self.last_poll = None
        self.session = None
        self.flags = 0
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

    def policy(self):
        with self.cv:
            if not self._fresh(time.monotonic()):
                return dict(capture_online=False)
            return dict(capture_online=True, camera_auto=bool(self.flags & 1),
                        audio_auto=bool(self.flags & 2), magnetic_available=bool(self.flags & 8))

    def _finish(self, job, status, **fields):
        job.result = dict(status=status, **fields)
        self.job = None
        self.cv.notify_all()

    def request(self, op, seconds, peer):
        kind = DEVICE_REQUESTS[op]
        if type(seconds) is not int or not (1 <= seconds <= 15 if kind == 2 else seconds == 0):
            return {'status': 'denied'}
        with self.cv:
            now = time.monotonic()
            if self.job is not None:
                return {'status': 'busy'}
            supported = bool(self.flags & 8) if kind == 3 else self.files is not None
            if not self._fresh(now) or not supported:
                return {'status': 'unavailable'}
            self.job = job = Job(secrets.token_bytes(8), kind, seconds, self.session, now + QUEUE, peer)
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
        flags, session, x, y, z = POLL_BODY.unpack(payload)
        with self.cv:
            self.last_poll = now = time.monotonic()
            self.session, self.flags = session, flags
            self.tilt = tilt(x, y, z) if flags & 4 else None
            job = self.job
            if job is not None and job.state == 'queued':
                if job.session != session or (job.kind == 3 and not flags & 8):
                    self._finish(job, 'unavailable')
                elif now >= job.deadline:
                    self._finish(job, 'expired')
                elif job.disconnected():
                    self._finish(job, 'cancelled')
                else:
                    duration = MAGNETIC_EXECUTION if job.kind == 3 else EXECUTION
                    job.state, job.deadline = 'sent', now + duration
                    return JOB_BODY.pack(job.ticket, job.kind, job.seconds)
            return b''

    def dispatch_failed(self, payload):
        with self.cv:
            job = self.job
            if job is not None and job.state == 'sent' and job.ticket == payload[:8]:
                self._finish(job, 'unavailable')

    def _report(self, conn, cipher, request, aad, read):
        size_header = request[8]
        ticket, kind, result, size, valid, x, y, z = UPLOAD_BODY.unpack_from(request, 9)
        with self.cv:
            job = self.job
            if job is None or job.state != 'sent' or ticket != job.ticket:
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
            sensors = dict(tilt=tilt(x, y, z) if valid else None,
                           magnetic=magnetic(extra) if extra else None)
            if sensors['tilt'] and sensors['magnetic']:
                from orientation import estimate
                sensors['orientation'] = estimate(sensors['tilt'], sensors['magnetic'])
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
