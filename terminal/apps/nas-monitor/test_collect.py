import json
import unittest
from unittest.mock import patch

import collect


class ContainerCollect(unittest.TestCase):
    @patch('collect.lines')
    def test_bounded_container_entities(self, lines):
        lines.side_effect = [
            ['alpha\trunning\tUp 2 hours', 'beta\texited\tExited (1) 4 minutes ago'] +
            [f'c{i}\trunning\tUp' for i in range(30)],
            [],
        ]
        with patch('collect.time.sleep'), patch('collect.os.path.ismount', return_value=False):
            data = collect.sample()
        self.assertEqual(len(data['containers']), 24)
        self.assertEqual(data['containers'][0], {'name': 'alpha', 'state': 'running', 'status': 'Up 2 hours'})
        self.assertEqual(data['containers'][1]['state'], 'exited')

    @patch('collect.lines', return_value=None)
    def test_missing_docker_is_empty_list(self, lines):
        with patch('collect.time.sleep'), patch('collect.os.path.ismount', return_value=False):
            data = collect.sample()
        self.assertEqual(data['containers'], [])
        self.assertNotIn('container_count', data)

    @patch('collect.lines')
    def test_payload_budget(self, lines):
        lines.side_effect = [[str(i)+'x'*40+'\trunning\t'+'y'*64 for i in range(28)], []]
        with patch('collect.time.sleep'):
            data = collect.sample()
        self.assertEqual(data['container_count'], 28)
        self.assertEqual(len(data['containers']), 24)
        self.assertLessEqual(len(json.dumps(data, separators=(',', ':')).encode()), 3072)


if __name__ == '__main__':
    unittest.main()
