"""One read-only Linux sample. Run over SSH stdin, emit aggregate counts only."""
import json
import os
import subprocess
import time


def cpu():
    with open('/proc/stat') as f:
        counters = list(map(int, f.readline().split()[1:9]))
    return sum(counters), counters[3] + counters[4]


def disk(path):
    if not os.path.ismount(path):
        return None
    v = os.statvfs(path)
    used = v.f_blocks - v.f_bfree
    return round(100 * used / (used + v.f_bavail)) if used + v.f_bavail else None


def lines(*args):
    try:
        return subprocess.check_output(args, timeout=3, stderr=subprocess.DEVNULL, text=True).splitlines()
    except (OSError, subprocess.SubprocessError):
        return None


def sample():
    total, idle = cpu()
    time.sleep(0.7)
    end, idle_end = cpu()
    with open('/proc/meminfo') as f:
        mem = {row.split(':')[0]: int(row.split()[1]) for row in f}
    with open('/proc/uptime') as f:
        hours = int(float(f.read().split()[0]) / 3600)
    result = dict(cpu=round(100 * (1 - (idle_end-idle) / max(1, end-total))),
                  memory=round(100 * (1 - mem['MemAvailable']/mem['MemTotal'])),
                  vol1=disk('/vol1'), vol2=disk('/vol2'), hours=hours)
    containers = lines('docker', 'ps', '-a', '--format', '{{.State}} {{.Status}}')
    if containers is not None:
        result.update(running=sum(x.startswith('running ') for x in containers), total=len(containers),
                      unhealthy=sum('(unhealthy)' in x for x in containers),
                      failed=sum(x.startswith('exited Exited (') and not x.startswith('exited Exited (0)') for x in containers))
    jobs = lines('systemctl', 'list-jobs', '--no-legend', '--no-pager', '--plain')
    if jobs is not None:
        result['jobs'] = len([x for x in jobs if x.strip()])
    return result


if __name__ == '__main__':
    print(json.dumps(sample()))
