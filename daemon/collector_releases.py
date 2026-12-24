"""Local administrator actions. Never reachable through a device opcode."""
from contextlib import contextmanager
import fcntl
import hashlib
import os
from pathlib import Path
import re
import stat
import tempfile
import time

from app_deploy import ACTIONS, MAX_FILE, MAX_PACKAGE, encoded, files_for, load, read_file, valid_slug, package
from sources import Collector, pack

STORE = Path.home()/'.local/share/metalio/collectors'
BASE = 'builtin'


def private_dir(path, create=False):
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode & 0o077:
        raise ValueError('unsafe directory')
    return path


def app_env(config, slug, keys, home):
    # Never populate the daemon's global environment with per-application values.
    env = {k:v for k,v in os.environ.items() if not k.startswith('METALIO_APP_') and
           k not in ('HASS_TOKEN','HASS_SERVER','METALIO_HA_TOKEN')}
    if slug=='smart-home':
        env.update(home)
    if keys:
        folder = private_dir(private_dir(config)/'apps')
        values = load(read_file(folder/(slug+'.json'), 16384, private=True))
        if not isinstance(values,dict) or set(values)!=set(keys):
            raise ValueError('configuration mismatch')
        for key,value in values.items():
            if not isinstance(value,str) or not 1<=len(value.encode())<=4096 or '\0' in value:
                raise ValueError('invalid configuration')
            env['METALIO_APP_'+key] = value
    return env


def preflight(source):
    # Execute both scripts under the daemon's normal service limits. Validate every
    # row with its envelope so a broken later page cannot pass the initial check.
    from queries import _run
    value = _run(source.directory/'collect.py', source.env, max_bytes=3073)
    pack(value)
    if not source.validator.is_valid(value):
        raise ValueError('invalid overview')
    if source.query:
        for rows in source.query._load().values():
            for i,row in enumerate(rows):
                page = dict(items=[row],total=len(rows),revision='0'*16)
                if i+1<len(rows):
                    page['cursor']='0'*16
                pack(page)


def release_id(value):
    return isinstance(value,str) and (value==BASE or re.fullmatch('[0-9a-f]{64}',value))


@contextmanager
def writer(config):
    # Also taken by the full-service updater, outside its replaceable directory.
    fd = os.open(config, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


class Releases:
    def __init__(self, sources, bundled, config, home, store=STORE):
        self.sources = sources
        self.bundled = bundled
        self.config = config
        self.home = home
        self.store = store
        self.invalid = set()
        # Only override matching data sources. A bad release must not bring down
        # unrelated collectors, metrics, voice or session handling at startup.
        try:
            entries = list(private_dir(store).iterdir())
        except (OSError, ValueError):
            # Missing or unusable release storage must not break the base service.
            entries = []
        for entry in entries:
            slug = entry.name
            if not valid_slug(slug):
                continue
            try:
                current,_ = self.state(slug)
                if current!=BASE:
                    self.sources[slug.encode()] = self.build(slug,current)
            except Exception:
                self.sources.pop(slug.encode(),None)
                self.invalid.add(slug)

    def state(self, slug):
        if not self.store.exists():
            return BASE,None
        folder = private_dir(self.store)/slug
        if not folder.exists():
            return BASE,None
        path = private_dir(folder)/'active.json'
        if not path.exists():
            return BASE,None
        state = load(read_file(path,256,private=True))
        if not isinstance(state, list) or len(state)!=2:
            raise ValueError('invalid state')
        current, previous = state
        if not release_id(current) or (previous is not None and not release_id(previous)):
            raise ValueError('invalid release')
        return current,previous

    def build(self, slug, revision):
        if revision==BASE:
            directory = self.bundled/slug
            if not directory.exists():
                return None
        else:
            folder = private_dir(private_dir(private_dir(self.store)/slug)/revision)
            directory = private_dir(folder/slug)
            if hashlib.sha256(package(directory)).hexdigest()!=revision:
                raise ValueError('release changed')
        meta = load(read_file(directory/'manifest.json'))
        names = files_for(slug,meta)
        if directory.is_symlink() or any((directory/name).is_symlink() for name in names):
            raise ValueError('unsafe collector')
        source = Collector(directory)
        source.env = app_env(self.config,slug,meta['collector'].get('config',[]),self.home)
        if source.query:
            source.query.env = source.env
        return source

    def stage(self, slug, body):
        files = load(body)
        if not isinstance(files,dict) or set(files)!=files_for(slug,load(files['manifest.json'].encode())):
            raise ValueError('unexpected files')
        revision = hashlib.sha256(body).hexdigest()
        root = private_dir(private_dir(self.store,True)/slug,True)
        if not (root/revision).exists():
            with tempfile.TemporaryDirectory(dir=root) as temp:
                dest = private_dir(Path(temp)/'release'/slug,True)
                dest.parent.chmod(0o700)
                for name,text in files.items():
                    data = text.encode()
                    if not 1<=len(data)<=MAX_FILE:
                        raise ValueError('invalid file size')
                    if name.endswith('.json'):
                        load(data)
                    with (dest/name).open('xb') as f:
                        f.write(data)
                        f.flush()
                        os.fsync(f.fileno())
                if package(dest)!=body:
                    raise ValueError('noncanonical package')
                dest.parent.rename(root/revision)
        return revision

    def publish(self, slug, current, previous, source):
        root = private_dir(private_dir(self.store,True)/slug,True)
        with tempfile.TemporaryDirectory(dir=root,ignore_cleanup_errors=True) as temp:
            path = Path(temp)/'active.json'
            with path.open('xb') as f:
                f.write(encoded([current,previous]))
                f.flush()
                os.fchmod(f.fileno(),0o600)
                os.fsync(f.fileno())
            os.replace(path,root/'active.json')
        # Device requests hold their own reference. No in-flight reader will see
        # mixed code, schema or credentials and no other source loses its cache.
        if source is None:
            self.sources.pop(slug.encode(),None)
        else:
            self.sources[slug.encode()] = source
        self.invalid.discard(slug)

    def apply(self, action, slug, body):
        with writer(self.config):
            if action=='remove':
                # A damaged pointer can always be reset to the trusted baseline.
                current, previous = BASE, None
            else:
                current, previous = self.state(slug)
            if action=='status':
                if slug in self.invalid:
                    return {'status':'unavailable'}
            else:
                if action in ('install','update'):
                    if action=='update' and slug.encode() not in self.sources:
                        return {'status':'missing'}
                    revision = self.stage(slug,body)
                    if revision!=current:
                        current, previous = revision, current
                elif action=='rollback':
                    if previous is None:
                        return {'status':'no_previous'}
                    current, previous = previous, current
                source = self.build(slug,current)
                if source is None and action=='reload':
                    return {'status':'missing'}
                if source is not None:
                    preflight(source)
                self.publish(slug,current,previous,source)
            active = current if slug.encode() in self.sources else 'absent'
            return dict(status='ok',slug=slug,active=active,previous=previous)

    def control(self, cmd, conn, read_exact):
        action, slug, size = cmd.get('action'),cmd.get('slug'),cmd.get('size')
        if (set(cmd)!={'op','action','slug','size'} or not valid_slug(slug) or action not in ACTIONS or
                type(size) is not int or not 0<=size<=MAX_PACKAGE or bool(size)!=(action in ('install','update'))):
            return {'status':'denied'}
        try:
            body = read_exact(conn,size,time.monotonic()+3)
            return self.apply(action,slug,body)
        except BlockingIOError:
            return {'status':'busy'}
        except Exception:
            # Installer diagnostics never include private config, output, or tracebacks.
            return {'status':'unavailable'}
