"""Only admin-installed collectors. No paths or subprocess arguments from the wire."""
import json
import math
from datetime import date
from pathlib import Path
import re
import subprocess
import threading
import time

try:
    from jsonschema import Draft202012Validator
except ModuleNotFoundError as exc:
    if exc.name != 'jsonschema':
        raise
    # systemd starts Python -I. Use the service owner's installed package
    # without processing .pth files, shell configuration or PYTHONPATH.
    import sys, site
    sys.path.append(site.getusersitepackages())
    from jsonschema import Draft202012Validator

NAME = re.compile(r'[a-z][a-z0-9-]{0,30}')
KEY = re.compile(r'[a-zA-Z_][a-zA-Z0-9_]{0,47}')


def pack(value):
    if not isinstance(value, dict) or 'simulated' in value:
        raise ValueError('root')
    count = 0
    def check(node, depth):
        nonlocal count
        count += 1
        if depth > 6 or count > 160:
            raise ValueError('depth or nodes')
        if isinstance(node, dict):
            for key, child in node.items():
                if not KEY.fullmatch(key):
                    raise ValueError('key')
                check(child, depth+1)
        elif isinstance(node, list) and len(node) <= 32:
            for child in node:
                check(child, depth+1)
        elif isinstance(node, str) and len(node.encode()) <= 512 and '\0' not in node:
            pass
        elif type(node) is bool or type(node) is int and -2**31 <= node < 2**31:
            pass
        elif type(node) is float and math.isfinite(node) and abs(node) <= 1e12:
            pass
        else:
            raise ValueError('unsupported value')
    check(value, 1)
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()
    if len(raw) > 3072:
        raise ValueError('payload too large')
    return raw


def schema_validator(schema):
    def local(node):
        if isinstance(node, dict):
            for field, child in node.items():
                if field in ('$ref', '$dynamicRef', '$recursiveRef') and not str(child).startswith('#/'):
                    raise ValueError('external schema reference')
                local(child)
        elif isinstance(node, list):
            for child in node:
                local(child)
    local(schema)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


class Collector:
    def __init__(self, directory):
        self.directory = directory
        self.env = None
        self.lock = threading.Lock()
        self.expiry, self.cache, self.day = 0, None, None
        manifest = json.loads((directory/'manifest.json').read_bytes())
        name = directory.name
        self.ttl = manifest['collector']['ttl_s']
        if (not NAME.fullmatch(name) or type(self.ttl) is not int or not 15 <= self.ttl <= 3600 or
                'data.'+name not in manifest['capabilities'] or manifest['id'] != 'io.metalio.'+name):
            raise ValueError('manifest')
        schema = json.loads((directory/'schema.json').read_bytes())
        self.validator = schema_validator(schema)
        self.query = None
        if 'query' in manifest['collector']:
            from queries import Query
            self.query = Query(directory, manifest['collector']['query'], self.ttl)

    def run(self):
        r = subprocess.run(['/usr/bin/python3','-I',str(self.directory/'collect.py')], timeout=12, env=self.env,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
        if len(r.stdout)>3073:
            raise ValueError('oversize')
        value = json.loads(r.stdout)
        raw = pack(value)
        if not self.validator.is_valid(value):
            raise ValueError('schema')
        return raw

    def get(self):
        if not self.lock.acquire(blocking=False):
            return 4, b''
        try:
            if time.monotonic() >= self.expiry or self.day != date.today():
                self.day = date.today()
                try:
                    self.cache = self.run()
                except (OSError, ValueError, TypeError, RecursionError, subprocess.SubprocessError):
                    self.cache = None
                self.expiry = time.monotonic() + (self.ttl if self.cache else 5)
            return (0, self.cache) if self.cache else (1, b'')
        finally:
            self.lock.release()


def registry(root):
    return {folder.name: Collector(folder) for folder in root.iterdir()
            if NAME.fullmatch(folder.name) and folder.is_dir() and not folder.is_symlink()} if root.is_dir() else {}
