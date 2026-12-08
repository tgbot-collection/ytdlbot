"""Offline checks: never connect or authorize with Telegram."""

import asyncio
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from pyrogram import Client
from worker_session import WorkerSession


class WorkerSessions(unittest.TestCase):
    def test_independent_slots_and_persistent_kurigram_storage(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.dict(os.environ, WORKER_SESSION_DIR=root, WORKER_SESSION_ID="auto"),
        ):
            first, second = WorkerSession(), WorkerSession()
            try:
                path = first.acquire()
                self.assertNotEqual(path, second.acquire())

                async def write():
                    storage = Client("worker", 123, "test", workdir=str(path)).storage
                    await storage.open()
                    await storage.user_id(12345)
                    await storage.save()
                    await storage.close()

                asyncio.run(write())
                first.close()
                replacement = WorkerSession()
                try:
                    self.assertEqual(path, replacement.acquire())

                    async def read():
                        storage = Client("worker", 123, "test", workdir=str(path)).storage
                        await storage.open()
                        try:
                            return await storage.user_id()
                        finally:
                            await storage.close()

                    self.assertEqual(asyncio.run(read()), 12345)
                finally:
                    replacement.close()
            finally:
                first.close()
                second.close()

    def test_same_explicit_session_is_rejected_across_processes(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.dict(os.environ, WORKER_SESSION_DIR=root, WORKER_SESSION_ID="node-a"),
        ):
            owner = WorkerSession()
            try:
                path = owner.acquire()
                result = subprocess.run(
                    [sys.executable, "-c", "from worker_session import WorkerSession; WorkerSession().acquire()"],
                    capture_output=True,
                    timeout=10,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"already in use", result.stderr)
                owner.close()
                replacement = WorkerSession()
                try:
                    self.assertEqual(path, replacement.acquire())
                finally:
                    replacement.close()
            finally:
                owner.close()

    def test_failed_start_releases_session_and_loop(self):
        import worker_runtime as runtime

        client = Mock(is_initialized=False, is_connected=False)
        client.start = AsyncMock(side_effect=RuntimeError("offline failure"))
        with (
            tempfile.TemporaryDirectory() as root,
            patch.dict(os.environ, WORKER_SESSION_DIR=root, WORKER_SESSION_ID="node-a"),
            patch.object(runtime, "Client", return_value=client) as factory,
        ):
            with self.assertRaisesRegex(RuntimeError, "offline failure"):
                runtime.start()
            self.assertIsNone(runtime._client)
            self.assertIsNone(runtime._loop)
            self.assertIsNone(runtime._session)
            self.assertNotIn("in_memory", factory.call_args.kwargs)
            session = WorkerSession()
            try:
                session.acquire()
            finally:
                session.close()

    def test_invalid_id_is_rejected(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.dict(os.environ, WORKER_SESSION_DIR=root, WORKER_SESSION_ID="../escape"),
            self.assertRaises(ValueError),
        ):
            WorkerSession().acquire()

    def test_runtime_client_name_is_specific_and_legacy_session_is_preserved(self):
        import worker_runtime as runtime
        from pathlib import Path

        with (
            tempfile.TemporaryDirectory() as root,
            patch.dict(os.environ, WORKER_SESSION_DIR=root, WORKER_SESSION_ID="node-a"),
        ):
            for legacy in (False, True):
                if legacy:
                    (Path(root) / "node-a" / "worker.session").touch()
                client = Mock(start=AsyncMock(), stop=AsyncMock())
                with patch.object(runtime, "Client", return_value=client) as factory:
                    try:
                        runtime.start()
                        self.assertEqual(factory.call_args.args[0], "worker")
                        self.assertEqual(Path(factory.call_args.kwargs["workdir"]), (Path(root) / "node-a").resolve())
                    finally:
                        runtime.stop()

    def test_bot_session_lock_rejects_second_process(self):
        from pathlib import Path
        from worker_session import session_file_lock

        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "bot-a.session.lock"
            with session_file_lock(path):
                result = subprocess.run(
                    [
                        sys.executable,
                        "-c",
                        "from worker_session import session_file_lock; "
                        "import sys; "
                        "with_lock = session_file_lock(sys.argv[1]); with_lock.__enter__()",
                        str(path),
                    ],
                    capture_output=True,
                    timeout=10,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"already in use", result.stderr)
            with session_file_lock(path):
                pass
