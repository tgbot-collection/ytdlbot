"""Local role liveness plus bounded Redis connectivity checks."""

import json
import os
import threading
import time
from pathlib import Path

import redis

PATH = Path("/tmp/ytdlbot-health.json")


def start_monitor(role, ready, heartbeat=None):
    def run():
        while True:
            data = {"pid": os.getpid(), "role": role, "time": time.time(), "ready": bool(ready())}
            if heartbeat:
                data.update(identifier=heartbeat.identifier, queues=heartbeat.queues)
            temporary = PATH.with_suffix(".tmp")
            temporary.write_text(json.dumps(data))
            temporary.replace(PATH)
            time.sleep(5)

    threading.Thread(target=run, daemon=True).start()


def check():
    data = json.loads(PATH.read_text())
    if (
        data["role"] != os.environ.get("MODE", os.environ.get("ROLE", "bot"))
        or not data["ready"]
        or time.time() - data["time"] > 20
    ):
        return False
    os.kill(data["pid"], 0)
    options = {"socket_connect_timeout": 2, "socket_timeout": 2, "decode_responses": True}
    broker = redis.Redis.from_url(os.environ.get("CELERY_BROKER_URL", "redis://redis:6379/0"), **options)
    state = redis.Redis.from_url(
        os.environ.get("TASK_REDIS_URL") or os.environ.get("CACHE_REDIS_URL") or "redis://redis:6379/1", **options
    )
    cache = redis.Redis.from_url(os.environ.get("CACHE_REDIS_URL", "redis://redis:6379/1"), **options)
    if not broker.ping() or not state.ping() or not cache.ping():
        return False
    if data["role"] == "worker":
        return all(state.get("ytdl:worker:" + q + ":" + data["identifier"]) == "online" for q in data["queues"])
    return True


if __name__ == "__main__":
    try:
        raise SystemExit(0 if check() else 1)
    except Exception:
        raise SystemExit(1)
