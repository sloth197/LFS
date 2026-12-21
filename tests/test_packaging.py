import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import runtime


class PackagingTests(unittest.TestCase):
    def test_installed_state_is_created_and_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            resources = root / "resources"; resources.mkdir()
            (resources / "default_config.json").write_text('{"cache_dir":"data/text_cache"}', encoding="utf-8")
            state = root / "profile"
            with patch.multiple(runtime, FROZEN=True, STATE=state, RESOURCES=resources):
                runtime.initialize()
                config = state / "config.json"
                self.assertEqual(json.loads(config.read_text(encoding="utf-8"))["cache_dir"], str(state / "data" / "text_cache"))
                config.write_text('{"custom":true}', encoding="utf-8")
                runtime.initialize()
                self.assertEqual(json.loads(config.read_text(encoding="utf-8")), {"custom": True})

    def test_installed_cli_uses_bundled_executable(self):
        with patch.multiple(runtime, FROZEN=True, INSTALL=Path("installed")):
            self.assertEqual(runtime.cli_command(["queue", "list"]),
                             [str(Path("installed") / "LFS-cli.exe"), "queue", "list"])
