"""Mode selection and client creation must not log in to Telegram."""

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from main import main, parse_args, run_bot


class ModeCLI(unittest.TestCase):
    def test_default_and_environment(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(parse_args([]).mode, "bot")
        with patch.dict(os.environ, MODE="worker"):
            self.assertEqual(parse_args([]).mode, "worker")

    def test_cli_overrides_environment(self):
        with patch.dict(os.environ, MODE="worker"):
            self.assertEqual(parse_args(["--mode", "bot"]).mode, "bot")
        with patch.dict(os.environ, MODE="invalid"):
            self.assertEqual(parse_args(["--mode", "worker"]).mode, "worker")

    def test_invalid_or_removed_arguments_are_rejected(self):
        with contextlib.redirect_stderr(io.StringIO()):
            for args in (["--mode", "invalid"], ["--role", "bot"], ["--session-name", "other"]):
                with self.subTest(args=args), self.assertRaises(SystemExit) as error:
                    parse_args(args)
                self.assertEqual(error.exception.code, 2)
            with patch.dict(os.environ, MODE="invalid"), self.assertRaises(SystemExit):
                parse_args([])

    def test_help_does_not_validate_credentials_or_start_app(self):
        with contextlib.redirect_stdout(io.StringIO()), patch("main.validate_config") as validate:
            with self.assertRaises(SystemExit) as error:
                main(["--help"])
        self.assertEqual(error.exception.code, 0)
        validate.assert_not_called()

    def test_bot_branch(self):
        with patch.dict(os.environ, MODE="worker"), patch("main.validate_config"), patch("main.run_bot") as bot:
            main(["--mode", "bot"])
            self.assertEqual(os.environ["MODE"], "bot")
            bot.assert_called_once()

    def test_bot_client_name_is_inferred_from_mode(self):
        client = Mock()
        with tempfile.TemporaryDirectory() as root:
            client.workdir = Path(root)
            with (
                patch("main.create_app", return_value=client) as create,
                patch("main.migrate"),
                patch("main.idle"),
                patch("usage.start_collector", return_value=(Mock(), Mock())),
                patch("health.start_monitor"),
                patch.dict(os.environ, BOT_SESSION_NAME="ignored"),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                run_bot()
            create.assert_called_once_with("bot")
            self.assertEqual(client.on_message.call_count, 11)
            self.assertEqual(client.on_callback_query.call_count, 2)
            client.start.assert_called_once()
            client.set_bot_commands.assert_called_once()
            client.stop.assert_called_once()

    def test_worker_branch_does_not_create_bot_client(self):
        with (
            patch.dict(os.environ, MODE="bot"),
            patch("main.validate_config"),
            patch("main.create_app") as create,
            patch("main.run_bot") as bot,
            patch("worker_runtime.start") as start,
            patch("worker_runtime.stop") as stop,
            patch("routing.Heartbeat") as heartbeat,
            patch("health.start_monitor"),
            patch("queue_tasks.celery_app.worker_main") as worker,
        ):
            os.environ.pop("WORKER_CONCURRENCY", None)
            main(["--mode", "worker"])
            self.assertEqual(os.environ["MODE"], "worker")
            bot.assert_not_called()
            create.assert_not_called()
            start.assert_called_once()
            args = worker.call_args.args[0]
            self.assertIn("--pool=threads", args)
            self.assertIn("--concurrency=2", args)
            stop.assert_called_once()
            heartbeat.return_value.stop.assert_called_once()
