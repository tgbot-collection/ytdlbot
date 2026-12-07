"""Exercise real SQLite persistence across independent processes."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class SQLiteSettings(unittest.TestCase):
    def test_concurrent_writes_and_rollback_preserve_legacy_data(self):
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, DB_DSN=f"sqlite:///{directory}/settings.sqlite", PYTHONPATH="src")
            setup = (
                "from database.model import init_user, session_manager, User, Payment; "
                "init_user(42); "
                "s = session_manager(write=True); db = s.__enter__(); "
                "u = db.query(User).filter_by(user_id=42).one(); u.free = 7; u.paid = 9; "
                "db.add(Payment(user_id=u.id, method='legacy', amount=1, status='completed')); "
                "s.__exit__(None, None, None)"
            )
            subprocess.run([sys.executable, "-c", setup], env=env, check=True, capture_output=True)
            script = (
                "from database.model import init_user, set_user_settings; "
                "init_user(42); set_user_settings(42, 'format', 'audio')"
            )
            processes = [subprocess.Popen([sys.executable, "-c", script], env=env) for _ in range(6)]
            for process in processes:
                self.assertEqual(process.wait(timeout=30), 0)
            verify = """
from database.model import session_manager, User, Setting, Payment
try:
    with session_manager(write=True) as db:
        db.query(User).filter_by(user_id=42).one().free = 100
        raise RuntimeError('rollback')
except RuntimeError:
    pass
with session_manager() as db:
    user = db.query(User).filter_by(user_id=42).one()
    assert (user.free, user.paid) == (7, 9)
    assert db.query(Payment).filter_by(user_id=user.id, method='legacy').count() == 1
    settings = db.query(Setting).filter_by(user_id=user.id).all()
    assert len(settings) == 1 and settings[0].format == 'audio'
"""
            subprocess.run([sys.executable, "-c", verify], env=env, check=True, capture_output=True)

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
