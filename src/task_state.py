"""Shared task state. Redis must be durable and must not evict task keys."""
import json
import os
import time
import redis


def connection():
    return redis.Redis.from_url(os.environ.get("TASK_REDIS_URL") or os.environ.get("CACHE_REDIS_URL") or "redis://redis:6379/1", decode_responses=True)


class TaskState:
    def __init__(self, task_id, client=None):
        self.client = client or connection()
        self.key = "ytdl:task:" + task_id

    def create(self):
        return self.client.set(self.key, json.dumps({"status": "queued", "updated": time.time()}), nx=True)

    def read(self):
        value = self.client.get(self.key)
        return json.loads(value) if value else None

    def transition(self, expected, status, **details):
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
                    pipe.execute()
                    return True
                except redis.WatchError:
                    continue
