"""Regressions found during real Telegram acceptance."""

import ast
import inspect
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from download import DownloadEngine, DownloadTask
from pyrogram.types import Message


class AcceptanceRegressions(unittest.TestCase):
    def test_reply_calls_match_installed_kurigram(self):
        tree = ast.parse(Path("src/main.py").read_text())
        checked = 0
        for call in ast.walk(tree):
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute):
                if call.func.attr in {"reply_text", "reply_document"}:
                    signature = inspect.signature(getattr(Message, call.func.attr))
                    signature.bind(None, *[None for _ in call.args], **{kw.arg: None for kw in call.keywords})
                    checked += 1
        self.assertGreater(checked, 0)

    def test_ping_edits_one_message_without_deleting_it(self):
        from main import ping_handler

        client = Mock()
        client.send_message.return_value = SimpleNamespace(chat=SimpleNamespace(id=1), id=42)
        with patch("main.time.perf_counter", side_effect=[1.0, 1.25]):
            ping_handler(client, SimpleNamespace(chat=SimpleNamespace(id=1)))
        client.send_message.assert_called_once_with(1, "Starting Ping...")
        client.edit_message_text.assert_called_once_with(chat_id=1, message_id=42, text="Ping: 250.00 ms")
        client.delete_messages.assert_not_called()

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_local_video_becomes_audio_only(self):
        task = DownloadTask("audio", 1, 1, 1, "https://example.org/sample.mp4", format="audio")
        engine = DownloadEngine(task)
        try:
            source = Path(engine._tempdir.name) / "sample.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=s=64x64:d=1",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=duration=1",
                    "-c:v",
                    "mpeg4",
                    "-c:a",
                    "aac",
                    "-shortest",
                    str(source),
                ],
                check=True,
            )
            with patch("download.AUDIO_FORMAT", "m4a"):
                files = engine._extract_audio([source])
            import ffmpeg

            streams = ffmpeg.probe(files[0])["streams"]
            self.assertEqual({stream["codec_type"] for stream in streams}, {"audio"})
            self.assertFalse(source.exists())
            self.assertTrue(Path(files[0]).stat().st_size > 0)
        finally:
            engine.close()
