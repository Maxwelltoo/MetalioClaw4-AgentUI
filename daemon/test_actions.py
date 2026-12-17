import unittest
from actions import ActionError, ActionRegistry


class Actions(unittest.TestCase):
    def setUp(self):
        self.now = [100.0]
        self.r = ActionRegistry(lambda: self.now[0])
        self.calls = []
        self.r.register('action.smart-home', lambda a: a.get('entity') == 'light.kitchen',
                        lambda a: self.calls.append(a) or {'entity': a['entity'], 'state': 'on'},
                        '打开厨房灯')

    def test_prepare_confirm_and_replay(self):
        p = self.r.prepare('action.smart-home', '{"entity":"light.kitchen"}', 'app')
        self.assertEqual(p['status'], 'prepare')
        result = self.r.confirm('action.smart-home', p['nonce'], 'client-1234', 'app')
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(len(self.calls), 1)
        with self.assertRaisesRegex(ActionError, 'replayed'):
            self.r.confirm('action.smart-home', p['nonce'], 'client-1234', 'app')

    def test_wrong_uid_and_expiry(self):
        p = self.r.prepare('action.smart-home', '{"entity":"light.kitchen"}', 'app')
        with self.assertRaisesRegex(ActionError, 'denied'):
            self.r.confirm('action.smart-home', p['nonce'], 'client-5678', 'other')
        self.now[0] += 31
        with self.assertRaisesRegex(ActionError, 'denied'):
            self.r.confirm('action.smart-home', p['nonce'], 'client-5678', 'app')

    def test_rejects_unregistered_or_invalid_parameters(self):
        with self.assertRaisesRegex(ActionError, 'denied'):
            self.r.prepare('action.unknown', '{}')
        with self.assertRaisesRegex(ActionError, 'invalid_argument'):
            self.r.prepare('action.smart-home', '[]')
        with self.assertRaisesRegex(ActionError, 'denied'):
            self.r.prepare('action.smart-home', '{"entity":"light.bedroom"}')
        with self.assertRaisesRegex(ActionError, 'invalid_argument'):
            self.r.prepare('action.smart-home', '{"entity":"' + ('x' * 100) + '"}')

    def test_timeout_is_mapped(self):
        self.r.register('action.timeout', lambda a: True, lambda a: (_ for _ in ()).throw(TimeoutError()), '等待')
        p = self.r.prepare('action.timeout', '{}')
        with self.assertRaisesRegex(ActionError, 'timeout'):
            self.r.confirm('action.timeout', p['nonce'], 'client-9999')


if __name__ == '__main__':
    unittest.main()
