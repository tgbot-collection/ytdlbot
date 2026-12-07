import unittest
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock, patch

import fakeredis
from download import DownloadTask
from task_state import TaskState, display_state
from worker_runtime import TrackedClient


class TaskReliability(unittest.TestCase):
    def setUp(self):
        self.redis = fakeredis.FakeRedis(decode_responses=True)
        self.state = TaskState("id", self.redis)
        self.state.create()
        self.task = DownloadTask("id", 1, 2, 1, "https://example.org/file", "direct")

    def test_duplicate_and_worker_loss_are_not_replayed(self):
        self.assertTrue(self.state.transition({"queued"}, "running"))
        self.assertFalse(self.state.transition({"queued"}, "running"))
        self.assertEqual(self.state.read()["status"], "running")

    def test_upload_disconnect_is_uncertain(self):
        from queue_tasks import execute

        client = Mock()
        client.send_document.side_effect = ConnectionError("disconnected")
        with patch("queue_tasks.TaskState", return_value=self.state), patch("worker_runtime.deliver") as deliver:
            deliver.side_effect = lambda task, state: TrackedClient(client, state).send_document(1, "file")
            with self.assertRaisesRegex(RuntimeError, "Download failed"):
                execute.run(self.task.to_dict())
            self.assertEqual(self.state.read()["status"], "uncertain")
            execute.run(self.task.to_dict())
            client.send_document.assert_called_once()

    def test_records_uploaded_message_id(self):
        self.state.transition({"queued"}, "running")
        client = Mock()
        client.send_document.return_value.id = 42
        TrackedClient(client, self.state).send_document(1, "file")
        self.assertEqual(self.state.read()["message_ids"], [42])

    def test_stale_running_is_reported_uncertain_without_replay(self):
        self.state.transition({"queued"}, "running")
        value = self.state.read()
        value["updated"] -= 100
        self.assertEqual(display_state(value, 60)["status"], "uncertain")
        self.assertEqual(self.state.read()["status"], "running")

    @unittest.skipUnless(shutil.which("redis-server"), "redis-server unavailable")
    def test_watchdog_kills_stuck_worker_and_preserves_claim(self):
        import redis

        with tempfile.TemporaryDirectory() as directory:
            socket = str(Path(directory) / "redis.sock")
            server = subprocess.Popen(
                ["redis-server", "--port", "0", "--unixsocket", socket, "--save", "", "--appendonly", "no"],
                stdout=subprocess.DEVNULL,
            )
            try:
                db = redis.Redis(unix_socket_path=socket, decode_responses=True)
                for _ in range(100):
                    try:
                        db.ping()
                        break
                    except redis.ConnectionError:
                        time.sleep(0.02)
                else:
                    self.fail("Redis did not start")
                state = TaskState("id", db)
                state.create()
                env = dict(os.environ, TASK_REDIS_URL="unix://" + socket, TASK_MAX_SECONDS="1", PYTHONPATH="src")
                script = (
                    "import time; from unittest.mock import patch; from queue_tasks import execute; "
                    "from download import DownloadTask; "
                    "task=DownloadTask('id',1,2,1,'https://example.org/file','direct'); "
                    "p=patch('worker_runtime.deliver', side_effect=lambda *args: time.sleep(10)); "
                    "p.start(); execute.run(task.to_dict())"
                )
                worker = subprocess.run([sys.executable, "-c", script], env=env, timeout=10)
                self.assertEqual(worker.returncode, 124)
                self.assertEqual(state.read()["status"], "running")
                self.assertFalse(state.transition({"queued"}, "running"))
            finally:
                server.terminate()
                server.wait(timeout=5)

    @unittest.skipUnless(shutil.which("redis-server"), "redis-server unavailable")
    def test_durable_claim_survives_redis_restart(self):
        import redis

        with tempfile.TemporaryDirectory() as directory:
            socket = str(Path(directory) / "redis.sock")
            args = [
                "redis-server",
                "--port",
                "0",
                "--unixsocket",
                socket,
                "--dir",
                directory,
                "--appendonly",
                "yes",
                "--appendfsync",
                "always",
                "--maxmemory-policy",
                "noeviction",
            ]
            db = redis.Redis(unix_socket_path=socket, decode_responses=True)

            def start():
                server = subprocess.Popen(args, stdout=subprocess.DEVNULL)
                for _ in range(100):
                    try:
                        db.ping()
                        return server
                    except redis.ConnectionError:
                        time.sleep(0.02)
                server.terminate()
                server.wait(timeout=5)
                self.fail("Redis did not start")

            server = start()
            try:
                state = TaskState("durable", db)
                state.create()
                state.transition({"queued"}, "uploading")
                server.kill()
                server.wait(timeout=5)
                db.connection_pool.disconnect()
                server = start()
                self.assertEqual(state.read()["status"], "uploading")
                self.assertFalse(state.transition({"queued"}, "running"))
            finally:
                server.terminate()
                server.wait(timeout=5)
