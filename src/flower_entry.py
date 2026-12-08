"""Start the read-only Flower interface with optional authentication."""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path.cwd() / ".env", override=False)

credentials = os.environ.get("FLOWER_BASIC_AUTH", "")
if credentials and ("," in credentials or ":" not in credentials or not all(credentials.split(":", 1))):
    raise SystemExit("FLOWER_BASIC_AUTH must be a single non-empty user:password")
from queue_tasks import celery_app
from celery.__main__ import main

if not credentials:
    os.environ.pop("FLOWER_BASIC_AUTH", None)

sys.argv = [
    "celery",
    "-A",
    "queue_tasks:celery_app",
    "flower",
    "--address=" + os.environ.get("FLOWER_ADDRESS", "0.0.0.0"),
    "--port=5555",
    "--read_only=true",
    "--inspect=false",
    "--enable_events=false",
]
main()
