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
    if not all(re.fullmatch(r'light\.[a-z0-9_]{1,32}', x) for x in lights):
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

    registry.register('action.smart-home', validate, apply,
                      lambda a: ('ON ' if a['on'] else 'OFF ') + a['entity'], timeout_s=5)
