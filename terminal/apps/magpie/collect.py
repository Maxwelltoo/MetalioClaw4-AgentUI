"""Read the local Magpie ledger and quota footer. Never forward source rows."""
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


ACCOUNT = re.compile(
    r'(?<![A-Za-z0-9_.@+-])([A-Za-z0-9][A-Za-z0-9_.@+-]{0,39})'
    r'(?:(?:\s+|[|,:;]+)5h\s+([0-9]{1,3})%)?'
    r'(?:(?:\s+|[|,:;]+)7d\s+([0-9]{1,3})%)?', re.I)


def quotas(line):
    result = {}
    values = {window: [int(p) for p in re.findall(r'(?<!\S)' + window + r'\s+([0-9]{1,3})%(?!\w)', line)
              if int(p) <= 100] for window in ('5h', '7d')}
    for window, seen in values.items():
        if seen:
            result['peak_' + window] = max(seen)
            result['seen_' + window] = len(seen)
    accounts = []
    for match in ACCOUNT.finditer(line):
        name, h5, d7 = match.groups()
        if name.lower() in ('account', 'accounts', 'status', 'quota', 'private') or (h5 is None and d7 is None):
            continue
        item = {'name': name}
        if h5 is not None and int(h5) <= 100: item['h5'] = int(h5)
        if d7 is not None and int(d7) <= 100: item['d7'] = int(d7)
        if len(item) > 1: accounts.append(item)
    if accounts:
        result['accounts'] = accounts[:8]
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
    text = run(['usage', '--csv', '--days', '1'], 7)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    try:
        line = run(['statusline'], 2)
    except (OSError, UnicodeError, subprocess.SubprocessError):
        line = ''
    data = summarize(text, line, now)
    out = json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    if len(out.encode()) > 3072:
        raise ValueError
    sys.stdout.buffer.write(out.encode())


if __name__ == '__main__':
    try:
        main()
    except Exception:
        sys.exit(1)
