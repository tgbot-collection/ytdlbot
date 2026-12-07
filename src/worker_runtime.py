"""One client and event loop per solo worker process; uploads stay on this node."""

import asyncio
import logging
from types import SimpleNamespace
from pyrogram import Client, enums
from pyrogram.errors import FloodWait
from config import APP_ID, APP_HASH, BOT_TOKEN

_client = None
_loop = None


def start():
    global _client, _loop
    if _client is not None:
        return
    _loop = asyncio.new_event_loop()
    asyncio.set_event_loop(_loop)
    _client = Client("worker", APP_ID, APP_HASH, bot_token=BOT_TOKEN, in_memory=True, no_updates=True)
    _client.start()


def stop():
    global _client, _loop
    try:
        if _client:
            _client.stop()
    finally:
        _client = None
        if _loop:
            _loop.close()
            _loop = None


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


def deliver(task):
    from engine.generic import YoutubeDownload
    from engine.direct import DirectDownload
    from engine.security import validate_url
    from engine.pixeldrain import pixeldrain_download
    from engine.krakenfiles import krakenfiles_download
    from urllib.parse import urlparse

    if _client is None:
        raise RuntimeError("Use the worker role with the solo pool")
    message = ProgressMessage(task)
    validate_url(task.url)
    try:
        # Resolve the peer in this independent session before downloading.
        _client.get_chat(task.chat_id)
        if task.engine == "special":
            host = urlparse(task.url).hostname
            if host in {"pixeldrain.com", "www.pixeldrain.com"}:
                return pixeldrain_download(_client, message, task.url)
            if host in {"krakenfiles.com", "www.krakenfiles.com"}:
                return krakenfiles_download(_client, message, task.url)
            if host not in {"instagram.com", "www.instagram.com"}:
                raise ValueError("Unsupported special host")
        cls = DirectDownload if task.engine == "direct" else YoutubeDownload
        downloader = cls(_client, message, task.url)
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
