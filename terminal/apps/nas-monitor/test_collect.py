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


if __name__ == '__main__':
    unittest.main()
