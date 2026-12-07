import os
import time
import unittest
from unittest.mock import Mock, patch
import fakeredis
from routing import Heartbeat, available, queue_for, worker_queues


class RoutingTests(unittest.TestCase):
    def test_heartbeats_expire_and_are_isolated_by_queue(self):
        db = fakeredis.FakeRedis(decode_responses=True)
        worker = Heartbeat(["video"], db)
        worker.refresh()
        self.assertTrue(available("video", db))
        self.assertFalse(available("audio", db))
        key = next(db.scan_iter(match="ytdl:worker:video:*"))
        self.assertGreater(db.ttl(key), 0)
        db.expire(key, 1)
        time.sleep(1.1)
        self.assertFalse(available("video", db))
        worker.stop()

    def test_configured_routes_and_queues(self):
        with patch.dict(os.environ, {"QUEUE_DIRECT": "direct", "WORKER_QUEUES": "direct,generic"}):
            self.assertEqual(queue_for("direct"), "direct")
            self.assertEqual(worker_queues(), ["direct", "generic"])

    @patch("database.model.get_format_settings", return_value="video")
    @patch("database.model.get_quality_settings", return_value="high")
    def test_submit_routes_and_reports_unavailable(self, _quality, _format):
        from queue_tasks import submit

        message = Mock()
        message.chat.id, message.id, message.reply_to_message = 1, 2, None
        with (
            patch("queue_tasks.queue_for", return_value="direct"),
            patch("queue_tasks.available", return_value=True),
            patch("queue_tasks.TaskState") as state,
            patch("queue_tasks.execute.apply_async") as publish,
        ):
            state.return_value.create.return_value = True
            self.assertIsNotNone(submit(message, "https://example.org/file", "direct"))
            self.assertEqual(publish.call_args.kwargs["queue"], "direct")
            self.assertEqual(publish.call_args.kwargs["argsrepr"], "[redacted]")
        with patch("queue_tasks.available", return_value=False):
            self.assertIsNone(submit(message, "https://example.org/file", "direct"))
            self.assertIn("No worker available", message.edit_text.call_args.args[0])
