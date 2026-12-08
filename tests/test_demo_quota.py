import shutil
import subprocess
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import redis

from demo_quota import DemoQuota, DailyLimitReached


@unittest.skipUnless(shutil.which("redis-server"), "redis-server unavailable")
class DemoQuotaTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        socket = str(Path(self.directory.name) / "redis.sock")
        process = subprocess.Popen(
            ["redis-server", "--port", "0", "--unixsocket", socket, "--save", "", "--appendonly", "no"],
            stdout=subprocess.DEVNULL,
        )

        def stop():
            process.terminate()
            process.wait(timeout=5)

        self.addCleanup(stop)
        self.db = redis.Redis(unix_socket_path=socket, decode_responses=True)
        for _ in range(100):
            try:
                self.db.ping()
                break
            except redis.ConnectionError:
                time.sleep(0.02)

    def quota(self, task="one", user=1):
        return DemoQuota(SimpleNamespace(task_id=task, user_id=user), self.db)

    def test_concurrent_workers_cannot_exceed_limit(self):
        def attempt(i):
            q = self.quota(str(i))
            try:
                q.reserve()
                q.commit()
                return 1
            except DailyLimitReached:
                return 0

        with ThreadPoolExecutor(max_workers=12) as pool:
            self.assertEqual(sum(pool.map(attempt, range(30))), 3)
        self.quota(user=2).reserve()

    def test_failure_releases_and_commit_is_idempotent(self):
        q = self.quota()
        q.reserve()
        q.reserve()
        q.release()
        self.assertEqual(self.db.hget("ytdl:demo:quota:1", "pending"), "0")
        q.reserve()
        q.commit()
        q.commit()
        self.assertEqual(self.db.hget("ytdl:demo:quota:1", "success"), "1")

    def test_utc_rollover_preserves_inflight_reservations(self):
        q = self.quota()
        q.reserve()
        self.db.hset("ytdl:demo:quota:1", mapping={"day": -1, "success": 3})
        q.commit()
        self.assertEqual(self.db.hget("ytdl:demo:quota:1", "success"), "1")
        self.assertEqual(self.db.hget("ytdl:demo:quota:1", "pending"), "0")
        now = int(self.db.time()[0])
        self.assertAlmostEqual(self.db.ttl("ytdl:demo:quota:1"), 86400 - now % 86400, delta=2)


class DeliveryQuotaTests(unittest.TestCase):
    def client(self):
        from worker_runtime import TrackedClient

        client, state = Mock(), Mock()
        client.send_document.return_value = SimpleNamespace(id=1, document=SimpleNamespace(file_size=10))
        return TrackedClient(client, state, SimpleNamespace(task_id="one", user_id=1))

    def test_cached_and_disabled_skip_quota(self):
        for enabled, cached in [(False, False), (True, True)]:
            with patch("worker_runtime.DEMO_MODE", enabled), patch("worker_runtime.DemoQuota") as quota:
                client = self.client()
                client.usage_cached = cached
                client.send_document(1, "file")
                quota.assert_not_called()

    def test_success_and_definite_failure(self):
        from pyrogram.errors import FloodWait

        with patch("worker_runtime.DEMO_MODE", True), patch("worker_runtime.DemoQuota") as quota:
            client = self.client()
            client.send_document(1, "file")
            quota.return_value.reserve.assert_called_once()
            quota.return_value.commit.assert_called_once()
            quota.reset_mock()
            client.client.send_document.side_effect = FloodWait(1)
            with self.assertRaises(FloodWait):
                client.send_document(1, "file")
            quota.return_value.release.assert_called_once()
            quota.return_value.commit.assert_not_called()

    def test_denied_does_not_upload_and_uncertain_keeps_reservation(self):
        with patch("worker_runtime.DEMO_MODE", True), patch("worker_runtime.DemoQuota") as quota:
            client = self.client()
            quota.return_value.reserve.side_effect = DailyLimitReached()
            with self.assertRaises(DailyLimitReached):
                client.send_document(1, "file")
            client.client.send_document.assert_not_called()
            quota.return_value.reserve.side_effect = None
            client.client.send_document.side_effect = TimeoutError()
            with self.assertRaises(TimeoutError):
                client.send_document(1, "file")
            quota.return_value.release.assert_not_called()
            quota.return_value.commit.assert_not_called()
