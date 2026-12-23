"""Install or pair the LAN service. Only the config directory and device NVS retain a key."""
import argparse
import ipaddress
import subprocess
import time
import runpy
from pathlib import Path
import serial
from serial.tools.list_ports import comports

ROOT = Path(__file__).resolve().parents[2]
SETUP = '''
from pathlib import Path
import ipaddress, os, secrets, subprocess, socket, sys
os.umask(0o077)
home = Path.home()
config = home/'.config/metalio'
lib = home/'.local/lib/metalio'
unit = home/'.config/systemd/user/metalio.service'
cli = home/'.local/bin/metalio'
address = ipaddress.IPv4Address(os.environ['SSH_CONNECTION'].split()[2])
if not any(address in ipaddress.ip_network(net) for net in ('192.168.0.0/16','10.0.0.0/8','172.16.0.0/12')):
    raise SystemExit('Private LAN address required')
if any(p.exists() or p.is_symlink() for p in (config,lib,unit,cli)):
    raise SystemExit('Installation exists. Use pair to provision the board.')
with socket.socket() as test:
    test.bind((str(address),18793))
for folder in [config,lib,unit.parent,cli.parent]:
    folder.mkdir(parents=True,exist_ok=True)
(config/'key').write_bytes(secrets.token_bytes(32))
(config/'address').write_text(str(address))
for name, content in files.items():
    target = lib/name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
(lib/'metalio.py').chmod(0o700)
cli.symlink_to(lib/'metalio.py')
unit.write_bytes(unit_bytes)
subprocess.run(['systemctl','--user','daemon-reload'],check=True)
subprocess.run(['systemctl','--user','enable','--now','metalio.service'],check=True)
'''
READ = '''
import pathlib,sys,ipaddress
root = pathlib.Path.home()/'.config/metalio'
key = root/'key'
if key.stat().st_mode & 0o077 or key.stat().st_size!=32: raise SystemExit(1)
sys.stdout.buffer.write(ipaddress.IPv4Address((root/'address').read_text().strip()).packed+key.read_bytes())
'''


def ssh(host, code):
    if not host or host.startswith('-') or any(c.isspace() for c in host):
        raise ValueError('Bad destination')
    p = subprocess.run(['ssh','-4','-T','-oBatchMode=yes','-oConnectTimeout=8',host,'/usr/bin/python3 -I -'],
                       input=code.encode(),stdout=subprocess.PIPE,timeout=40)
    if p.returncode:
        raise SystemExit('Remote operation failed')
    return p.stdout


def provision(command):
    ports = [p.device for p in comports() if (p.vid,p.pid)==(0x303a,0x1001)]
    if len(ports)!=1: raise SystemExit('Connect exactly one P4 over USB')
    with serial.Serial(None,115200,timeout=.3,write_timeout=3) as s:
        s.dtr=s.rts=False
        s.port=ports[0]
        s.open()
        s.reset_input_buffer()
        s.write(b'\n'+command+b'\n')
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            if s.read_until(size=1024).startswith(b'M2_IP='):
                print('Device configuration acknowledged')
                return
    raise SystemExit('No configuration acknowledgment')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['install','pair','forget'])
    parser.add_argument('host',nargs='?')
    args=parser.parse_args()
    if args.action=='install':
        # First install creates a new config directory. HA is opt-in on subsequent updates.
        files = runpy.run_path(str(ROOT/'daemon/update.py'))['bundle'](include_home=False)
        unit = (ROOT/'daemon/metalio.service').read_bytes()
        program = f'files={files!r}\nunit_bytes={unit!r}\n'
        ssh(args.host,program+SETUP)
        print('User service installed')
    elif args.action=='pair':
        packet=ssh(args.host,READ)
        if len(packet)!=36 or not ipaddress.IPv4Address(packet[:4]).is_private:
            raise SystemExit('Invalid configuration')
        provision(b'MLLINK1:'+packet.hex().encode())
    else:
        provision(b'MLRESET!')
