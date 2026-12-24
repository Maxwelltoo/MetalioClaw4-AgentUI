"""Exercise the persistent store through its real registry, with a fake catalog."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from actions import ActionError, ActionRegistry
from card_store import CardStore
from sources import pack


def projection(title='测试'):
    return dict(summary=title, rows=[
        dict(id='sound', kind='slider', label='声音', action='setSound', value=35),
        dict(id='state', kind='switch', label='电源', action='setState', value=True),
        dict(id='mode', kind='selector', label='音效', options=['音乐', '人声'], action='setMode', value=1),
        dict(id='done', kind='button', label='确定', action='submit'),
        dict(id='battery', kind='progress', label='电量', value=72),
        dict(id='note', kind='text', label='状态'),
        dict(id='reload', kind='refresh', label='刷新', action='refresh'),
        dict(id='info', kind='card', label='卡片')])


class Cards(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'private/cards.sqlite3'
        self.store = CardStore(self.path)
        self.catalog = Mock(project=lambda doc: doc)
        modules = patch.dict(sys.modules, card_catalog=self.catalog)
        modules.start()
        self.addCleanup(modules.stop)
        self.actions = self.registry()

    def registry(self):
        reg = ActionRegistry()
        CardStore(self.path).register(reg)
        return reg

    def prepare(self, index, value, registry=None, rev=None):
        args = dict(r=rev or self.store.panel()['revision'], i=index, v=value)
        return (registry or self.actions).prepare('action.cards', args)['nonce']

    def confirm(self, nonce, token='test-id-1', registry=None):
        return (registry or self.actions).confirm('action.cards', nonce, token)

    def test_private_lazy_persistent(self):
        self.assertFalse(self.path.exists())
        self.assertEqual(self.store.panel()['revision'], 'empty')
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.path.parent.stat().st_mode & 0o777, 0o700)
        meta = self.store.publish('a', projection())
        self.assertEqual(CardStore(self.path).list(), [meta])
        self.assertRegex(meta['revision'], '^[0-9a-f]{16}$')
        self.path.chmod(0o644)
        self.assertRaises(PermissionError, self.store.list)
        self.path.chmod(0o600)
        self.path.parent.chmod(0o777)
        self.assertRaises(PermissionError, self.store.list)
        self.path.parent.chmod(0o700)
        other = self.path.with_suffix('.link')
        other.symlink_to(self.path)
        self.assertRaises(PermissionError, CardStore(other).panel)
        os.link(self.path, self.path.with_suffix('.hard'))
        self.assertRaises(PermissionError, self.store.list)

    def test_pages_stable_order_and_budget(self):
        for name in ('a', 'b'):
            self.store.publish(name, projection())
        self.assertNotEqual(*[c['revision'] for c in self.store.list()])
        self.store.publish('a', projection('更新'))
        self.assertEqual([m['card'] for m in self.store.list()], ['a', 'b'])
        for page, size in enumerate((3, 3, 2), 1):
            data = self.store.panel(2, page)
            self.assertEqual((data['total'], data['pages'], data['count'], data['page']), (size, 3, 2, page))
            self.assertEqual(data['items'], projection()['rows'][(page-1)*3:page*3])
            self.assertLessEqual(len(pack(data)), 3072)
        self.assertEqual(self.store.panel(0, 3), self.store.panel())
        self.assertEqual(self.store.panel(2, 4), self.store.panel(2))
        self.assertTrue(self.store.remove('a'))
        self.assertFalse(self.store.remove('a'))
        self.assertEqual(self.store.panel()['card'], 'b')
        self.store.remove('b')
        empty = self.store.panel()
        self.assertEqual((empty['count'], empty['items'], empty['total']), (0, [], 0))

    def test_invalid_publish_retains_prior_card(self):
        meta = self.store.publish('a', projection())
        for slug in ('../a', 'A', '', 'x\0', 'a' * 32, True):
            self.assertRaises(ValueError, self.store.publish, slug, projection())
            self.assertRaises(ValueError, self.store.remove, slug)
        for ttl in (-1, 1.5, True, 31536001):
            self.assertRaises(ValueError, self.store.publish, 'a', projection(), ttl)
        doc = projection()
        doc['rows'][-1]['label'] = 'x' * 513
        self.assertRaises(ValueError, self.store.publish, 'a', doc)
        doc['rows'] *= 2
        self.assertRaises(ValueError, self.store.publish, 'a', doc)
        self.catalog.project = Mock(side_effect=ValueError('rejected'))
        self.assertRaises(ValueError, self.store.publish, 'a', {})
        self.assertEqual(self.store.list(), [meta])

    def test_type_and_identity_checks(self):
        rev = self.store.publish('a', projection())['revision']
        for index, value in [(1, True), (1, 101), (1, -1), (2, 1), (3, 0), (3, 3), (3, True),
                             (4, False), (4, 1), (5, 42), (6, True), (7, True), (8, 'text'),
                             (9, True), (13, True), (0, False), (True, 1)]:
            with self.subTest(index=index, value=value):
                self.assertRaises(ActionError, self.prepare, index, value)
        for args in [dict(r=rev,i=1,v=1,action='override'), dict(r=rev,i=1),
                     dict(r='f'*15,i=1,v=1), dict(r='x\' OR 1=1',i=1,v=1)]:
            self.assertRaises(ActionError, self.actions.prepare, 'action.cards', args)
        self.assertEqual(self.store.events(), [])

    def test_confirm_readback_cursor_replay(self):
        original = self.store.publish('a', projection())
        self.store.publish('b', projection())
        for index, value in enumerate((0, False, 2, True), 1):
            old = self.store.panel()['revision']
            nonce = self.prepare(index, value)
            self.assertEqual(len(self.store.events()), index-1)
            result = self.confirm(nonce, 'test-id-'+str(index))
            self.assertEqual(result['status'], 'ok')
            self.assertNotEqual(result['revision'], old)
            self.assertEqual(self.store.panel()['revision'], result['revision'])
            self.assertRaises(ActionError, self.confirm, nonce, 'test-id-'+str(index))
            self.assertRaises(ActionError, self.prepare, index, value, rev=old)
            event, = self.store.events(after=index-1, slug='a')
            self.assertEqual(event['id'], result['event'])
            self.assertEqual(event['revision'], old)
            self.assertEqual(event['component'], projection()['rows'][index-1]['id'])
            self.assertEqual(event['action'], projection()['rows'][index-1]['action'])
            self.assertIs(event['value'], value)
        self.assertEqual([e['id'] for e in self.store.events(1, 2)], [2, 3])
        self.assertEqual(self.store.events(slug='b'), [])
        self.assertEqual(self.store.publish('a', projection())['revision'], result['revision'])
        self.assertNotEqual(original['revision'], result['revision'])
        self.assertEqual([r['value'] for r in self.store.panel()['items']], [0, False, 2])
        self.assertNotIn('value', self.store.panel(page=2)['items'][0])
        self.store.remove('a')
        self.assertEqual(len(CardStore(self.path).events()), 4)
        for after, limit in [(-1, 1), (2**63, 1), (True, 1), (0, 0), (0, 101)]:
            self.assertRaises(ValueError, self.store.events, after, limit)

    def test_expiry_and_replacement_rechecked_at_confirm(self):
        with patch('card_store.time.time', return_value=1000) as clock:
            original = self.store.publish('a', projection(), 10)
            nonce = self.prepare(4, True)
            clock.return_value = 1005
            renewed = self.store.publish('a', projection(), 10)
            self.assertEqual(renewed['revision'], original['revision'])
            self.assertEqual(renewed['expires_at'], 1015)
            clock.return_value = 1015
            self.assertEqual(self.store.list(), [])
            self.assertEqual(self.store.panel()['count'], 0)
            self.assertRaises(ActionError, self.prepare, 4, True, rev=original['revision'])
            self.assertRaises(ActionError, self.confirm, nonce)
            fresh = self.store.publish('a', projection(), 10)
            self.assertNotEqual(original['revision'], fresh['revision'])
            nonce = self.prepare(4, True)
            self.store.publish('a', projection('新'))
            self.assertRaises(ActionError, self.confirm, nonce, 'test-id-2')
            nonce = self.prepare(4, True)
            self.store.remove('a')
            self.assertRaises(ActionError, self.confirm, nonce, 'test-id-3')
            self.assertEqual(self.store.events(), [])

    def test_two_registries_one_revision(self):
        with ThreadPoolExecutor(8) as pool:
            versions = list(pool.map(lambda _: CardStore(self.path).publish('a', projection())['revision'], range(12)))
            self.assertEqual(len(set(versions)), 1)
            regs = [self.registry() for _ in range(8)]
            pending = [(reg, self.prepare(1, i, reg)) for i, reg in enumerate(regs)]
            def submit(item):
                try:
                    return self.confirm(item[1], registry=item[0])['status']
                except ActionError:
                    return 'denied'
            self.assertEqual(list(pool.map(submit, pending)).count('ok'), 1)
        event, = self.store.events()
        self.assertEqual(self.store.panel()['items'][0]['value'], event['value'])

    def test_rolled_back_event_on_failed_write(self):
        self.store.publish('a', projection())
        before = self.store.panel()
        nonce = self.prepare(1, 88)
        db = sqlite3.connect(self.path)
        try:
            db.execute("CREATE TRIGGER fail BEFORE UPDATE ON cards BEGIN SELECT RAISE(ABORT,'failed'); END")
        finally:
            db.close()
        self.assertRaises(ActionError, self.confirm, nonce)
        self.assertEqual(self.store.events(), [])
        self.assertEqual(self.store.panel(), before)

    def test_summary_size(self):
        doc = projection()
        doc['rows'][2].update(label='🔈'*8, options=['🔈'*4, '小'])
        self.store.publish('a', doc)
        reply = self.actions.prepare('action.cards', dict(r=self.store.panel()['revision'], i=3, v=1))
        self.assertLessEqual(len(json.dumps(reply, ensure_ascii=False, separators=(',', ':')).encode()), 128)
