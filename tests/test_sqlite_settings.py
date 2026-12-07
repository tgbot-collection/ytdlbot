"""Exercise real SQLite persistence across independent processes."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class SQLiteSettings(unittest.TestCase):
    def test_settings_survive_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, DB_DSN=f"sqlite:///{directory}/settings.sqlite", PYTHONPATH="src")
            subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "from database.model import init_user, set_user_settings; "
                    "init_user(42); set_user_settings(42, 'format', 'audio')",
                ],
                env=env,
                check=True,
                capture_output=True,
            )
            subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "from database.model import get_format_settings; assert get_format_settings(42) == 'audio'",
                ],
                env=env,
                check=True,
                capture_output=True,
            )
