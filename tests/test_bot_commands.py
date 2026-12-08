"""Command synchronization and lifecycle without a Telegram connection."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from pyrogram import types
from main import run_bot, sync_bot_commands


class BotCommands(unittest.TestCase):
    def test_complete_english_default_menu(self):
        client = Mock()
        sync_bot_commands(client)
        args, kwargs = client.set_bot_commands.call_args
        commands = args[0]
        self.assertEqual(
            {c.command for c in commands},
            {"start", "help", "settings", "usage", "direct", "spdl", "ytdl", "stats", "ping", "about"},
        )
        self.assertEqual(len(commands), 10)
        self.assertTrue(all(c.description.isascii() and 1 <= len(c.description) <= 256 for c in commands))
        self.assertIsInstance(kwargs["scope"], types.BotCommandScopeDefault)
        self.assertEqual(kwargs["language_code"], "")

    def test_failure_does_not_expose_exception_text(self):
        client = Mock()
        client.set_bot_commands.side_effect = ConnectionError("sensitive-token")
        with self.assertLogs(level="WARNING") as logs:
            sync_bot_commands(client)
        self.assertNotIn("sensitive-token", " ".join(logs.output))
        self.assertIn("ConnectionError", " ".join(logs.output))
        client.set_bot_commands.side_effect = None
        client.set_bot_commands.return_value = False
        with self.assertLogs(level="WARNING"):
            sync_bot_commands(client)

    def test_lifecycle_order_and_optional_menu_failure(self):
        for fail_menu in (False, True):
            with self.subTest(fail_menu=fail_menu), tempfile.TemporaryDirectory() as root:
                client = Mock(workdir=Path(root))
                calls = []
                client.start.side_effect = lambda: calls.append("start")

                def update(*args, **kwargs):
                    calls.append("commands")
                    if fail_menu:
                        raise ConnectionError
                    return True

                client.set_bot_commands.side_effect = update
                client.stop.side_effect = lambda: calls.append("stop")
                with (
                    patch("main.create_app", return_value=client),
                    patch("main.migrate"),
                    patch("usage.start_collector", return_value=(Mock(), Mock())),
                    patch("health.start_monitor"),
                    patch("main.idle", side_effect=lambda: calls.append("idle")),
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    run_bot()
                self.assertEqual(calls, ["start", "commands", "idle", "stop"])
