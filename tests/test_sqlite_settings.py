"""Exercise migrations and settings using independent SQLite processes."""

import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest


class SQLiteSettings(unittest.TestCase):
    def test_migration_concurrent_writes_and_rollback(self):
        with tempfile.TemporaryDirectory() as directory:
            path = f"{directory}/settings.sqlite"
            env = dict(os.environ, DB_DSN=f"sqlite:///{path}", PYTHONPATH="src")

            def run(code):
                subprocess.run([sys.executable, "-c", code], env=env, check=True, capture_output=True)

            run("from database.model import migrate; migrate(); migrate()")
            with sqlite3.connect(path) as db:
                tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                self.assertEqual(tables, {"chat_settings", "download_usage", "alembic_version"})
            script = "from database.model import set_user_settings; set_user_settings(42, 'format', 'audio')"
            processes = [subprocess.Popen([sys.executable, "-c", script], env=env) for _ in range(6)]
            for process in processes:
                self.assertEqual(process.wait(timeout=30), 0)
            run("""
from database.model import session_manager, Setting, get_format_settings, get_quality_settings, set_user_settings
assert get_format_settings(42) == 'audio' and get_quality_settings(42) == 'high'
assert get_format_settings(99) == 'video'
try:
    with session_manager(write=True) as db:
        db.get(Setting, 42).quality = 'low'
        raise RuntimeError('rollback')
except RuntimeError:
    pass
assert get_quality_settings(42) == 'high'
try:
    set_user_settings(42, 'quality', 'custom')
    raise AssertionError('invalid setting accepted')
except ValueError:
    pass
""")
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM chat_settings").fetchone()[0], 1)
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("UPDATE chat_settings SET quality='custom'")
