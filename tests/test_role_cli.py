"""Role selection must not require a Telegram connection."""

import contextlib
import io
import os
import unittest
from unittest.mock import patch

from main import main, parse_role


class RoleCLI(unittest.TestCase):
    def test_default_and_environment(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(parse_role([]), "bot")
        with patch.dict(os.environ, ROLE="worker"):
            self.assertEqual(parse_role([]), "worker")

    def test_cli_overrides_environment(self):
        with patch.dict(os.environ, ROLE="worker"):
            self.assertEqual(parse_role(["--role", "bot"]), "bot")
        with patch.dict(os.environ, ROLE="invalid"):
            self.assertEqual(parse_role(["--role", "worker"]), "worker")

    def test_invalid_role_is_rejected(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as error:
                parse_role(["--role", "invalid"])
            self.assertEqual(error.exception.code, 2)
            with patch.dict(os.environ, ROLE="invalid"), self.assertRaises(SystemExit):
                parse_role([])

    def test_help_does_not_validate_credentials_or_start_app(self):
        with contextlib.redirect_stdout(io.StringIO()), patch("main.validate_config") as validate:
            with self.assertRaises(SystemExit) as error:
                main(["--help"])
        self.assertEqual(error.exception.code, 0)
        validate.assert_not_called()

    def test_selected_role_is_propagated_before_bot_start(self):
        with (
            patch.dict(os.environ, ROLE="worker"),
            patch("main.validate_config"),
            patch("main.runpy.run_module") as run,
        ):
            main(["--role", "bot"])
            self.assertEqual(os.environ["ROLE"], "bot")
            run.assert_called_once_with("bot", run_name="__main__")

    def test_worker_selection_does_not_run_bot(self):
        with (
            patch.dict(os.environ, ROLE="bot"),
            patch("main.validate_config"),
            patch("main.runpy.run_module") as run,
            patch("worker_runtime.start") as start,
            patch("worker_runtime.stop") as stop,
            patch("routing.Heartbeat") as heartbeat,
            patch("health.start_monitor"),
            patch("queue_tasks.celery_app.worker_main") as worker,
        ):
            main(["--role", "worker"])
            self.assertEqual(os.environ["ROLE"], "worker")
            run.assert_not_called()
            start.assert_called_once()
            worker.assert_called_once()
            stop.assert_called_once()
            heartbeat.return_value.stop.assert_called_once()
