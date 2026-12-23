"""Update a paired user service via SSH. No credentials or actual samples are copied."""
import argparse
from pathlib import Path
import json
import subprocess

ROOT = Path(__file__).resolve().parents[1]
APPS = ROOT/'terminal/apps'
REMOTE = '''
from pathlib import Path
import os, sys, subprocess, tempfile, shutil, time
os.umask(0o077)
root = Path.home()/'.local/lib/metalio'
if not (root/'metalio.py').is_file() or root.is_symlink():
    raise SystemExit('Install service first')
stage = Path(tempfile.mkdtemp(prefix='metalio-stage-',dir=root.parent))
backup = root.with_name('metalio-backup-'+stage.name[-8:])
if backup.exists(): raise SystemExit('backup conflict')
for relative, data in files.items():
    path = stage/relative
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(data)
(stage/'metalio.py').chmod(0o700)
# Test imports, schemas and real collectors in memory before touching the running service.
sys.path.insert(0,str(stage))
import metalio, sources
metalio.configuration()
for name,source in sources.registry(stage/'collectors').items():
    print(name,len(source.run()),'bytes validated')
def restart():
    subprocess.run(['systemctl','--user','restart','metalio.service'],check=True)
    for _ in range(30):
        time.sleep(.3)
        if subprocess.run([str(root/'metalio.py'),'status'],capture_output=True).returncode==0:
            return
    raise RuntimeError('CLI not ready')
root.rename(backup)
try:
    stage.rename(root)
    restart()
except BaseException:
    if root.is_dir(): root.rename(stage)
    backup.rename(root)
    restart()
    raise
print('active, prior release retained:',backup.name)
'''


def bundle():
    files = {name:(ROOT/'daemon'/name).read_bytes() for name in ('metalio.py','actions.py','home_actions.py','sources.py','queries.py','acp_client.py','inbox.py','conversation.py','agent_catalog.py','hardware_mcp.py','voice_wire.py','speech.py')}
    files['collect.py'] = (APPS/'nas-monitor/collect.py').read_bytes()
    for app in ('today','health','magpie','cards','nas-monitor'):
        for name in ('manifest.json','schema.json','collect.py'):
            files[f'collectors/{app}/{name}'] = (APPS/app/name).read_bytes()
        manifest = json.loads(files[f'collectors/{app}/manifest.json'])
        if 'query' in manifest['collector']:
            for name in ('query.py','query.schema.json'):
                path = APPS/app/name
                if path.is_symlink() or not path.is_file():
                    raise ValueError(f'invalid query file for {app}: {name}')
                files[f'collectors/{app}/{name}'] = path.read_bytes()
    return files


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('host')
    args = parser.parse_args()
    if args.host.startswith('-') or any(c.isspace() for c in args.host): parser.error('invalid host')
    subprocess.run(['ssh','-4','-oBatchMode=yes','-oConnectTimeout=8',args.host,'/usr/bin/python3 -I -B -'],
                   input=('files='+repr(bundle())+'\n'+REMOTE).encode(),check=True,timeout=70)
