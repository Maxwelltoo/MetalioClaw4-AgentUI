"""Optional Home Assistant light adapter. All targets come from operator configuration."""
import http.client
import json
import os
import re
from urllib.parse import urlsplit


def configure(registry, env=os.environ):
    if not env.get('METALIO_HA_LIGHTS'):
        return
    lights = frozenset(env['METALIO_HA_LIGHTS'].split(','))
    if len(lights) > 24 or not all(re.fullmatch(r'light\.[a-z0-9_]{1,32}', x) for x in lights):
        raise ValueError('invalid light allowlist')
    url = urlsplit(env['METALIO_HA_URL'])
    if not url.hostname or url.username is not None or url.path not in ('', '/') or url.query or url.fragment:
        raise ValueError('invalid Home Assistant origin')
    if url.scheme == 'https':
        connection = http.client.HTTPSConnection
    elif url.scheme == 'http' and url.hostname in ('127.0.0.1', '::1'):
        connection = http.client.HTTPConnection
    else:
        raise ValueError('HTTPS or loopback required')
    token = env['METALIO_HA_TOKEN']
    if not token or not token.isascii() or not token.isprintable():
        raise ValueError('invalid Home Assistant credential')

    def validate(args):
        return set(args) == {'entity','on'} and args['entity'] in lights and type(args['on']) is bool

    def apply(args):
        service = 'turn_on' if args['on'] else 'turn_off'
        conn = connection(url.hostname, url.port, timeout=4)
        try:
            conn.request('POST', '/api/services/light/' + service,
                         json.dumps({'entity_id': args['entity']}),
                         {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
            if conn.getresponse().status != 200:
                raise ValueError('service rejected')
            return {'accepted': True}
        finally:
            conn.close()

    class Snapshot:
        def get(self):
            from sources import pack
            conn = connection(url.hostname, url.port, timeout=5)
            try:
                conn.request('GET', '/api/states', headers={'Authorization': 'Bearer ' + token})
                response = conn.getresponse()
                if response.status != 200:
                    return 1, b''
                raw = response.read(4*1024*1024+1)
                if len(raw) > 4*1024*1024:
                    return 1, b''
                rows = json.loads(raw)
                if not isinstance(rows, list):
                    return 1, b''
                states = {r['entity_id']: r.get('state') for r in rows
                          if isinstance(r, dict) and r.get('entity_id') in lights}
                return 0, pack({'lights': [dict(entity=x, state=states[x] if states.get(x) in ('on','off')
                                               else 'unavailable') for x in sorted(lights)]})
            except (OSError, http.client.HTTPException, ValueError, TypeError, RecursionError):
                return 1, b''
            finally:
                conn.close()

    registry.register('action.smart-home', validate, apply,
                      lambda a: ('ON ' if a['on'] else 'OFF ') + a['entity'], timeout_s=5)
    return Snapshot()
