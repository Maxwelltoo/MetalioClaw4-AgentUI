"""Read-only NAS sample with a bounded Docker entity list."""
import json
import os
import subprocess
import time


def lines(*args):
    try:
        return subprocess.check_output(args, timeout=3, stderr=subprocess.DEVNULL, text=True).splitlines()
    except (OSError, subprocess.SubprocessError):
        return None


def disk(path):
    if not os.path.ismount(path):
        return None
    v = os.statvfs(path)
    used = v.f_blocks - v.f_bfree
    return round(100 * used / (used + v.f_bavail)) if used + v.f_bavail else None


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
    entities = []
    rows = lines('docker', 'ps', '-a', '--format', '{{.Names}}\t{{.State}}\t{{.Status}}')
    if rows is not None:
        result['container_count'] = len(rows)
        for row in rows[:24]:
            name, sep, status = row.partition('\t')
            state = status_name = 'unknown'
            if sep and name:
                raw_state, _, raw_status = status.partition('\t')
                state = raw_state if raw_state in ('running', 'exited', 'paused', 'created', 'dead') else 'unknown'
                status_name = raw_status[:64]
                entities.append({'name': name[:32], 'state': state, 'status': status_name})
        result['containers'] = entities
    else:
        result['containers'] = []
    jobs = lines('systemctl', 'list-jobs', '--no-legend', '--no-pager', '--plain')
    if jobs is not None:
        result['jobs'] = sum(bool(x.strip()) for x in jobs)
    # Drop optional summaries before sacrificing entity names or states.
    for entity in sorted(entities, key=lambda x: len(x['status']), reverse=True):
        if len(json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode()) <= 3072:
            break
        del entity['status']
    return {key: value for key, value in result.items() if value is not None}


if __name__ == '__main__':
    print(json.dumps(sample(), ensure_ascii=False, separators=(',', ':')))
