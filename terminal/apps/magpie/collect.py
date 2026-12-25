"""Read the local Magpie ledger and subscription windows. Never forward source rows."""
import csv
import gzip
import io
import json
from itertools import chain
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

CONFIG = Path.home() / '.config' / 'magpie'
CACHE = Path.home() / '.cache' / 'magpie'
LEDGER = CONFIG / 'usage.jsonl'
QUOTAS = CONFIG / 'quotas.json'
PRICE_CACHE = CACHE / 'catalog-asks-v1.json'
TOKENS = ('input_tokens', 'output_tokens', 'cache_read_tokens', 'cache_write_tokens')
REQUIRED = {'time', 'model', 'cost_usd', 'error', 'handed_on', *TOKENS}
ALLOWED_AGENTS = ('codex', 'claude', 'gemini', 'copilot', 'cursor',
                  'factory', 'antigravity', 'workbuddy', 'grok')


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
        if agent not in ALLOWED_AGENTS:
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


def _parse_time(value):
    return datetime.fromisoformat(value[:-1] + '+00:00' if value.endswith('Z') else value)


def _in_peak(peak, when):
    if not peak:
        return False
    utc = when.astimezone(timezone.utc)
    if utc.weekday() >= 5:
        return False
    hour = utc.hour
    if peak == 'ollama':
        return 12 <= hour < 18
    if peak in ('weekdays', 'deepseek'):
        return 1 <= hour < 4 or 6 <= hour < 10
    return False


def _load_prices():
    if not PRICE_CACHE.is_file():
        return {}
    try:
        raw = json.loads(PRICE_CACHE.read_bytes())
        asks = raw.get('Asks') if isinstance(raw, dict) else None
        if not isinstance(asks, dict):
            return {}
        parsed = {}
        for key, val in asks.items():
            if not isinstance(key, str) or not key.startswith('p\0') or not isinstance(val, str):
                continue
            try:
                obj = json.loads(val)
            except ValueError:
                continue
            if isinstance(obj, dict) and isinstance(obj.get('p'), dict):
                parsed[key] = obj['p']
        return parsed
    except (OSError, ValueError, TypeError, UnicodeError):
        return {}


def _estimate_cost(row, when, prices):
    explicit = row.get('cost_usd') if 'cost_usd' in row else row.get('cost')
    if explicit is not None and explicit != '':
        return explicit
    inp = row.get('in') or 0
    out = row.get('out') or 0
    if not prices or inp + out <= 0:
        return ''
    model = row.get('model') or ''
    served = (row.get('served') or '').strip()
    if served == model:
        served = ''
    base_parts = ['p', row.get('provider') or '', model, served,
                  row.get('session_provider') or '', row.get('effort') or '',
                  row.get('providerKeyId') or '', '0', '0']
    price = prices.get('\0'.join(base_parts))
    if price is None and row.get('ep'):
        price = prices.get('\0'.join([*base_parts, row['ep']]))
    if not isinstance(price, dict):
        return ''
    cr = row.get('cache_read', row.get('cr')) or 0
    cw = row.get('cache_write', row.get('cw')) or 0
    cw1h = min(max(row.get('cache_write_1h') or 0, 0), max(cw, 0))
    prompt = inp + cr + cw
    flat = price
    for tier in price.get('tiers') or ():
        if isinstance(tier, dict) and prompt > (tier.get('above') or 0):
            flat = {**price, **tier}
    one_h = flat.get('cache_write_1h') or flat.get('cache_write') or 0
    cost = (inp * (flat.get('input') or 0) +
            out * (flat.get('output') or 0) +
            cr * (flat.get('cache_read') or 0) +
            (cw - cw1h) * (flat.get('cache_write') or 0) +
            cw1h * one_h) / 1e6
    if _in_peak(price.get('peak'), when):
        cost *= 2
    return f'{cost:.6f}'


def summarize(text, line, now):
    if isinstance(text, str):
        reader = csv.DictReader(io.StringIO(text), strict=True)
        if not reader.fieldnames or not REQUIRED.issubset(reader.fieldnames):
            raise ValueError
    else:
        iterator = iter(text)
        first = next(iterator, None)
        if first is None:
            reader = ()
        elif isinstance(first, str):
            reader = csv.DictReader(chain((first,), iterator), strict=True)
            if not reader.fieldnames or not REQUIRED.issubset(reader.fieldnames):
                raise ValueError
        elif isinstance(first, dict) and REQUIRED.issubset(first):
            reader = chain((first,), iterator)
        else:
            raise ValueError
    total, models = Part(), defaultdict(Part)
    bins = [Part() for _ in range(4)]
    failed = 0
    sums = [0] * len(TOKENS)
    aliases = {}
    for row in reader:
        if None in row or None in row.values() or total.rows >= 2147483647:
            raise ValueError
        when = _parse_time(row['time'])
        age = (now - when).total_seconds()
        if age < 0 or age > 86408:
            raise ValueError
        if age > 86400:  # aged out during CLI execution
            continue
        handed = row['handed_on']
        if isinstance(handed, str):
            handed = {'true': True, 'false': False}[handed]
        elif type(handed) is not bool:
            raise ValueError
        error = row['error']
        if isinstance(error, str):
            error = {'true': True, 'false': False}[error]
        elif type(error) is not bool:
            raise ValueError
        if row.get('rejected'):
            continue
        final = not handed
        failed += final and error
        cost = Decimal(str(row['cost_usd'])) if row['cost_usd'] not in (None, '') else None
        if cost is not None and (not cost.is_finite() or cost < 0):
            raise ValueError
        counts = []
        for k in TOKENS:
            val = row[k]
            if val in (None, ''):
                counts.append(None)
            elif type(val) is bool:
                raise ValueError
            else:
                counts.append(int(val))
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


