"""Read the local Magpie ledger and subscription windows. Never forward source rows."""
from concurrent.futures import ThreadPoolExecutor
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


def run(args, timeout):
    return subprocess.check_output([CLI, *args], stdin=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, encoding='utf-8', timeout=timeout)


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


def summarize(text, line, now):
    reader = csv.DictReader(io.StringIO(text), strict=True)
    if not REQUIRED.issubset(reader.fieldnames or []):
        raise ValueError
    total, models = Part(), defaultdict(Part)
    bins = [Part() for _ in range(4)]
    failed = 0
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
        name = row.get('served_model') or row['model']
        # Only pass public model families and numeric versions, never arbitrary aliases.
        match = re.fullmatch(r'(gpt|claude|gemini|deepseek|kimi|qwen|glm|o[134]|grok)(?:[-. ](?:[0-9]{1,4}|sonnet|opus|haiku|mini|nano|codex|flash|pro|lite|v[0-9]|r[0-9]|k[0-9]|chat|reasoner|turbo|preview|fast|thinking|high|low|max|astra))*', name.lower())
        model = name.lower()[:18] if match else '其他模型'
        for part in (total, models[model], bins[min(3, int(age // 21600))]):
            part.add(final, cost, tokens)
    top = sorted(models, key=lambda k: (models[k].cost, models[k].calls), reverse=True)[:4]
    return dict(at=now.astimezone().strftime('%m-%d %H:%M'), total=total.view(),
                failed=failed, forwarded=total.rows-total.calls,
                models=[dict(name=k, **models[k].view()) for k in top],
                trend=[part.view() for part in reversed(bins)], **quotas(line))


def main():
    signal.alarm(11)
    with ThreadPoolExecutor(max_workers=1) as pool:
        accounts = pool.submit(run, ['accounts','--json'], 9)
        text = run(['usage', '--csv', '--days', '1'], 7)
        now = datetime.now(timezone.utc).replace(microsecond=0)
    data = summarize(text, '', now)
    try:
        data.update(subscriptions(json.loads(accounts.result())))
    except (OSError, UnicodeError, subprocess.SubprocessError, ValueError, AttributeError, TypeError):
        pass
    out = json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    if len(out.encode()) > 3072:
        raise ValueError
    sys.stdout.buffer.write(out.encode())


if __name__ == '__main__':
    try:
        main()
    except Exception:
        sys.exit(1)
