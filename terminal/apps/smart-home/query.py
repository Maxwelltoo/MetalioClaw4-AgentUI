"""Read-only HA projections for the paired display. No input from the wire."""
from datetime import datetime, timezone, timedelta
import hashlib
import http.client
import ipaddress
import json
import math
import os
import socket
from urllib.parse import urlsplit

# Render on HA so unrelated states, location history and raw attributes stay there.
TEMPLATE = '''{% set ns = namespace(rows=[]) %}
{% for domain in ['light','climate','switch','fan','cover','sensor'] %}
{% for s in states[domain] %}
{% set a = s.attributes %}
{% set cls = a.get('device_class','') %}
{% if domain != 'sensor' or cls in ['temperature','humidity','illuminance','carbon_dioxide','pm25'] %}
{% set ns.rows = ns.rows + [dict(entity=s.entity_id, name=s.name, area=area_id(s.entity_id), room=area_name(s.entity_id), state=s.state, kind=domain, cls=cls, stamp=as_timestamp(s.last_changed)|int, brightness=a.get('brightness'), target=a.get('temperature'), unit=a.get('unit_of_measurement'))] %}
{% endif %}
{% endfor %}
{% endfor %}
{{ ns.rows | to_json }}'''
KINDS = {'light':'灯光','climate':'空调','switch':'开关','fan':'风扇','cover':'窗帘'}
SENSORS = {'temperature':'温度','humidity':'湿度','illuminance':'照度','carbon_dioxide':'二氧化碳','pm25':'PM2.5'}
STATES = {'on':'开启','off':'关闭','cool':'制冷','heat':'制热','dry':'除湿','fan_only':'送风',
          'auto':'自动','heat_cool':'冷暖','open':'已打开','closed':'已关闭','opening':'打开中',
          'closing':'关闭中','unavailable':'离线','unknown':'未知'}
LOCAL = timezone(timedelta(hours=8))


def fetch():
    url = urlsplit(os.environ['HASS_SERVER'])
    if (url.scheme not in ('https','http') or not url.hostname or url.username is not None
            or url.path not in ('','/') or url.query or url.fragment):
        raise ValueError('invalid origin')
    host = url.hostname
    if url.scheme == 'http':
        # Existing local HA installs use plain HTTP. Pin the resolved private address.
        ip = ipaddress.ip_address(socket.gethostbyname(host))
        if not any(ip in ipaddress.ip_network(net) for net in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','127.0.0.0/8')):
            raise ValueError('HTTPS required')
        host = str(ip)
    connection = (http.client.HTTPSConnection if url.scheme=='https' else http.client.HTTPConnection)(host,url.port,timeout=7)
    try:
        connection.request('POST','/api/template',json.dumps({'template':TEMPLATE}),{
            'Host':url.netloc, 'Content-Type':'application/json', 'Authorization':'Bearer '+os.environ['HASS_TOKEN']})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError('template unavailable')
        raw = response.read(512*1024+1)
        if len(raw)>512*1024:
            raise ValueError('response too large')
        return json.loads(raw)
    finally:
        connection.close()


def short(value):
    return hashlib.sha256(value.encode()).hexdigest()[:16]


def clean(value, limit):
    text = ' '.join(str(value or '').split())
    return ''.join(c for c in text if c.isprintable())[:limit]


def number(value):
    try:
        n = float(value)
        if math.isfinite(n) and abs(n)<=1e6:
            return f'{n:.1f}'.removesuffix('.0')
    except (ValueError, TypeError, OverflowError):
        pass
    return None


def describe(row):
    state = row['state']
    if state in ('unavailable','unknown'):
        return STATES[state], False
    kind = row['kind']
    if kind == 'sensor':
        n = number(state)
        unit = {'°C':' C','°F':' F','%':'%','ppm':' ppm','lx':' lx',
                'µg/m³':' ug/m3','μg/m³':' ug/m3','ug/m3':' ug/m3'}.get(row.get('unit'),'')
        return (n+unit, True) if n else ('未知',False)
    if kind == 'light' and state == 'on' and number(row.get('brightness')):
        b = float(row['brightness'])
        if 0<=b<=255:
            return f'开启 {round(b*100/255)}%', True
    value = STATES.get(state,'其他')
    if kind=='climate' and state!='off' and number(row.get('target')):
        value += ' '+number(row['target'])
    return value, True


def project(rows):
    if not isinstance(rows,list):
        raise ValueError('expected list')
    rooms, devices, details, ids = {}, [], [], set()
    for row in rows:
        domain = row['kind']
        kind = SENSORS.get(row['cls']) if domain=='sensor' else KINDS.get(domain)
        if not kind or not row['entity'].startswith(domain+'.'):
            continue
        uid = short(row['entity'])
        if uid in ids:
            raise ValueError('duplicate ID')
        ids.add(uid)
        rid = short(row['area']) if row.get('area') else 'none'
        room = clean(row.get('room'),16) or '未分区'
        name = clean(row.get('name'),38) or kind
        value, online = describe(row)
        group = rooms.setdefault(rid,dict(id=rid,name=room,count=0,online=0))
        group['count'] += 1
        group['online'] += int(online)
        item = dict(id=uid,room=rid,area=room,name=name,kind=kind,value=value,online=online)
        devices.append(item)
        changed = datetime.fromtimestamp(row['stamp'],LOCAL).strftime('%m-%d %H:%M')
        details.append(dict(id=uid,changed=changed))
    ordered = sorted(rooms.values(),key=lambda r:(r['id']=='none',r['name'],r['id']))
    by_room = {room['id']:i for i,room in enumerate(ordered)}
    devices.sort(key=lambda d:(by_room[d['room']],not d['online'],d['kind']!='灯光',d['kind'],d['name'],d['id']))
    return dict(rooms=ordered,devices=devices,detail=details)


def main(overview=False):
    try:
        data = project(fetch())
        if overview:
            data = dict(rooms=len(data['rooms']),total=len(data['devices']),online=sum(r['online'] for r in data['devices']))
        raw = json.dumps(data,ensure_ascii=False,separators=(',',':')).encode()
        if len(raw)+1>131072 or (not overview and sum(map(len,data.values()))>1024):
            raise ValueError('snapshot too large')
        print(raw.decode())
    except (KeyError,ValueError,TypeError,OSError,OverflowError,http.client.HTTPException):
        raise SystemExit('Home Assistant read unavailable') from None


if __name__=='__main__':
    main()