def _jsonl_rows(now, prices=None):
    # Read recent archived and live JSONL files directly. A partial final append is ignored.
    if not LEDGER.is_file():
        raise ValueError('usage ledger missing')
    if prices is None:
        prices = _load_prices()
    cutoff = now.timestamp() - 86400 - 3600
    archive = {}
    archive_dir = CONFIG / 'usage-archive'
    if archive_dir.is_dir():
        for path in archive_dir.glob('usage-*.jsonl*'):
            match = re.fullmatch(r'usage-(\d{6})\.jsonl(\.gz)?', path.name)
            if match and (int(match.group(1)) not in archive or not path.name.endswith('.gz')):
                archive[int(match.group(1))] = path
    paths = [archive[n] for n in sorted(archive) if archive[n].stat().st_mtime >= cutoff]
    paths.append(LEDGER)
    for path in paths:
        opener = gzip.open if path.name.endswith('.gz') else open
        with opener(path, 'rb') as stream:
            for raw in stream:
                if not raw.endswith(b'\n'):
                    break
                try:
                    row = json.loads(raw)
                    if not isinstance(row, dict) or row.get('source') in {'probe', 'mcp', 'search'}:
                        continue
                    when = _parse_time(row['t'])
                    age = (now - when).total_seconds()
                    if age > 86400 or age < -300:
                        continue
                    if age < 0:
                        when = now
                    canceled = row.get('status') == 499 and (
                        row.get('err_type') == 'agent_canceled' or
                        row.get('err') == 'the agent canceled the request')
                    yield {
                        'time': when.isoformat(), 'model': row.get('model', ''),
                        'served_model': row.get('served', ''),
                        'input_tokens': row.get('in', 0), 'output_tokens': row.get('out', 0),
                        'cache_read_tokens': row.get('cache_read', row.get('cr', 0)),
                        'cache_write_tokens': row.get('cache_write', row.get('cw', 0)),
                        'cost_usd': _estimate_cost(row, when, prices),
                        'error': bool(row.get('error', row.get('err')) or
                                      (isinstance(row.get('status'), int) and row['status'] >= 400)) and not canceled,
                        'handed_on': bool(row.get('handed_on', False)),
                        'rejected': bool(row.get('rejected')) or
                                    (not row.get('provider') and (row.get('status') or 0) >= 400),
                    }
                except (ValueError, TypeError, KeyError, UnicodeError, json.JSONDecodeError):
                    continue


def _agent_label(raw_provider):
    text = (raw_provider or '').strip().lower()
    for agent in ALLOWED_AGENTS:
        if text == agent or text.startswith(agent + '-') or text.startswith(agent + '_'):
            return agent
    return 'Account'


def _quota_rows(now=None):
    if not QUOTAS.is_file():
        return []
    try:
        data = json.loads(QUOTAS.read_bytes())
    except (OSError, ValueError, UnicodeError):
        return []
    if not isinstance(data, dict):
        return []
    if now is None:
        now = datetime.now(timezone.utc)
    entries = []
    for key, value in data.items():
        if not isinstance(value, dict):
            continue
        quota = value.get('quota') if isinstance(value.get('quota'), dict) else value
        windows = []
        for window in quota.get('windows') or []:
            if not isinstance(window, dict):
                continue
            name = window.get('name')
            used = window.get('used')
            limit = window.get('limit')
            spent = window.get('spent')
            remaining = window.get('remaining')
            if not (type(used) in (int, float) and 0 <= used <= 100):
                if type(spent) in (int, float) and type(limit) in (int, float) and limit > 0:
                    used = 100 * spent / limit
                elif type(remaining) in (int, float) and 0 <= remaining <= 100:
                    used = 100 - remaining
                else:
                    used = None
            windows.append({'name': name, 'used': used})
        if not windows:
            continue
        age = None
        at = value.get('at') or quota.get('readAt')
        if isinstance(at, str):
            try:
                age = (now - _parse_time(at)).total_seconds()
            except ValueError:
                age = None
        provider = quota.get('provider') or (key.split('|', 1)[0] if isinstance(key, str) else '')
        entries.append((age, {'agent': _agent_label(provider), 'windows': windows}))
    recent = [item for age, item in entries if age is not None and age <= 86400]
    if recent:
        return recent
    entries.sort(key=lambda pair: float('inf') if pair[0] is None else pair[0])
    return [item for _, item in entries[:24]]


def collect():
    now = datetime.now(timezone.utc).replace(microsecond=0)
    data = summarize(_jsonl_rows(now), '', now)
    rows = _quota_rows(now)
    if rows:
        data.update(subscriptions(rows))
    return encode(data)


def main():
    sys.stdout.buffer.write(collect())


if __name__ == '__main__':
    try:
        main()
    except Exception:
        sys.exit(1)
