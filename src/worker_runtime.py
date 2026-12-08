"""One Kurigram client and event loop per worker process."""

import asyncio
import logging
import time
from concurrent.futures import Future, ThreadPoolExecutor
from types import SimpleNamespace
from pyrogram import Client, enums
from pyrogram.errors import RPCError, FloodWait, FileIdInvalid, FileReferenceEmpty, FileReferenceExpired, FileReferenceInvalid
from config import APP_ID, APP_HASH, BOT_TOKEN
from worker_session import WorkerSession
from demo_quota import DEMO_MODE, DemoQuota, DailyLimitReached

_client = None
_loop = None
_session = None
_executor = None
_runner = None
_ready = None
_shutdown = None


def _run_client(directory, ready, shutdown):
    async def lifecycle():
        global _client, _loop
        _loop = asyncio.get_running_loop()
        client = Client("worker", APP_ID, APP_HASH, bot_token=BOT_TOKEN, workdir=str(directory), no_updates=True)
        try:
            await client.start()
            _client = client
            ready.set_result(_loop)
            await shutdown.wait()
        finally:
            _client = None
            if client.is_initialized:
                await client.stop()
            elif client.is_connected:
                await client.disconnect()

    try:
        asyncio.run(lifecycle())
    except BaseException as exc:
        if ready.done():
            raise
        ready.set_exception(exc)


def start():
    global _session, _executor, _runner, _ready, _shutdown
    if _runner is not None:
        return
    _session = WorkerSession()
    try:
        directory = _session.acquire()
        _ready = Future()
        _shutdown = asyncio.Event()
        _executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="telegram")
        # Kurigram's synchronous methods submit calls to the loop recorded by start().
        _runner = _executor.submit(_run_client, directory, _ready, _shutdown)
        _ready.result()
    except BaseException:
        stop()
        raise


def stop():
    global _loop, _session, _executor, _runner, _ready, _shutdown
    try:
        if _runner is not None:
            # This also handles a stop request while authorization is still starting.
            shutdown = _shutdown

            def signal_shutdown(ready):
                if ready.exception() is None:
                    ready.result().call_soon_threadsafe(shutdown.set)

            _ready.add_done_callback(signal_shutdown)
            _runner.result()
    finally:
        if _executor is not None:
            _executor.shutdown()
        if _session is not None:
            _session.close()
        _loop = _session = _executor = _runner = _ready = _shutdown = None


def connected():
    client = _client
    return client is not None and client.is_connected


class ProgressMessage:
    def __init__(self, task):
        self.id = task.message_id
        self.chat = SimpleNamespace(id=task.chat_id, type=enums.ChatType.PRIVATE)
        self.task = task

    def edit_text(self, text):
        try:
            _client.edit_message_text(self.chat.id, self.id, text)
        except FloodWait:
            # Progress is optional; never retry a media upload after an ambiguous result.
            pass


class TrackedClient:
    def __init__(self, client, state, task=None):
        self.client, self.state, self.task = client, state, task
        self.usage_cached = False

    def __getattr__(self, name):
        method = getattr(self.client, name)
        if name not in {
            "send_document",
            "send_audio",
            "send_video",
            "send_animation",
            "send_photo",
            "send_media_group",
        }:
            return method

        def send(*args, **kwargs):
            quota = DemoQuota(self.task) if DEMO_MODE and self.task and not self.usage_cached else None
            if quota:
                quota.reserve()
            if not self.state.transition({"running"}, "uploading"):
                if quota:
                    quota.release()
                raise RuntimeError("Task cannot start another upload")
            try:
                result = method(*args, **kwargs)
            except (FileIdInvalid, FileReferenceEmpty, FileReferenceExpired, FileReferenceInvalid):
                if quota:
                    quota.release()
                self.state.transition({"uploading"}, "running")
                raise
            except RPCError:
                if quota:
                    quota.release()
                raise
            if quota:
                quota.commit()
            messages = result if isinstance(result, list) else [result]
            usage = None
            if self.task is not None:
                media = [
                    next(
                        (
                            getattr(m, kind, None)
                            for kind in ("document", "video", "audio", "animation", "photo")
                            if getattr(m, kind, None)
                        ),
                        None,
                    )
                    for m in messages
                ]
                sizes = [getattr(item, "file_size", None) for item in media]
                if not all(isinstance(size, int) and size >= 0 for size in sizes):
                    raise ValueError("Delivered media has no file size")
                usage = dict(
                    task_id=self.task.task_id,
                    user_id=self.task.user_id,
                    delivered_at=int(time.time()),
                    files=len(messages),
                    bytes=sum(sizes),
                    cached=self.usage_cached,
                )
            if not self.state.transition({"uploading"}, "uploading", usage=usage, message_ids=[m.id for m in messages]):
                raise RuntimeError("Cannot persist confirmed delivery")
            return result

        return send


def deliver(task, state=None):
    from engine.generic import YoutubeDownload
    from engine.direct import DirectDownload
    from engine.security import validate_url
    from engine.pixeldrain import pixeldrain_download
    from engine.krakenfiles import krakenfiles_download
    from urllib.parse import urlparse

    if _client is None:
        raise RuntimeError("Worker Telegram client has not started")
    message = ProgressMessage(task)
    client = TrackedClient(_client, state, task) if state else _client
    validate_url(task.url)
    try:
        # Resolve the peer in this independent session before downloading.
        _client.get_chat(task.chat_id)
        if task.engine == "special":
            host = urlparse(task.url).hostname
            if host in {"pixeldrain.com", "www.pixeldrain.com"}:
                return pixeldrain_download(client, message, task.url)
            if host in {"krakenfiles.com", "www.krakenfiles.com"}:
                return krakenfiles_download(client, message, task.url)
            if host not in {"instagram.com", "www.instagram.com"}:
                raise ValueError("Unsupported special host")
        cls = DirectDownload if task.engine == "direct" else YoutubeDownload
        downloader = cls(client, message, task.url)
        downloader._from_user = task.user_id
        downloader._quality, downloader._format = task.quality, task.format
        downloader.start()
    except DailyLimitReached:
        message.edit_text("Daily download limit reached or slots in use. Resets at 00:00 UTC; cached files remain available.")
        raise
    except FloodWait as exc:
        logging.warning("Worker FloodWait: %s seconds; task not retried", exc.value)
        message.edit_text("❌ Telegram rate limit. Please try later.")
        raise
    except Exception:
        logging.error("Task %s failed; delivery may be uncertain, no automatic retry", task.task_id)
        try:
            message.edit_text("❌ Task failed. Delivery may be uncertain; check the chat before retrying.")
        except Exception:
            pass
        raise
