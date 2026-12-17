import json
import secrets
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer

from actions import ActionError, ActionRegistry
from home_actions import configure
import metalio


class Controls(unittest.TestCase):
    def test_loopback(self):
        calls = []
        secret = secrets.token_hex(16)
        class Mock(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path != '/api/states' or self.headers.get('Authorization') != 'Bearer ' + secret:
                    self.send_error(403)
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps([dict(entity_id='light.demo', state='off', attributes={'hidden':1}),
                                             dict(entity_id='light.other',state='on')]).encode())

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                calls.append((self.path, body, self.headers.get('Authorization') == 'Bearer ' + secret))
                self.send_response(200)
                self.end_headers()

        server = HTTPServer(('127.0.0.1', 0), Mock)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        service = metalio.Service(secrets.token_bytes(32))
        def send(value):
            payload = b'\x0asmart-home' + json.dumps(value, separators=(',', ':')).encode()
            self.assertLessEqual(len(payload), 128)
            return service.device((bytes([1,10,80,0,2,208,2,208,len(payload)]) + payload).ljust(144, b'\0'))

        prepare = dict(phase='prepare', args=dict(entity='light.demo', on=True))
        self.assertEqual(send(prepare)[0], metalio.DENIED)
        service.sources[b'home-lights'] = configure(service.actions, dict(METALIO_HA_LIGHTS='light.demo', METALIO_HA_TOKEN=secret,
                                        METALIO_HA_URL=f'http://127.0.0.1:{server.server_port}'))
        frame = (bytes([1,5,80,0,2,208,2,208,11])+b'home-lights').ljust(144,b'\0')
        status, raw = service.device(frame)
        self.assertEqual(status, metalio.OK)
        self.assertEqual(json.loads(raw), {'lights':[{'entity':'light.demo','state':'off'}]})
        for invalid in [dict(entity='light.other'), dict(on=1), dict(service='toggle'), dict(on=[] )]:
            self.assertEqual(send(dict(phase='prepare', args=prepare['args'] | invalid))[0], metalio.DENIED)
        for on in (True, False):
            prepare['args']['on'] = on
            status, raw = send(prepare)
            self.assertEqual(status, metalio.OK)
            reply = json.loads(raw)
            self.assertEqual(reply['summary'], ('ON ' if on else 'OFF ') + 'light.demo')
            self.assertEqual(len(calls), int(not on))
            confirm = dict(phase='confirm', nonce=reply['nonce'], client_token=secrets.token_hex(6))
            with ThreadPoolExecutor(8) as pool:
                statuses = [json.loads(raw)['status'] for _,raw in pool.map(send,[confirm]*8)]
            self.assertEqual(statuses.count('ok'), 1)
            self.assertEqual(statuses.count('replayed'), 7)
        self.assertEqual(calls, [('/api/services/light/turn_'+v, {'entity_id':'light.demo'}, True) for v in ('on','off')])

    def test_deadline(self):
        r = ActionRegistry()
        gate = threading.Event()
        self.addCleanup(gate.set)
        r.register('action.test', lambda a: True, lambda a: gate.wait(5), 'test', timeout_s=1)
        nonce = r.prepare('action.test', {})['nonce']
        with self.assertRaisesRegex(ActionError, 'timeout'):
            r.confirm('action.test', nonce, 'client-001')
        with self.assertRaisesRegex(ActionError, 'replayed'):
            r.confirm('action.test', nonce, 'client-001')
        with self.assertRaisesRegex(ActionError, 'busy'):
            r.confirm('action.test', r.prepare('action.test', {})['nonce'], 'client-002')

    def test_strict_arguments(self):
        r = ActionRegistry()
        r.register('action.test', lambda a: True, lambda a: {'status':'fake'}, 'test')
        for bad in ['{"a":1,"a":2}', '{"a":NaN}', '{"a":{}}', '{"x":2147483648}']:
            with self.assertRaises(ActionError):
                r.prepare('action.test', bad)
        with self.assertRaisesRegex(ActionError, 'unavailable'):
            r.confirm('action.test', r.prepare('action.test', {})['nonce'], 'client-003')
