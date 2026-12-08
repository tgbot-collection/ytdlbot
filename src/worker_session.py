"""Exclusive persistent Telegram sessions on a local filesystem."""

from contextlib import contextmanager
import fcntl
import os
import re
from pathlib import Path


class WorkerSession:
    def __init__(self):
        self.directory = None
        self._lock = None

    def acquire(self):
        root = Path(os.environ.get("WORKER_SESSION_DIR", "data/worker-sessions")).resolve()
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        identifier = os.environ.get("WORKER_SESSION_ID", "auto")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", identifier):
            raise ValueError("Invalid WORKER_SESSION_ID")
        candidates = (f"slot-{i}" for i in range(1, 1025)) if identifier == "auto" else [identifier]
        for name in candidates:
            directory = root / name
            directory.mkdir(exist_ok=True, mode=0o700)
            lock = open(directory / "owner.lock", "a")
            os.chmod(directory / "owner.lock", 0o600)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                lock.close()
                continue
            self.directory, self._lock = directory, lock
            return directory
        raise RuntimeError("Worker session is already in use or no session slots are available")

    def close(self):
        if self._lock:
            self._lock.close()
            self._lock = None


@contextmanager
def session_file_lock(path):
    """Fail before opening a Telegram SQLite session already owned by another process."""
    path = Path(path)
    with open(path, "a") as lock:
        os.chmod(path, 0o600)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(
                "Telegram session is already in use; stop the existing process before restarting this mode"
            ) from None
        yield
