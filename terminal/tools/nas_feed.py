"""Send aggregate SSH samples through an authenticated development connection."""
import argparse
import json
import struct
import subprocess
import time
from pathlib import Path
from client import Client

APP = Path(__file__).resolve().parents[1] / 'apps/nas-monitor'
FIELDS = ('cpu', 'memory', 'vol1', 'vol2', 'hours', 'running', 'total', 'unhealthy', 'failed', 'jobs')


def collect(target):
    if not target or target.startswith('-') or any(c.isspace() for c in target):
        raise ValueError('invalid SSH destination')
    for attempt in range(3):
        try:
            data = subprocess.check_output(['ssh', '-T', '-oBatchMode=yes', '-oConnectTimeout=6',
                                            target, 'python3 -'], input=(APP/'collect.py').read_bytes(),
                                           timeout=18, stderr=subprocess.DEVNULL)
            return json.loads(data)
        except subprocess.CalledProcessError as exc:
            if exc.returncode != 255 or attempt == 2:
                raise
            time.sleep(2 ** attempt)


def encode(sample):
    values = []
    for name in FIELDS:
        n = sample.get(name)
        if n is None and name not in ('cpu', 'memory'):
            n = 65535
        elif type(n) is not int or not 0 <= n <= (100 if name in FIELDS[:4] else 65534):
            raise ValueError(name)
        values.append(n)
    return struct.pack('!B10H', 1, *values)


def push(client, target):
    sample = collect(target)
    client.call('nas', encode(sample))
    print('NAS snapshot delivered', time.strftime('%H:%M:%S'), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', help='SSH host or user@host')
    parser.add_argument('--deploy', action='store_true', help='replace the saved developer script')
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args()
    device = Client()
    if args.deploy:
        device.command('deploy', (APP/'main.lua').read_bytes())
    while True:
        try:
            push(device, args.target)
        except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
            print('Update failed:', type(exc).__name__, flush=True)
            if args.once:
                raise SystemExit(1)
        if args.once:
            break
        time.sleep(15)
