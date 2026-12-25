"""Check device frames against an isolated card database and synthetic legacy source."""
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import Mock

from card_store import CardStore
from metalio import Service, OK, DENIED


class CardWire(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = CardStore(Path(tmp.name)/'cards.db')
        self.service = Service(bytes(32))
        self.service.enable_cards(self.store)
        self.legacy = Mock(query=None)
        self.legacy.get.return_value = (OK, b'{"summary":"old","rows":[]}')
        self.service.sources[b'cards'] = self.legacy

    def send(self, op, payload, expected=OK):
        header = struct.pack('!BBBBHHB', 1, op, 255, 0, 720, 720, len(payload))
        code, raw = self.service.device((header + payload).ljust(144, b'\0'))
        self.assertEqual(code, expected)
        self.assertLessEqual(len(raw), 128 if op == 10 else 3072)
        return json.loads(raw) if raw else None

    def test_legacy_and_panels(self):
        query = b'cards\0{"view":"panels"}'
        self.assertEqual(self.send(5, query)['count'], 0)
        self.assertEqual(self.send(5, b'cards')['summary'], 'old')
        for bad in (b'"page":true', b'"index":0', b'"page":1,"page":2', b'"x":1'):
            self.send(5, query[:-1] + b',' + bad + b'}', DENIED)
        self.legacy.get.assert_called_once()

    def test_confirm_readback(self):
        root = Path(__file__).resolve().parents[1]/'terminal/examples/a2ui'
        for name in ('demo', 'status'):
            self.store.publish(name, json.loads((root/(name+'.json')).read_bytes()))
        query = b'cards\0{"view":"panels","index":1,"page":1}'
        rev = self.send(5, query)['revision']
        prepare = b'\x05cards' + json.dumps(dict(phase='prepare', args=dict(r=rev,i=2,v=False)), separators=(',', ':')).encode()
        nonce = self.send(10, prepare)['nonce']
        self.assertFalse(self.store.events())
        confirm = b'\x05cards' + json.dumps(dict(phase='confirm',nonce=nonce,client_token=nonce), separators=(',', ':')).encode()
        self.assertEqual(self.send(10, confirm)['status'], 'ok')
        self.send(10, prepare, DENIED)
        self.assertIs(self.send(5, query)['items'][1]['value'], False)
        self.assertEqual(self.send(5, query.replace(b'index":1', b'index":2'))['card'], 'status')
        event, = self.store.events()
        self.assertEqual((event['component'], event['action']), ('power','set_power'))
        self.assertIs(event['value'], False)
        self.legacy.get.assert_not_called()
