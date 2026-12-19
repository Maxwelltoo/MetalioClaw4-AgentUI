import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_catalog import discover, opencode_client


class Catalog(unittest.TestCase):
    def test_discover_only_conventional_executables(self):
        with tempfile.TemporaryDirectory() as td:
            home=Path(td)
            for rel in ('.local/bin/codex-acp', '.opencode/bin/opencode', '.agy/bin/agy'):
                path=home/rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('#!/bin/sh\n')
                path.chmod(stat.S_IRUSR|stat.S_IWUSR|stat.S_IXUSR)
            self.assertEqual(discover(home), {
                'codex':str((home/'.local/bin/codex-acp').resolve()),
                'opencode':str((home/'.opencode/bin/opencode').resolve()),
                'agy':str((home/'.agy/bin/agy').resolve()),
            })

    def test_discover_ignores_data_and_nonexecutables(self):
        with tempfile.TemporaryDirectory() as td:
            home=Path(td)
            (home/'.opencode').mkdir()
            (home/'.opencode/sessions').write_text('secret-looking history')
            (home/'.local/bin').mkdir(parents=True)
            (home/'.local/bin/opencode').write_text('no execute')
            self.assertEqual(discover(home), {})

    def test_opencode_client_isolated_and_rejects_unsafe_endpoint(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'private'
            binary=Path(td)/'opencode'
            binary.write_text('#!/bin/sh\n')
            binary.chmod(stat.S_IRUSR|stat.S_IXUSR)
            c=opencode_client(root,binary,'http://127.0.0.1:1234/v1','demo')
            try:
                self.assertEqual(c.profile,'opencode')
                self.assertEqual(c.argv[-1],'acp')
                self.assertEqual(c.env['HOME'],str(root/'home'))
                self.assertEqual(c.env['OPENCODE_CONFIG_CONTENT'].find('apiKey'),-1)
                self.assertIn('"permission":"deny"',c.env['OPENCODE_CONFIG_CONTENT'])
                self.assertTrue((root/'work').is_dir())
                self.assertEqual(c.cwd,str((root/'work').resolve()))
            finally:
                c.db.close()
            for endpoint in ('https://user@example.com/v1','http://example.com/v1?key=x','http://example.com/v1','file:///tmp/x'):
                with self.assertRaises(ValueError): opencode_client(root,binary,endpoint,'demo')

    def test_model_restricted_to_explicit_metalio(self):
        with tempfile.TemporaryDirectory() as td:
            binary=Path(td)/'opencode';binary.write_text('');binary.chmod(0o700)
            for model in ('openai/gpt-5','opencode/free','metalio/a/b',''):
                with self.assertRaises(ValueError): opencode_client(Path(td)/'root',binary,'http://127.0.0.1:1',model)


if __name__ == '__main__': unittest.main()
