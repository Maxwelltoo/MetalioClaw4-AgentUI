import tempfile
import unittest
from pathlib import Path
from pack_assets import body


class Metadata(unittest.TestCase):
    def test_legacy_body_is_unchanged(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            self.assertEqual(body(folder, b'print(1)'), b'print(1)')

    def test_v2_prefix_precedes_script(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            metadata = b'M2\x02\x00\x01\x15action.smart-home'
            packet = body(folder, b'print(1)', metadata)
            self.assertTrue(packet.startswith(metadata + b'print(1)'))

    def test_invalid_metadata_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ValueError):
                body(Path(root), b'print(1)', b'bad')


if __name__ == '__main__':
    unittest.main()
