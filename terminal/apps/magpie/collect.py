"""Read the local Magpie ledger and subscription windows. Never forward source rows."""
import time
from itertools import chain
import csv
import io
import json
import re
import signal
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

CLI = Path.home() / '.local/bin/magpie'
TOKENS = ('input_tokens', 'output_tokens', 'cache_read_tokens', 'cache_write_tokens')
REQUIRED = {'time', 'model', 'cost_usd', 'error', 'handed_on', *TOKENS}


def compact(n):
    for scale, suffix in ((10**12, 'T'), (10**9, 'B'), (10**6, 'M'), (1000, 'K')):
        if n >= scale:
            if n >= scale * 1000:
                raise ValueError
            return f'{n/scale:.2f}{suffix}'
    return str(n)


class Part:
    def __init__(self):
        self.calls = self.priced = self.tokens = self.rows = 0
        self.cost = Decimal(0)
        self.complete = True

    def add(self, final, cost, tokens):
        self.calls += final
        self.rows += 1
        if cost is not None:
            self.cost += cost
            self.priced += 1
        if tokens is None:
            self.complete = False
        else:
            self.tokens += tokens

    def view(self):
        result = {'calls': self.calls, 'missing': self.rows - self.priced}
        if self.priced:
            if self.cost >= 10**9:
                raise ValueError
            result['usd'] = '<0.001' if 0 < self.cost < Decimal('.001') else f'{self.cost:.3f}'
        if self.rows and self.complete:
            result['tokens'] = compact(self.tokens)
        return result


def subscriptions(rows):
    if not isinstance(rows, list):
        raise ValueError
    accounts = []
    labels = {'5 hours':'5h', '7 days':'7d', 'Weekly':'Week', 'Credits':'Credits',
              'Chat requests':'Chat', 'Completions':'Completions', 'Trial credits':'Trial',
              'Extra credits':'Extra', 'Total credits':'Credits', 'Cursor Models':'Cursor',
              'Other Models':'Other', 'On-demand':'On-demand', 'Grok Bot':'Grok',
              'Free usage':'Free', 'Total':'Total', 'Agent hours':'Hours'}
    for i, row in enumerate(rows[:24], 1):
        agent = row.get('agent')
        if agent not in ('codex','claude','gemini','copilot','cursor','factory','antigravity','workbuddy','grok'):
            agent = 'Account'
        windows = []
        for j, window in enumerate(row.get('windows') or [], 1):
            used = window.get('used')
            label = labels.get(window.get('name'), f'W{j}')
            value = f'{used:.1f}'.removesuffix('.0')+'%' if type(used) in (float,int) and 0 <= used <= 100 else '--'
            windows.append(f'{label} {value}')
        accounts.append({'name':f'{agent}-{i:02}', 'windows':windows[:32]})
    return {'accounts': accounts, 'account_count': len(rows)}


def quotas(line):
    result = {}
    values = {window: [int(p) for p in re.findall(r'(?<!\S)' + window + r'\s+([0-9]{1,3})%(?!\w)', line)
              if int(p) <= 100] for window in ('5h', '7d')}
    for window, seen in values.items():
        if seen:
            result['peak_' + window] = max(seen)
            result['seen_' + window] = len(seen)
    return result


# A routing prefix is not part of a public model ID. Never echo arbitrary aliases.
MODEL = re.compile(
    r'(?:gpt|claude|gemini|deepseek|kimi|qwen[0-9]?|glm|o[134]|grok|minimax|mistral|llama|mimo)'
    r'(?:[-. _@](?:[0-9]{1,4}[bkm]?|20[0-9]{6}|sonnet|opus|haiku|mini|nano|codex|flash|pro|lite|'
    r'[vrkm][0-9]|chat|reasoner|turbo|preview|fast|thinking|high|low|max|astra|neon|hydrogen|helium|'
    r'sol|build|plus|instruct|latest|exp|vision|image|coder|medium|xhigh|auto|free))*')


def public_name(value):
    name = value.strip().lower().rsplit('/', 1)[-1]
    name = re.sub(r'^[a-z]{2}-(?=minimax-|deepseek-)', '', name)
    if len(name) <= 64 and MODEL.fullmatch(name):
        return name


def breakdown(counts):
    result = {k: compact(n) for k, n in zip(('input', 'output', 'read', 'write'), counts) if n is not None}
    fresh, _, read, write = counts
    if None not in (fresh, read, write) and fresh + read + write:
        result['hit'] = f'{100 * read / (fresh + read + write):.1f}%'
    return result


def nodes(v):
    if isinstance(v, dict):
        return 1 + sum(map(nodes, v.values()))
    if isinstance(v, list):
        return 1 + sum(map(nodes, v))
    return 1


