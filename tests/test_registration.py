import tempfile
import unittest
from pathlib import Path

import register


class RegisterTest(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.toml"
            for initial in [
                b"",
                b'[mcp_servers.demo]\ncommand="example" # keep this\n',
                b'model="a"',
            ]:
                config.write_bytes(initial)
                register.register(config)
                self.assertEqual(register.register(config), "already registered")
                self.assertEqual(config.read_bytes(), initial + register.SECTION)
                register.register(config, True)
                self.assertEqual(config.read_bytes(), initial)

    def test_preexisting(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.toml"
            before = b'[mcp_servers.skydive]\ncommand="different"\n'
            config.write_bytes(before)
            for remove in [False, True]:
                with self.assertRaises(ValueError):
                    register.register(config, remove)
                self.assertEqual(config.read_bytes(), before)
