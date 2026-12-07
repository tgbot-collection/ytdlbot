import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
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

    def test_worker_owns_client_and_loop(self):
        import worker_runtime as runtime

        client = Mock()
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict("os.environ", WORKER_SESSION_DIR=directory, WORKER_SESSION_ID="auto"),
            patch.object(runtime, "Client", return_value=client),
        ):
            runtime.start()
            loop = runtime._loop
            runtime.start()
            client.start.assert_called_once()
            runtime.stop()
            client.stop.assert_called_once()
            self.assertTrue(loop.is_closed())
            self.assertIsNone(runtime._client)