def encode(data):
    # Keep totals over the entire ledger. The UI identifies any partial lists.
    models = data.pop('models')
    data['trend'] = [v.get('usd', '--') for v in data['trend']]
    # Store columns in lockstep. An unpriced row is distinct from a zero cost.
    while True:
        data['names'] = [v['name'] for v in models]
        data['calls'] = [v['calls'] for v in models]
        data['costs'] = [v.get('usd', '--') for v in models]
        data['tokens'] = [v.get('tokens', '--') for v in models]
        data['partial'] = sum(1 << i for i,v in enumerate(models[:31]) if v.get('missing'))

        raw = json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
        if len(raw) <= 3072 and nodes(data) <= 160:
            return raw
        accounts = data.get('accounts', [])
        if accounts and (len(models) <= 12 or nodes(accounts) > 80):
            accounts.pop()
        elif models:
            models.pop()
        else:
            raise ValueError


def summarize(text, line, now):
    reader = csv.DictReader(io.StringIO(text) if isinstance(text, str) else text, strict=True)
    if not REQUIRED.issubset(reader.fieldnames or []):
        raise ValueError
    total, models = Part(), defaultdict(Part)
    bins = [Part() for _ in range(4)]
    failed = 0
    sums = [0] * len(TOKENS)
    aliases = {}
    for row in reader:
        if None in row or None in row.values() or total.rows >= 2147483647:
            raise ValueError
        when = datetime.fromisoformat(row['time'])
        age = (now - when).total_seconds()
        if age < 0 or age > 86408:
            raise ValueError
        if age > 86400:  # aged out during CLI execution
            continue
        final = {'true': False, 'false': True}[row['handed_on']]
        failed += final and {'true': True, 'false': False}[row['error']]
        cost = Decimal(row['cost_usd']) if row['cost_usd'] else None
        if cost is not None and (not cost.is_finite() or cost < 0):
            raise ValueError
        counts = [int(row[k]) if row[k] else None for k in TOKENS]
        if any(n is not None and n < 0 for n in counts):
            raise ValueError
        tokens = sum(counts) if None not in counts else None
        sums = [a+b if a is not None and b is not None else None for a,b in zip(sums, counts)]
        name = row.get('served_model') or row['model']
        model = public_name(name)
        if not model:
            model = aliases.setdefault(name, f'未识别型号 {len(aliases)+1:02}')
        for part in (total, models[model], bins[min(3, int(age // 21600))]):
            part.add(final, cost, tokens)
    top = sorted(models, key=lambda k: (-models[k].cost, -models[k].calls, k))
    detail = []
    for k in top[:31]:
        entry = models[k].view()
        if not entry['missing']:
            del entry['missing']
        detail.append(dict(name=k, **entry))
    trend = []
    for part in reversed(bins):
        point = {'calls': part.calls}
        if part.priced:
            point['usd'] = part.view()['usd']
        trend.append(point)
    return dict(at=now.astimezone().strftime('%m-%d %H:%M'), total=total.view(),
                failed=failed, forwarded=total.rows-total.calls, usage=breakdown(sums) if total.rows else {},
                models=detail, model_count=len(models), trend=trend, **quotas(line))


def usage():
    # Read one CSV record at a time. Reap the producer even on malformed input.
    with subprocess.Popen([CLI, 'usage', '--csv', '--days', '1'], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding='utf-8') as proc:
        try:
            signal.alarm(7)
            first = proc.stdout.readline()
            data = summarize(chain((first,), proc.stdout), '', datetime.now(timezone.utc))
            if proc.wait():
                raise ValueError('usage failed')
            return data
        finally:
            signal.alarm(0)
            if proc.poll() is None:
                proc.kill()


def collect():
    deadline = time.monotonic() + 10
    data = usage()
    try:
        accounts = subprocess.check_output([CLI, 'accounts', '--json'], stdin=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL, timeout=min(9, max(0, deadline-time.monotonic())))
        data.update(subscriptions(json.loads(accounts)))
    except (OSError, UnicodeError, subprocess.SubprocessError, ValueError, AttributeError, TypeError):
        pass
    return encode(data)


def main():
    if sys.argv[1:] == ['--worker']:
        sys.stdout.buffer.write(collect())
        return
    # All heavy work, including CSV parsing, belongs to a separate user cgroup.
    # A fixed unit name also prevents overlapping cold loads during an update.
    # Fail closed if the manager is unavailable. Never retry inside metalio.service.
    subprocess.run(['/usr/bin/systemd-run', '--user', '--quiet', '--wait', '--pipe', '--collect',
                    '--unit=metalio-magpie', '-p', 'MemoryMax=128M', '-p', 'RuntimeMaxSec=11',
                    '-p', 'TimeoutStopSec=1', '-p', 'NoNewPrivileges=yes', '-p', 'LimitCORE=0',
                    '-p', 'UMask=0077', '--setenv=GOMEMLIMIT=48MiB',
                    '/usr/bin/python3', '-I', '-B', str(Path(__file__).resolve()), '--worker'],
                   stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        sys.exit(1)
