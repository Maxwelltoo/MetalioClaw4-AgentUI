"""Publish one trusted, read-only NAS collector via the service owner's Unix socket."""
import argparse
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import sys

if sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from actions import strict_object

MAX_FILE = 128 * 1024
MAX_PACKAGE = 512 * 1024
ACTIONS = ('install', 'update', 'rollback', 'reload', 'status', 'remove')


def valid_slug(slug):
    return isinstance(slug, str) and re.fullmatch('[a-z][a-z0-9-]{0,30}', slug) and slug != 'home-lights'


def load(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=strict_object)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def read_file(path, limit=MAX_FILE, *, private=False):
    if path.is_symlink() or not path.is_file():
        raise ValueError('regular file required')
    if private:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        stream = os.fdopen(fd, 'rb')
    else:
        stream = path.open('rb')
    with stream:
        st = os.fstat(stream.fileno())
        if not stat.S_ISREG(st.st_mode) or (private and (st.st_uid != os.getuid() or
                st.st_nlink != 1 or st.st_mode & 0o077)):
            raise ValueError('unsafe file')
        raw = stream.read(limit+1)
    if len(raw) > limit:
        raise ValueError('oversize file')
    return raw


def files_for(slug, manifest):
    if not valid_slug(slug) or not isinstance(manifest,dict) or manifest['id'] != 'io.metalio.'+slug:
        raise ValueError('bad identity')
    version = manifest['version']
    if not isinstance(version, str) or not re.fullmatch('[0-9A-Za-z][0-9A-Za-z.+_-]{0,14}', version):
        raise ValueError('bad version')
    if not isinstance(manifest['capabilities'], list) or 'data.'+slug not in manifest['capabilities']:
        raise ValueError('missing data capability')
    spec = manifest['collector']
    if not isinstance(spec, dict) or set(spec)-{'ttl_s','query','config'}:
        raise ValueError('invalid collector')
    keys = spec.get('config', [])
    if (not isinstance(keys,list) or len(keys)>16 or any(not isinstance(k,str) or
            not re.fullmatch('[A-Z][A-Z0-9_]{0,31}',k) for k in keys) or len(set(keys))!=len(keys)):
        raise ValueError('invalid configuration names')
    files = {'manifest.json','collect.py','schema.json'}
    if 'query' in spec:
        files.update(('query.py','query.schema.json'))
    return files


def package(folder):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError('expected a local app directory')
    manifest = load(read_file(folder/'manifest.json'))
    names = files_for(folder.name, manifest)
    # Never copy an application directory, fixtures, local settings or Lua scripts.
    meta = {key:manifest[key] for key in ('id','version','collector')}
    meta['capabilities'] = ['data.'+folder.name]
    files = {k:read_file(folder/k).decode() for k in names if k!='manifest.json'}
    files['manifest.json'] = encoded(meta).decode()
    raw = encoded(files)
    if len(raw)>MAX_PACKAGE:
        raise ValueError('oversize package')
    return raw


def request(action, slug, body=b''):
    if action not in ACTIONS or not valid_slug(slug) or len(body)>MAX_PACKAGE or bool(body)!=(action in ('install','update')):
        raise ValueError('invalid request')
    return encoded(dict(op='collector',action=action,slug=slug,size=len(body))) + b'\n' + body


def local(packet):
    from metalio import socket_path
    head, sep, body = packet.partition(b'\n')
    if not sep or len(head)>256 or len(body)>MAX_PACKAGE:
        raise ValueError('bad packet')
    cmd = load(head)
    packet = request(cmd['action'],cmd['slug'],body)
    with socket.socket(socket.AF_UNIX) as peer:
        peer.settimeout(36)
        peer.connect(str(socket_path()))
        peer.sendall(packet)
        return load(peer.makefile('rb').readline(1024))


def remote(host, packet):
    if not re.fullmatch('[A-Za-z0-9_][A-Za-z0-9_@.:-]*',host):
        raise ValueError('invalid host')
    # No app fields are interpolated in a remote command line.
    result = subprocess.run(['ssh','-4','-T','-oBatchMode=yes','-oConnectTimeout=8',host,
        '/usr/bin/python3 -I -B "$HOME/.local/lib/metalio/app_deploy.py" --receive'],
        input=packet,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=48)
    return load(result.stdout)


def main():
    if sys.argv[1:]==['--receive']:
        result = local(sys.stdin.buffer.read(MAX_PACKAGE+258))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument('action',choices=ACTIONS)
        parser.add_argument('target',help='app directory for install/update, slug otherwise')
        destination = parser.add_mutually_exclusive_group(required=True)
        destination.add_argument('--host',help='SSH user@host')
        destination.add_argument('--local',action='store_true',help='run as service owner on the NAS')
        args = parser.parse_args()
        if args.action in ('install','update'):
            folder = Path(args.target)
            packet = request(args.action,folder.name,package(folder))
        else:
            packet = request(args.action,args.target)
        result = local(packet) if args.local else remote(args.host,packet)
    print(encoded(result).decode())
    return 0 if result['status']=='ok' else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (KeyError,TypeError,ValueError,OSError,RecursionError,subprocess.SubprocessError):
        sys.exit('Check the package, SSH and service version. Verify status before retrying.')
