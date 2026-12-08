"""Bot-owned SQLite usage ledger and durable Redis outbox consumer."""

import json
import logging
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from database.model import session_manager
from task_state import connection
from utils import sizeof_fmt

PENDING = "ytdl:usage:pending"
BEIJING = timezone(timedelta(hours=8))


def collect(client=None):
    client = client if client is not None else connection()
    for key, raw in client.hscan_iter(PENDING, count=100):
        event = json.loads(raw)
        # Commit before acknowledging. Replays after a crash are harmless.
        with session_manager(write=True) as session:
            session.execute(
                text("""
                INSERT INTO download_usage (task_id, user_id, delivered_at, files, bytes, cached)
                VALUES (:task_id, :user_id, :delivered_at, :files, :bytes, :cached)
                ON CONFLICT (task_id) DO NOTHING
            """),
                event,
            )
        client.hdel(PENDING, key)


def start_collector():
    stop = threading.Event()

    def run():
        while not stop.is_set():
            try:
                collect()
            except Exception:
                logging.exception("Usage collection failed; pending records retained for retry")
            stop.wait(5)

    thread = threading.Thread(target=run, name="usage-collector", daemon=True)
    thread.start()
    return stop, thread


def render_usage(user_id, now=None):
    now = now or datetime.now(BEIJING)
    now = now.astimezone(BEIJING)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    periods = [
        ("Today", day),
        ("This week", day - timedelta(days=day.weekday())),
        ("This month", day.replace(day=1)),
        ("This year", day.replace(month=1, day=1)),
        ("All time", None),
    ]
    lines = ["📊 My usage", "", "Period | Requests | Files | Total size"]
    with session_manager() as session:
        for label, start in periods:
            row = session.execute(
                text("""
                SELECT count(*), coalesce(sum(files), 0), coalesce(sum(bytes), 0)
                FROM download_usage WHERE user_id = :user_id
                AND delivered_at >= :start AND delivered_at <= :end
            """),
                dict(user_id=user_id, start=int(start.timestamp()) if start else 0, end=int(now.timestamp())),
            ).one()
            lines.append(f"{label}: {row[0]} | {row[1]} | {sizeof_fmt(row[2])}")
        cached, first = session.execute(
            text("""
            SELECT coalesce(sum(cached), 0), min(delivered_at)
            FROM download_usage WHERE user_id = :user_id AND delivered_at <= :end
        """),
            dict(user_id=user_id, end=int(now.timestamp())),
        ).one()
    lines.extend(
        [
            "",
            f"⚡ All-time cache hits: {cached}",
            "📅 First recorded delivery: "
            + (
                datetime.fromtimestamp(first, BEIJING).strftime("%Y-%m-%d")
                if first is not None
                else "No deliveries yet"
            ),
            "",
            "Beijing time (UTC+8). Weeks start on Monday.",
            "Confirmed deliveries only; cached deliveries included.",
            "Statistics may take a few seconds to update.",
        ]
    )
    return "\n".join(lines)
