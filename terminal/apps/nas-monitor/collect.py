"""Read-only NAS sample with a bounded Docker entity list."""
import json
import os
import re
import subprocess
import time
import zlib


MAX_CONTAINERS = 24
MAX_BYTES = 3072
SIZE = re.compile(r'([0-9]{1,8}(?:\.[0-9]{1,6})?)\s*(B|[kKMGTPE]i?B)')
STATUS = re.compile(r'Exited \([0-9]+\)|Restarting \([0-9]+\)|\((?:un)?healthy\)')


def lines(*args, timeout=3):
    try:
        return subprocess.check_output(args, timeout=timeout, stderr=subprocess.DEVNULL, text=True).splitlines()
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return None


def disk(path):
    if not os.path.ismount(path):
        return None
    v = os.statvfs(path)
    used = v.f_blocks - v.f_bfree
    return round(100 * used / (used + v.f_bavail)) if used + v.f_bavail else None


def clipped(text, limit):
    return text.encode('utf-8')[:limit].decode('utf-8', errors='ignore')


def display_name(name):
    if len(name.encode('utf-8')) <= 32:
        return name
    # A stable suffix keeps long names distinct when Docker changes row order.
    return f'{clipped(name, 23)}~{zlib.crc32(name.encode("utf-8")):08x}'


def attach_memory(running):
    if not running:
        return
    rows = lines('docker', 'stats', '--no-stream', '--format', '{{.Name}}\t{{.MemUsage}}', timeout=5)
    for row in rows or ():
        name, _, usage = row.partition('\t')
        entity = running.get(name)
        if entity is None:
            continue
        used, _, limit = usage.partition('/')
        value = SIZE.fullmatch(used.strip())
        cap = SIZE.fullmatch(limit.strip())
        # Docker can return 0B / 0B for a container that has just stopped.
        if value and cap and float(cap[1]) > 0:
            entity['mem'] = f'{value[1]} {value[2]}'


def containers(result):
    entities = result['containers'] = []
    rows = lines('docker', 'ps', '-a', '--format', '{{.Names}}\t{{.State}}\t{{.Status}}')
    if rows is None:
        return
    result['container_count'] = len(rows)
    running = {}
    for row in rows[:MAX_CONTAINERS]:
        name, sep, rest = row.partition('\t')
        if not sep or not name or '\0' in row:
            continue
        state, _, status = rest.partition('\t')
        if state not in ('running', 'exited', 'paused', 'created', 'dead'):
            state = 'unknown'
        item = {'name': display_name(name), 'state': state}
        if status:
            marker = STATUS.search(status)
            brief = clipped(status, 64)
            item['status'] = marker[0] if marker and marker[0] not in brief else brief
        entities.append(item)
        if state == 'running':
            running[name] = item
    attach_memory(running)


def encode(result):
    return json.dumps(result, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')


def fit(result):
    # At most 9 top-level nodes plus 24 * (object + 4 fields) = 129 nodes.
    # Keep health and exit markers when trimming the longest descriptions.
    entities = result['containers']
    for item in sorted(entities, key=lambda x: len(encode(x.get('status', ''))), reverse=True):
        if len(encode(result)) <= MAX_BYTES:
            return result
        marker = STATUS.search(item.pop('status', ''))
        if marker:
            item['status'] = marker[0]
    # Extreme escaped strings can still overflow. Preserve container_count.
    while entities and len(encode(result)) > MAX_BYTES:
        entities.pop()
    return result


def sample():
    with open('/proc/stat') as f:
        first = list(map(int, f.readline().split()[1:9]))
    time.sleep(0.7)
    with open('/proc/stat') as f:
        second = list(map(int, f.readline().split()[1:9]))
    total = sum(second) - sum(first)
    idle = (second[3] + second[4]) - (first[3] + first[4])
    with open('/proc/meminfo') as f:
        mem = {row.split(':')[0]: int(row.split()[1]) for row in f}
    with open('/proc/uptime') as f:
        hours = int(float(f.read().split()[0]) / 3600)
    result = dict(cpu=round(100 * (1 - idle / max(1, total))),
                  memory=round(100 * (1 - mem['MemAvailable'] / mem['MemTotal'])),
                  vol1=disk('/vol1'), vol2=disk('/vol2'), hours=hours)
    containers(result)
    jobs = lines('systemctl', 'list-jobs', '--no-legend', '--no-pager', '--plain', timeout=2)
    if jobs is not None:
        result['jobs'] = sum(bool(x.strip()) for x in jobs)
    return fit({key: value for key, value in result.items() if value is not None})


if __name__ == '__main__':
    print(encode(sample()).decode('utf-8'))
