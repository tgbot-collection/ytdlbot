"""Fail closed if Flower authentication is missing."""

import os

credentials = os.environ.get("FLOWER_BASIC_AUTH", "")
if "," in credentials or ":" not in credentials or not all(credentials.split(":", 1)):
    raise SystemExit("FLOWER_BASIC_AUTH must be a single non-empty user:password")
os.execvp(
    "celery",
    [
        "celery",
        "-A",
        "queue_tasks:celery_app",
        "flower",
        "--address=0.0.0.0",
        "--port=5555",
        "--read_only=true",
        "--inspect=false",
        "--enable_events=false",
    ],
)
