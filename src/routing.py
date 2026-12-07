"""Small Redis TTL registry for Celery queue capabilities."""

import logging
import os
import re
import threading
import uuid

from task_state import connection


def worker_queues():
    queues = [q.strip() for q in os.environ.get("WORKER_QUEUES", "downloads").split(",") if q.strip()]
    if not queues or any(not re.fullmatch(r"[a-zA-Z0-9_-]+", q) for q in queues):
        raise ValueError("Invalid WORKER_QUEUES")
    return queues


def queue_for(engine):
    queue = os.environ.get("QUEUE_" + engine.upper(), "downloads")
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", queue):
        raise ValueError("Invalid queue name")
    return queue


def available(queue, client=None):
    client = client or connection()
    return any(client.scan_iter(match="ytdl:worker:" + queue + ":*", count=100))


class Heartbeat:
    def __init__(self, queues, client=None):
        self.queues = queues
        self.client = client or connection()
        self.identifier = uuid.uuid4().hex
        self.stopped = threading.Event()
        self.thread = None

    def refresh(self):
        for queue in self.queues:
            self.client.set("ytdl:worker:" + queue + ":" + self.identifier, "online", ex=30)

    def start(self):
        self.refresh()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while not self.stopped.wait(10):
            try:
                self.refresh()
            except Exception:
                logging.warning("Worker heartbeat unavailable")

    def stop(self):
        self.stopped.set()
        if self.thread:
            self.thread.join()
        try:
            self.client.delete(*["ytdl:worker:" + q + ":" + self.identifier for q in self.queues])
        except Exception:
            logging.warning("Worker heartbeat cleanup failed")
