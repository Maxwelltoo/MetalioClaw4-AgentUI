"""Read-only op5 queries over one bounded, projected snapshot per collector."""
from collections import OrderedDict
from datetime import date
import json
import os
import secrets
import selectors
import signal
import subprocess
import threading
import time

from actions import strict_object
from sources import KEY, pack, schema_validator

MAX_BYTES = 128 * 1024
MAX_ROWS = 1024
MAX_CURSORS = 64
TIMEOUT = 12
RESERVED = {'view', 'cursor', 'limit'}
STALE = (0, pack({'error': 'stale_cursor'}))


def _text(value):
    return isinstance(value, str) and value.isprintable() and 1 <= len(value.encode('utf-8')) <= 32


def _run(script, env=None, *, max_bytes=MAX_BYTES):
    # No client input reaches the command, the script path, stdin or the environment.
    deadline = time.monotonic() + TIMEOUT
    with subprocess.Popen(['/usr/bin/python3', '-I', '-B', str(script)], start_new_session=True, env=env,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as proc:
        try:
            data = bytearray()
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise TimeoutError
                    chunk = os.read(proc.stdout.fileno(), min(8192, max_bytes + 1 - len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
                    if len(data) > max_bytes:
                        raise ValueError('snapshot size')
            if proc.wait(timeout=max(0, deadline-time.monotonic())):
                raise ValueError('snapshot unavailable')
        finally:
            if proc.returncode is None:
                # A collector may have started its own CLI, still holding the pipe.
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
    return json.loads(data.decode('utf-8'), object_pairs_hook=strict_object)


class Query:
    def __init__(self, directory, views, ttl):
        # Collector already validated directory.name against sources.NAME.
        self.env = None
        self.slug = directory.name.encode('ascii')
        self.script = directory / 'query.py'
        schema_path = directory / 'query.schema.json'
        if not isinstance(views, dict) or not views or any(
                p.is_symlink() or not p.is_file() for p in (self.script, schema_path)):
            raise ValueError('query configuration')
        schema = json.loads(schema_path.read_bytes(), object_pairs_hook=strict_object)
        self.validator = schema_validator(schema)
        self.views = {}
        self.fields = {}
        if not isinstance(schema, dict) or set(schema.get('properties', {})) != views.keys():
            raise ValueError('query schema views')
        for view, filters in views.items():
            spec = schema['properties'][view]
            row = spec.get('items') if isinstance(spec, dict) else None
            if (not _text(view) or not isinstance(row, dict) or spec.get('type') != 'array'
                    or row.get('type') != 'object' or row.get('additionalProperties') is not False
                    or not row.get('properties') or not all(KEY.fullmatch(k) for k in row['properties'])):
                raise ValueError('query projection')
            self.fields[view] = set(row['properties'])
            if (not isinstance(filters, list) or not all(isinstance(k, str) for k in filters)
                    or len(set(filters)) != len(filters) or set(filters) & RESERVED
                    or not set(filters) <= self.fields[view]):
                raise ValueError('query filters')
            self.views[view] = set(filters)
        self.lock = threading.Lock()
        self.ttl = ttl
        self.expiry = 0
        self.day = None
        self.snapshot = None
        self.cursors = OrderedDict()

    def parse(self, slug, body):
        if slug != self.slug or not 1 <= len(body) <= 96:
            raise ValueError('query source or size')
        obj = json.loads(body.decode('utf-8'), object_pairs_hook=strict_object)
        if not isinstance(obj, dict) or not 1 <= len(obj) <= 8 or not _text(obj.get('view')):
            raise ValueError('query object')
        if 'cursor' in obj:
            if set(obj) != {'view', 'cursor'}:
                raise ValueError('continuation fields')
            return obj
        allowed = self.views.get(obj['view'])
        limit = obj.get('limit', 8)
        if allowed is None or type(limit) is not int or not 1 <= limit <= 24:
            raise ValueError('view or limit')
        for key, value in obj.items():
            if key in RESERVED:
                continue
            if key not in allowed or not (_text(value) or type(value) is bool or
                                          (type(value) is int and -2**31 <= value < 2**31)):
                raise ValueError('query filter')
        return obj

    def _load(self):
        data = _run(self.script, self.env)
        if not isinstance(data, dict) or data.keys() != self.views.keys():
            raise ValueError('snapshot views')
        count = 0
        for view, rows in data.items():
            if not isinstance(rows, list):
                raise ValueError('snapshot list')
            count += len(rows)
            if count > MAX_ROWS or any(not isinstance(row, dict) or
                                       not row.keys() <= self.fields[view] for row in rows):
                raise ValueError('snapshot rows')
        if not self.validator.is_valid(data):
            raise ValueError('snapshot schema')
        return data

    def get(self, params):
        if not self.lock.acquire(blocking=False):
            return 4, b''
        try:
            view = params['view']
            if time.monotonic() >= self.expiry or self.day != date.today():
                self.snapshot = None
                self.cursors.clear()
                if 'cursor' in params:
                    return STALE
                self.day = date.today()
                try:
                    self.snapshot = self._load()
                    self.revision = secrets.token_hex(8)
                except (OSError, ValueError, TypeError, RecursionError, subprocess.SubprocessError):
                    self.expiry = time.monotonic() + 5
                    return 1, b''
                self.expiry = time.monotonic() + self.ttl
            if 'cursor' in params:
                token = params['cursor']
                state = self.cursors.get(token) if isinstance(token, str) else None
                if not state or state[0] != view:
                    return STALE
                self.cursors.move_to_end(token)
                _, filters, limit, start = state
            else:
                filters = tuple(sorted((k, type(v), v) for k, v in params.items() if k not in RESERVED))
                limit, start = params.get('limit', 8), 0
            if self.snapshot is None:
                return 1, b''
            rows = [row for row in self.snapshot[view] if all(
                type(row.get(k)) is kind and row[k] == v for k, kind, v in filters)]
            return self._page(rows, view, filters, limit, start)
        finally:
            self.lock.release()

    def _page(self, rows, view, filters, limit, start):
        # Count the envelope and the actual cursor in both node and byte budgets.
        page = {'total': len(rows), 'revision': self.revision}
        if not rows:
            return 0, pack(dict(page, items=[]))
        for end in range(min(start + limit, len(rows)), start, -1):
            page['items'] = rows[start:end]
            if end < len(rows):
                state = (view, filters, limit, end)
                token = next((t for t, s in self.cursors.items() if s == state), None)
                page['cursor'] = token or secrets.token_hex(8)
            try:
                raw = pack(page)
            except (ValueError, TypeError, RecursionError):
                continue
            if 'cursor' in page:
                self.cursors[page['cursor']] = state
                self.cursors.move_to_end(page['cursor'])
                if len(self.cursors) > MAX_CURSORS:
                    self.cursors.popitem(last=False)
            return 0, raw
        # Even one row cannot fit. Never advance over the offending row.
        return 1, b''
