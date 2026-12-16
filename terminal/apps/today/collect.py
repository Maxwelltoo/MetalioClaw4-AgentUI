"""A seven-day weather projection. Keep all private events and location off the wire."""
from datetime import date, datetime, timedelta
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


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def words(value, limit):
    if isinstance(value, str) and re.fullmatch(r'[一-鿿（）() ·]{1,%d}' % limit, value.strip()):
        return value.strip()


def calendar(out, source, today):
    if source.get('date') != today.isoformat():
        return
    dates = obj(source.get('dates'))
    through = day(dates.get('holiday_valid_through'))
    if dates.get('expired') is True or (through and through < today):
        out['calendar'] = '日历已过期'
    elif dates.get('ok') is True and through and dates.get('expired') is False:
        kind = words(dates.get('day_type'), 12) or words(source.get('day_type'), 12)
        if kind:
            out['calendar'] = kind


def forecast(item, target, offset):
    label = ('今天','明天')[offset] if offset < 2 else '周' + '一二三四五六日'[target.weekday()]
    result = {'date': target.isoformat(), 'label': label}
    for key, name in (('day_text','sky'),('night_text','night')):
        sky = words(item.get(key), 8)
        if sky:
            result[name] = sky
    low, high = item.get('low'), item.get('high')
    if integer(low, -99, 99) and integer(high, low, 99):
        result['temp'] = f'{low} ~ {high} C'
    for key, name, limit in (('uv', 'uv', 50), ('humidity_pct', 'humidity', 100)):
        if integer(item.get(key), 0, limit):
            result[name] = item[key]
    mm = item.get('precip_mm')
    if type(mm) in (int,float) and 0 <= mm <= 9999:
        result['rain'] = f'{mm:.1f} mm'
    return result


def collect(source, date_source=None):
    today = day(obj(source).get('date'))
    if not today:
        raise ValueError('missing date')
    out = {'date': today.isoformat(), 'weekday': '星期' + '一二三四五六日'[today.weekday()]}
    calendar(out, obj(date_source) if date_source is not None else source, today)
    weather = obj(source.get('weather'))
    days = weather.get('days')
    if weather.get('ok') is not True or not isinstance(days, list):
        return out
    stamp = weather.get('updated')
    if isinstance(stamp, str) and ('T' in stamp or ' ' in stamp):
        try:
            updated = datetime.fromisoformat(stamp)
        except ValueError:
            pass
        else:
            out['updated'] = updated.isoformat(timespec='minutes')[:16].replace('T', ' ')
    # Use the actual date key, so gaps and out-of-order entries do not shift labels.
    index = {day(d.get('date')): d for d in map(obj, days)}
    out['days'] = []
    for offset in range(7):
        target = today + timedelta(days=offset)
        out['days'].append(forecast(index.get(target, {}), target, offset))
    return out


def command(section, timeout):
    result = subprocess.run([str(Path.home()/'workspace/bin/today'), section, '--json'],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, check=True, timeout=timeout)
    return json.loads(result.stdout)


def main():
    errors = (OSError, ValueError, RecursionError, OverflowError, subprocess.SubprocessError)
    try:
        weather = command('weather', 8)
        try:
            dates = command('date', 2)
        except errors:
            dates = {}
        data = collect(weather, dates)
        print(json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False))
    except errors:
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
