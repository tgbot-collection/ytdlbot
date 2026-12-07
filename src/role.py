"""Same image, explicit bot or solo worker role."""

import os
import runpy
from config import validate_config


def main():
    validate_config()
    role = os.environ.get("ROLE", "bot")
    if role == "bot":
        runpy.run_module("main", run_name="__main__")
    elif role == "worker":
        from queue_tasks import celery_app
        from worker_runtime import start, stop

        try:
            start()
            celery_app.worker_main(["worker", "--pool=solo", "--concurrency=1", "--loglevel=INFO"])
        finally:
            stop()
    else:
        raise ValueError("ROLE must be bot or worker")


if __name__ == "__main__":
    main()
