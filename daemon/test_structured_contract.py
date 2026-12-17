import json
import math
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
from sources import pack


class StructuredContractTest(unittest.TestCase):
    def test_nested_objects_and_arrays_are_supported(self):
        raw = pack({'entities': [{'id': 'light.kitchen', 'state': 'on'}], 'meta': {'count': 1}})
        self.assertEqual(json.loads(raw)['entities'][0]['state'], 'on')

    def test_limits_match_documented_contract(self):
        self.assertRaises(ValueError, pack, {'entities': list(range(33))})
        self.assertRaises(ValueError, pack, {'value': 'x' * 513})
        self.assertRaises(ValueError, pack, {'value': float('nan')})
        self.assertRaises(ValueError, pack, {'value': 2**31})
        self.assertRaises(ValueError, pack, {'é': 1})

    def test_nested_depth_and_payload_limits(self):
        value = 1
        for _ in range(6):
            value = {'child': value}
        self.assertRaises(ValueError, pack, value)
        self.assertRaises(ValueError, pack, {'items': ['x' * 512] * 7})


if __name__ == '__main__':
    unittest.main()
