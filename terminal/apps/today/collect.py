"""Read one Today snapshot. Never forward command diagnostics or personal events."""
import json
from datetime import date, datetime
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


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def words(value, limit):
    if isinstance(value, str) and re.fullmatch(r'[一-鿿（）() ·]{1,%d}' % limit, value.strip()):
        return value.strip()


def calendar(out, source, today):
    dates = obj(source.get('dates'))
    through = day(dates.get('holiday_valid_through'))
    if dates.get('expired') is True or (through and through < today):
        out['calendar'] = '日历已过期'
    elif dates.get('ok') is True and through and dates.get('expired') is False:
        kind = words(dates.get('day_type'), 12) or words(source.get('day_type'), 12)
        if kind:
            out['calendar'] = kind


def forecast(out, weather, today):
    days = weather.get('days')
    if weather.get('ok') is not True or not isinstance(days, list):
        return
    stamp = weather.get('updated')
    if isinstance(stamp, str):
        try:
            updated = datetime.fromisoformat(stamp)
        except ValueError:
            pass
        else:
            if 'T' in stamp or ' ' in stamp:
                out['updated'] = updated.isoformat(timespec='minutes')[:16].replace('T', ' ')
    for item in map(obj, days):
        target = day(item.get('date'))
        if not target or (target - today).days not in (0, 1):
            continue
        sky = words(item.get('day_text'), 7)
        low, high = item.get('low'), item.get('high')
        temp = None
        if integer(low, -99, 99) and integer(high, low, 99):
            temp = f'{low} ~ {high} C'
        if sky or temp:
            out['weather' if target == today else 'tomorrow'] = '   '.join(filter(None, (sky, temp)))


def health(out, body, today):
    if body.get('ok') is not True:
        return
    steps = obj(body.get('steps'))
    candidates = []
    for key in ('today', 'yesterday'):
        stamp = day(steps.get(key + '_date'))
        count = steps.get(key)
        if stamp and stamp <= today and integer(count, 0, 2147483647):
            candidates.append((stamp, count))
    if candidates:
        stamp, count = max(candidates, key=lambda pair: pair[0])
        out.update(steps=count, steps_date=stamp.isoformat())
    weight = obj(body.get('weight'))
    stamp, kg = day(weight.get('date')), weight.get('kg')
    if stamp and stamp <= today and type(kg) in (int, float) and 0.1 <= kg <= 999:
        out.update(weight=f'{kg:.1f} kg', weight_date=stamp.isoformat())
    sleep = obj(body.get('sleep'))
    minutes = sleep.get('asleep_min')
    if integer(minutes, 0, 1440):
        out['sleep'] = f'{minutes // 60} 小时 {minutes % 60:02} 分'
        end = sleep.get('end')
        stamp = day(end[:10]) if isinstance(end, str) else None
        if stamp and stamp <= today:
            out['sleep_date'] = stamp.isoformat()


def collect(source):
    today = day(obj(source).get('date'))
    if not today:
        raise ValueError('missing date')
    out = {'date': today.isoformat(), 'weekday': '星期' + '一二三四五六日'[today.weekday()]}
    calendar(out, source, today)
    forecast(out, obj(source.get('weather')), today)
    health(out, obj(source.get('body')), today)
    return out


def main():
    try:
        result = subprocess.run([str(Path.home() / 'workspace/bin/today'), '--json'],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, check=True, timeout=9)
        data = collect(json.loads(result.stdout.decode('utf-8')))
        print(json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False))
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError):
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
