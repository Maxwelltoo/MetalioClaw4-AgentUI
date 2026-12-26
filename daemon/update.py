"""Update a paired user service via SSH. No credentials or actual samples are copied."""
import argparse
from pathlib import Path
import json
import subprocess

ROOT = Path(__file__).resolve().parents[1]
APPS = ROOT/'terminal/apps'
REMOTE = '''
from pathlib import Path
import os, sys, subprocess, tempfile, shutil, time, fcntl
os.umask(0o077)
root = Path.home()/'.local/lib/metalio'
if not (root/'metalio.py').is_file() or root.is_symlink():
    raise SystemExit('Install service first')
lock = os.open(Path.home()/'.config/metalio', os.O_DIRECTORY | os.O_NOFOLLOW)
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
stage = Path(tempfile.mkdtemp(prefix='metalio-stage-',dir=root.parent))
backup = root.with_name('metalio-backup-'+stage.name[-8:])
if backup.exists(): raise SystemExit('backup conflict')
home_env = Path.home()/'.config/metalio/homeassistant.env'
if home_env.exists() and (home_env.is_symlink() or not home_env.is_file() or home_env.stat().st_mode & 0o077):
    raise SystemExit('expected private homeassistant.env')
if not home_env.is_file() and (root/'collectors/smart-home').exists():
    raise SystemExit('existing smart-home collector needs homeassistant.env')
for relative, data in files.items():
    if relative.startswith('collectors/smart-home/') and not home_env.is_file():
        continue
    path = stage/relative
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(data)
(stage/'metalio.py').chmod(0o700)
# Test imports, schemas and real collectors in memory before touching the running service.
sys.path.insert(0,str(stage))
import metalio, sources, card_catalog, card_store, card_cli
metalio.configuration()
for name,source in sources.registry(stage/'collectors').items():
    if name=='smart-home':
        # Load private configuration exactly as the systemd service does, never through SSH.
        check = ("import sys,pathlib;sys.path.insert(0,sys.argv[1]);from sources import Collector;"
                 "c=Collector(pathlib.Path(sys.argv[1])/'collectors/smart-home');c.run();c.query._load()")
        subprocess.run(['systemd-run','--user','--wait','--pipe','--quiet','-p','EnvironmentFile='+str(home_env),
                        '/usr/bin/python3','-I','-B','-c',check,str(stage)],check=True,timeout=30)
        print(name,'overview and query validated')
    else:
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


def bundle(*, include_home=True):
    files = {name:(ROOT/'daemon'/name).read_bytes() for name in ('metalio.py','card_catalog.py','card_store.py','card_cli.py','app_deploy.py','collector_releases.py','actions.py','home_actions.py','sources.py','queries.py','acp_client.py','inbox.py','conversation.py','agent_catalog.py','hardware_mcp.py','capture.py','orientation.py','voice_wire.py','speech.py','playback.py','health.py')}
    files['collect.py'] = (APPS/'nas-monitor/collect.py').read_bytes()
    apps = ('today','health','magpie','cards','nas-monitor')
    if include_home:
        apps += ('smart-home',)
    for app in apps:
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
