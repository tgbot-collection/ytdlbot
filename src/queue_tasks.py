"""JSON-only producer and Celery worker task. No automatic upload retries."""

import os
import uuid
from celery import Celery
from config import validate_config
from download import DownloadTask
from task_state import TaskState
from routing import available, queue_for

broker = os.environ.get("CELERY_BROKER_URL", "redis://redis:6379/0")
celery_app = Celery("ytdlbot", broker=broker)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_default_queue="downloads",
    broker_connection_timeout=3,
    broker_transport_options={"socket_connect_timeout": 3, "socket_timeout": 3},
    task_publish_retry=False,
    worker_prefetch_multiplier=1,
    task_acks_late=False,
    task_ignore_result=True,
)


def submit(message, url, engine):
    from database.model import get_format_settings, get_quality_settings

    user_id = message.chat.id
    if getattr(message, "reply_to_message", None) and message.reply_to_message.from_user:
        user_id = message.reply_to_message.from_user.id
    task = DownloadTask(
        uuid.uuid4().hex,
        message.chat.id,
        message.id,
        user_id,
        url,
        engine,
        get_quality_settings(message.chat.id),
        get_format_settings(message.chat.id),
    )
    try:
        queue = queue_for(engine)
        if not available(queue):
            message.edit_text("❌ No worker available for this download type. Please try later.")
            return None
        if not TaskState(task.task_id).create():
            raise RuntimeError("Duplicate task id")
        execute.apply_async(args=[task.to_dict()], task_id=task.task_id, queue=queue, retry=False)
    except Exception:
        message.edit_text("❌ Queue submission uncertain. Check the chat before retrying.")
        return None
    return task.task_id


@celery_app.task(name="ytdlbot.download", autoretry_for=())
def execute(payload):
    from worker_runtime import deliver
    task = DownloadTask.from_dict(payload)
    state = TaskState(task.task_id)
    if not state.transition({"queued"}, "running"):
        return None
    try:
        result = deliver(task, state)
        state.transition({"running", "uploading"}, "succeeded")
        return result
    except Exception:
        current = state.read()
        if current and current["status"] == "uploading":
            state.transition({"uploading"}, "uncertain")
        else:
            state.transition({"running"}, "failed")
        raise
