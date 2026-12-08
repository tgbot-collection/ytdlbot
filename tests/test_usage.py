"""Local SQLite/Redis delivery accounting; no external media or Telegram calls."""

import json
import tempfile
import unittest
from datetime import datetime
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import fakeredis
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from database import model
from download import DownloadTask
from task_state import TaskState
from usage import BEIJING, PENDING, collect, render_usage
from worker_runtime import TrackedClient


class UsageTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.engine = create_engine(f"sqlite:///{self.directory.name}/usage.db")
        self.patches = [
            patch.object(model, "engine", self.engine),
            patch.object(model, "SessionFactory", sessionmaker(bind=self.engine)),
        ]
        for p in self.patches:
            p.start()
        model.migrate()
        self.redis = fakeredis.FakeRedis(decode_responses=True)

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.engine.dispose()
        self.directory.cleanup()

    def event(self, task="a", date="2026-12-08T12:00:00", user=42, cached=False):
        return dict(
            task_id=task,
            user_id=user,
            delivered_at=int(datetime.fromisoformat(date).replace(tzinfo=BEIJING).timestamp()),
            files=2,
            bytes=2048,
            cached=cached,
        )

    def enqueue(self, event):
        self.redis.hset(PENDING, event["task_id"], json.dumps(event))

    def test_ack_failure_replay_is_idempotent(self):
        self.enqueue(self.event())
        with patch.object(self.redis, "hdel", side_effect=ConnectionError):
            with self.assertRaises(ConnectionError):
                collect(self.redis)
        self.assertEqual(self.redis.hlen(PENDING), 1)
        collect(self.redis)
        self.assertEqual(self.redis.hlen(PENDING), 0)
        with model.session_manager() as db:
            self.assertEqual(db.execute(text("SELECT count(*) FROM download_usage")).scalar(), 1)

    def test_sqlite_failure_preserves_outbox(self):
        self.enqueue(self.event())
        with patch("usage.session_manager", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                collect(self.redis)
        self.assertEqual(self.redis.hlen(PENDING), 1)
        collect(self.redis)

    def test_periods_and_user_isolation(self):
        for event in [
            self.event(),
            self.event("b", "2026-12-07T00:00:00", cached=True),
            self.event("c", "2026-12-06T23:59:59"),
            self.event("d", "2026-11-30T23:59:59"),
            self.event("e", "2025-12-31T23:59:59"),
            self.event("other", user=99),
        ]:
            self.enqueue(event)
        collect(self.redis)
        result = render_usage(42, datetime(2026, 12, 8, 12, tzinfo=BEIJING))
        for line in [
            "Today: 1 | 2 |",
            "This week: 2 | 4 |",
            "This month: 3 | 6 |",
            "This year: 4 | 8 |",
            "All time: 5 | 10 |",
            "cache hits: 1",
            "First recorded delivery: 2025-12-31",
        ]:
            self.assertIn(line, result)
        self.assertIn("All time: 0 | 0 |", render_usage(123))
        self.assertIn("No deliveries yet", render_usage(123))
        # At the year/month/day boundary all three periods reset together.
        boundary = render_usage(42, datetime(2026, 1, 1, tzinfo=BEIJING))
        for label in ("Today", "This month", "This year"):
            self.assertIn(f"{label}: 0 | 0 |", boundary)

    def test_confirmed_album_and_cache(self):
        state = TaskState("delivery", self.redis)
        state.create()
        state.transition({"queued"}, "running")
        client = NS(
            send_media_group=Mock(
                return_value=[NS(id=1, video=NS(file_size=100)), NS(id=2, document=NS(file_size=200))]
            )
        )
        task = DownloadTask("delivery", -100, 2, 42, "https://example.org", "direct")
        tracked = TrackedClient(client, state, task)
        tracked.usage_cached = True
        tracked.send_media_group(-100, [])
        event = json.loads(self.redis.hget(PENDING, state.key))
        self.assertEqual((event["files"], event["bytes"], event["user_id"], event["cached"]), (2, 300, 42, True))
        self.assertEqual(state.read()["message_ids"], [1, 2])
        with self.assertRaises(RuntimeError):
            tracked.send_media_group(-100, [])
        collect(self.redis)

    def test_failed_upload_has_no_usage(self):
        state = TaskState("failed", self.redis)
        state.create()
        state.transition({"queued"}, "running")
        client = NS(send_video=Mock(side_effect=ConnectionError))
        task = DownloadTask("failed", 42, 2, 42, "https://example.org")
        with self.assertRaises(ConnectionError):
            TrackedClient(client, state, task).send_video(42, "file")
        self.assertEqual(self.redis.hlen(PENDING), 0)

    def test_concurrent_collectors_deduplicate(self):
        from concurrent.futures import ThreadPoolExecutor

        for i in range(20):
            self.enqueue(self.event(str(i)))
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: collect(self.redis), range(4)))
        with model.session_manager() as db:
            self.assertEqual(db.execute(text("SELECT count(*) FROM download_usage")).scalar(), 20)
        self.assertEqual(self.redis.hlen(PENDING), 0)

    def test_usage_handler_queries_sender_and_uses_plain_english(self):
        import main

        message = NS(from_user=NS(id=42), chat=NS(id=-100), reply_text=Mock())
        with patch.object(main, "AUTHORIZED_USER", ""), patch("usage.render_usage", return_value="My usage") as render:
            main.usage_handler(None, message)
        render.assert_called_once_with(42)
        self.assertEqual(message.reply_text.call_args.args, ("My usage",))
        message.from_user = None
        main.usage_handler(None, message)
        self.assertIn("anonymous", message.reply_text.call_args.args[0])

    def test_producer_uses_explicit_request_sender(self):
        from queue_tasks import submit

        message = NS(request_user_id=42, chat=NS(id=-100), id=8, reply_text=Mock(), edit_text=Mock())
        with (
            patch("queue_tasks.available", return_value=True),
            patch("queue_tasks.TaskState"),
            patch("queue_tasks.execute.apply_async") as publish,
        ):
            submit(message, "https://example.org/file", "direct")
        self.assertEqual(publish.call_args.kwargs["args"][0]["user_id"], 42)
