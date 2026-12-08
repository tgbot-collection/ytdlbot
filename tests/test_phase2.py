import asyncio
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch
from pyrogram import Client, enums
from pyrogram.raw.types import InputPeerUser
from download import DownloadEngine, DownloadTask


class Phase2(unittest.TestCase):
    def task(self):
        return DownloadTask("task", 1, 2, 1, "https://example.org/media", "direct")

    def test_json_roundtrip(self):
        task = self.task()
        self.assertEqual(DownloadTask.from_dict(json.loads(json.dumps(task.to_dict()))), task)

    def test_independent_download_and_cleanup(self):
        engine = DownloadEngine(self.task())
        response = Mock()
        response.iter_content.return_value = [b"local sample"]
        directory = engine._tempdir.name
        try:
            with patch("download.public_get", return_value=response):
                result = engine.run("direct")
            self.assertEqual(Path(result.files[0]).read_bytes(), b"local sample")
        finally:
            engine.close()
        self.assertFalse(Path(directory).exists())

    @patch("database.model.get_format_settings", return_value="video")
    @patch("database.model.get_quality_settings", return_value="high")
    def test_producer_failure_is_explicit(self, _quality, _format):
        from queue_tasks import submit

        message = Mock()
        message.chat.id, message.id, message.reply_to_message = 1, 2, None
        with patch("queue_tasks.execute.apply_async", side_effect=ConnectionError):
            self.assertIsNone(submit(message, self.task().url, "direct"))
        message.edit_text.assert_called_once()

    def test_worker_threads_share_one_running_client_loop(self):
        import worker_runtime as runtime

        calls = []
        started = []
        stopped = []

        async def start(client):
            started.append(client)
            client._loop = asyncio.get_running_loop()
            client.is_connected = client.is_initialized = True
            client.both_started = asyncio.Event()

        async def resolve_peer(client, chat):
            return InputPeerUser(user_id=chat, access_hash=0)

        async def invoke(client, request, **kwargs):
            calls.append((client, asyncio.get_running_loop()))
            if len(calls) == 2:
                client.both_started.set()
            await asyncio.wait_for(client.both_started.wait(), timeout=5)
            return request.peer.user_id

        async def stop(client):
            stopped.append(client)
            self.assertIs(asyncio.get_running_loop(), client._loop)

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict("os.environ", WORKER_SESSION_DIR=directory, WORKER_SESSION_ID="auto"),
            patch.object(Client, "start", new=start),
            patch.object(Client, "stop", new=stop),
            patch.object(Client, "resolve_peer", new=resolve_peer),
            patch.object(Client, "invoke", new=invoke),
        ):
            runtime.start()
            client, loop = runtime._client, runtime._loop
            try:
                runtime.start()
                with ThreadPoolExecutor(max_workers=2) as threads:
                    results = [
                        threads.submit(client.send_chat_action, chat, enums.ChatAction.TYPING) for chat in (1, 2)
                    ]
                    self.assertEqual([result.result(timeout=10) for result in results], [1, 2])
                self.assertEqual(calls, [(client, loop)] * 2)
            finally:
                runtime.stop()
            self.assertEqual(started, [client])
            self.assertEqual(stopped, [client])
            self.assertTrue(loop.is_closed())
            self.assertIsNone(runtime._client)
