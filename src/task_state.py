"""Shared task state. Redis must be durable and must not evict task keys."""

import json
import os
import time
import sys
import redis


def connection():
    return redis.Redis.from_url(
        os.environ.get("TASK_REDIS_URL") or os.environ.get("CACHE_REDIS_URL") or "redis://redis:6379/1",
        decode_responses=True,
    )


class TaskState:
    def __init__(self, task_id, client=None):
        self.client = client or connection()
        self.key = "ytdl:task:" + task_id

    def create(self):
        return self.client.set(self.key, json.dumps({"status": "queued", "updated": time.time()}), nx=True)

    def read(self):
        value = self.client.get(self.key)
        return json.loads(value) if value else None

    def transition(self, expected, status, *, usage=None, **details):
        while True:
            with self.client.pipeline() as pipe:
                try:
                    pipe.watch(self.key)
                    raw = pipe.get(self.key)
                    value = json.loads(raw) if raw else None
                    if not value or value["status"] not in expected:
                        return False
                    value.update(status=status, updated=time.time(), **details)
                    pipe.multi()
                    pipe.set(self.key, json.dumps(value))
                    if usage is not None:
                        pipe.hset("ytdl:usage:pending", self.key, json.dumps(usage))
                    pipe.execute()
                    return True
                except redis.WatchError:
                    continue


def display_state(value, max_age):
    """Treat stale in-flight work as uncertain without changing durable state."""
    if value and value["status"] in {"running", "uploading"} and time.time() - value["updated"] > max_age:
        return {**value, "status": "uncertain", "reason": "stale in-flight task"}
    return value


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python -m task_state TASK_ID")
    age = int(os.environ.get("TASK_MAX_SECONDS", "3600")) + 60
    print(json.dumps(display_state(TaskState(sys.argv[1]).read(), age)))
