"""Same image, explicit bot or solo worker role."""

import os
import runpy
import threading
from config import validate_config


def main():
    validate_config()
    role = os.environ.get("ROLE", "bot")
    if role == "bot":
        runpy.run_module("main", run_name="__main__")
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
