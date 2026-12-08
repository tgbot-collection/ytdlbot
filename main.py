"""Same image, explicit bot or solo worker role."""

import argparse
import os
import runpy
import sys
from pathlib import Path
import threading

# Support a source checkout and the flat /app layout in the Docker image.
source = Path(__file__).resolve().parent / "src"
if source.is_dir():
    sys.path.insert(0, str(source))

from config import validate_config


def parse_role(argv=None):
    parser = argparse.ArgumentParser(description="Run the Telegram Bot or a solo Celery Worker.")
    parser.add_argument("--role", choices=("bot", "worker"), help="Process role (overrides ROLE; default: bot)")
    args = parser.parse_args(argv)
    role = args.role if args.role is not None else os.environ.get("ROLE", "bot")
    if role not in {"bot", "worker"}:
        parser.error("ROLE must be bot or worker")
    return role


def main(argv=None):
    role = parse_role(argv)
    os.environ["ROLE"] = role
    validate_config()
    if role == "bot":
        runpy.run_module("bot", run_name="__main__")
    elif role == "worker":
        from queue_tasks import celery_app
        from worker_runtime import start, stop
        from routing import Heartbeat, worker_queues
        from celery.signals import worker_ready, worker_shutdown
        from health import start_monitor
        import worker_runtime

        ready = threading.Event()
        worker_ready.connect(lambda **kwargs: ready.set(), weak=False)
        worker_shutdown.connect(lambda **kwargs: ready.clear(), weak=False)

        heartbeat = Heartbeat(worker_queues())
        try:
            start()
            heartbeat.start()
            start_monitor(
                "worker",
                lambda: (
                    ready.is_set()
                    and heartbeat.thread.is_alive()
                    and worker_runtime._client is not None
                    and worker_runtime._client.is_connected
                ),
                heartbeat,
            )
            celery_app.worker_main(
                ["worker", "--pool=solo", "--concurrency=1", "--loglevel=INFO", "-Q", ",".join(heartbeat.queues)]
            )
        finally:
            heartbeat.stop()
            stop()
    else:
        raise ValueError("ROLE must be bot or worker")


if __name__ == "__main__":
    main()
