import json
import secrets
import struct
import unittest
import metalio


class ActionService(unittest.TestCase):
    def test_device_action_round_trip(self):
        service = metalio.Service(secrets.token_bytes(32))
        service.actions.register('action.smart-home', lambda a: a.get('entity') == 'light.kitchen',
                                lambda a: {'entity': a['entity'], 'state': 'on'}, '打开厨房灯')

        def request(value):
            payload = json.dumps(value, separators=(',', ':')).encode()
            frame = struct.pack('!BBBBHHB', 1, 10, 80, 0, 720, 720, len(payload)) + payload
            return service.device(frame.ljust(144, b'\0'))

        status, raw = request({'phase': 'prepare', 'name': 'action.smart-home',
                               'args': {'entity': 'light.kitchen'}, 'uid': 'inbox'})
        self.assertEqual(status, metalio.OK)
        prepared = json.loads(raw)
        status, raw = request({'phase': 'confirm', 'name': 'action.smart-home',
                               'nonce': prepared['nonce'], 'client_token': 'token-1234', 'uid': 'inbox'})
        self.assertEqual(status, metalio.OK)
        self.assertEqual(json.loads(raw)['state'], 'on')

    def test_undeclared_action_is_denied(self):
        service = metalio.Service(secrets.token_bytes(32))
        payload = b'{"phase":"prepare","name":"action.any","args":{}}'
        frame = struct.pack('!BBBBHHB', 1, 10, 80, 0, 720, 720, len(payload)) + payload
        self.assertEqual(service.device(frame.ljust(144, b'\0'))[0], metalio.DENIED)


if __name__ == '__main__':
    unittest.main()
