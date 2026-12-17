"""Install trusted Lua apps without replacing the developer slot."""
import argparse
import json
import re
import struct
from pathlib import Path
from pack_assets import body

APPS = Path(__file__).resolve().parents[1]/'apps'


def package(folder):
    manifest = json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
    data = (folder/'main.lua').read_bytes()
    if manifest['entry'] != 'main.lua' or not re.fullmatch(r'io\.metalio\.[a-z][a-z0-9-]{0,30}', manifest['id']):
        raise ValueError('invalid app identity')
    capabilities = manifest.get('capabilities', [])
    if not isinstance(capabilities, list) or any(not isinstance(x, str) for x in capabilities):
        raise ValueError('invalid capabilities')
    for capability in capabilities:
        if capability.startswith('action.') and not re.fullmatch(r'action\.[a-z][a-z0-9-]{0,30}', capability):
            raise ValueError('invalid action capability')
    actions = manifest.get('actions', {})
    if not isinstance(actions, dict) or any(not re.fullmatch(r'action\.[a-z][a-z0-9-]{0,30}', k) for k in actions):
        raise ValueError('invalid actions')
    declared = list(dict.fromkeys([x for x in capabilities if x.startswith('action.')] + list(actions)))
    if any(x != 'action.' + manifest['id'][11:] for x in declared):
        raise ValueError('action outside app namespace')
    if len(declared) > 8:
        raise ValueError('too many actions')
    metadata = b''
    if declared:
        metadata = b'M2\x02\x00' + bytes([len(declared)])
        for action in declared:
            raw = action.encode('ascii')
            if len(raw) > 38:
                raise ValueError('action too long')
            metadata += bytes([len(raw)]) + raw
    data = body(folder,data,metadata)
    values = [manifest[k].encode('utf-8') for k in ('id','name','version')]
    if any(not 0 < len(v) < n or b'\0' in v for v,n in zip(values,(48,40,16))):
        raise ValueError('invalid metadata length')
    return struct.pack('48s40s16s',*values)+data


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders',nargs='+',type=Path)
    args=parser.parse_args()
    apps=[package(path if path.is_dir() else APPS/path) for path in args.folders]
    from client import Client
    c=Client()
    for app in apps:
        c.command('install',app)
