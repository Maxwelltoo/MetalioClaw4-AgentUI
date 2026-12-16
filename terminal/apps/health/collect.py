"""Export a dated health summary only. Never copy raw CLI diagnostics."""
from datetime import date, timedelta
import json
from pathlib import Path
import re
import subprocess


def obj(value):
    return value if isinstance(value, dict) else {}


def day(value):
    if isinstance(value, str) and re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass


def clock(value):
    if isinstance(value, str):
        match = re.fullmatch(r'(?:[0-9]{4}-[0-9]{2}-[0-9]{2}[ T])?((?:[01][0-9]|2[0-3]):[0-5][0-9])(?::[0-5][0-9])?',value)
        if match:
            return match[1]


def collect(source):
    today = day(obj(source).get('date'))
    if not today:
        raise ValueError('missing date')
    out = {'date': today.isoformat(), 'weekday': '星期' + '一二三四五六日'[today.weekday()]}
    body = obj(source.get('body'))
    if body.get('ok') is not True:
        return out
    steps = obj(body.get('steps'))
    for offset, field, name in ((0,'today','steps'),(1,'yesterday','yesterday')):
        stamp = day(steps.get(field+'_date'))
        value = steps.get(field)
        if stamp == today - timedelta(days=offset) and type(value) is int and 0 <= value <= 2147483647:
            out[name] = value
            out[name+'_date'] = stamp.isoformat()
    sleep = obj(body.get('sleep'))
    minutes = sleep.get('asleep_min')
    if type(minutes) is int and 0 <= minutes <= 1440:
        out['sleep'] = f'{minutes // 60} 小时 {minutes % 60:02} 分'
        start, end = clock(sleep.get('start')), clock(sleep.get('end'))
        if start and end:
            out['period'] = f'{start} - {end}'
        stamp = day(sleep['end'][:10]) if end else None
        if stamp and stamp <= today:
            out['sleep_date'] = stamp.isoformat()
    weight = obj(body.get('weight'))
    stamp, kg = day(weight.get('date')), weight.get('kg')
    if stamp and stamp <= today and type(kg) in (int, float) and 0.1 <= kg <= 999:
        out.update(weight=f'{kg:.1f} kg', weight_date=stamp.isoformat())
    return out


def main():
    try:
        result = subprocess.run([str(Path.home()/'workspace/bin/today'), 'health', '--json'],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, check=True, timeout=9)
        print(json.dumps(collect(json.loads(result.stdout)), ensure_ascii=False, separators=(',', ':'), allow_nan=False))
    except (OSError, ValueError, RecursionError, OverflowError, subprocess.SubprocessError):
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
