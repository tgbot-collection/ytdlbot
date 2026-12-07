"""One client and event loop per solo worker process; uploads stay on this node."""

import asyncio
import logging
from types import SimpleNamespace
from pyrogram import Client, enums
from pyrogram.errors import FloodWait, FileIdInvalid, FileReferenceEmpty, FileReferenceExpired, FileReferenceInvalid
from config import APP_ID, APP_HASH, BOT_TOKEN
from worker_session import WorkerSession

_client = None
_loop = None
_session = None


def start():
    global _client, _loop, _session
    if _client is not None:
        return
    _session = WorkerSession()
    try:
        directory = _session.acquire()
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
        _client = Client("worker", APP_ID, APP_HASH, bot_token=BOT_TOKEN, workdir=str(directory), no_updates=True)
        _client.start()
    except BaseException:
        stop()
        raise


def stop():
    global _client, _loop, _session
    try:
        if _client:
            if _client.is_initialized:
                _client.stop()
            elif _client.is_connected:
                _client.disconnect()
    finally:
        _client = None
        try:
            if _loop:
                _loop.close()
                _loop = None
        finally:
            if _session:
                _session.close()
                _session = None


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
    def __init__(self, client, state):
        self.client, self.state = client, state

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
            if not self.state.transition({"running"}, "uploading"):
                raise RuntimeError("Task cannot start another upload")
            try:
                result = method(*args, **kwargs)
            except (FileIdInvalid, FileReferenceEmpty, FileReferenceExpired, FileReferenceInvalid):
                self.state.transition({"uploading"}, "running")
                raise
            messages = result if isinstance(result, list) else [result]
            self.state.transition({"uploading"}, "uploading", message_ids=[m.id for m in messages])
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
        raise RuntimeError("Use the worker role with the solo pool")
    message = ProgressMessage(task)
    client = TrackedClient(_client, state) if state else _client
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
