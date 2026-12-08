#!/usr/bin/env python3
# coding: utf-8

# ytdlbot - types.py

import hashlib
import json
import logging
import re
import tempfile
import threading
import uuid
from abc import ABC, abstractmethod
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from typing import final
from urllib.parse import urlsplit, urlunsplit

import ffmpeg
import filetype
from pyrogram import enums, types
from pyrogram.errors import FileIdInvalid, FileReferenceEmpty, FileReferenceExpired, FileReferenceInvalid
from tqdm import tqdm

from config import AUDIO_FORMAT, TG_NORMAL_MAX_SIZE, Types
from database import Redis
from database.model import (
    get_format_settings,
    get_quality_settings,
)
from engine.helper import debounce, sizeof_fmt


def generate_input_media(file_paths: list, cap: str) -> list:
    input_media = []
    for path in file_paths:
        mime = filetype.guess_mime(path) or "application/octet-stream"
        if "video" in mime:
            input_media.append(types.InputMediaVideo(media=path))
        elif "image" in mime:
            input_media.append(types.InputMediaPhoto(media=path))
        elif "audio" in mime:
            input_media.append(types.InputMediaAudio(media=path))
        else:
            input_media.append(types.InputMediaDocument(media=path))

    input_media[0].caption = cap
    return input_media


class BaseDownloader(ABC):
    def __init__(self, client: Types.Client, bot_msg: Types.Message, url: str):
        self._client = client
        self._url = url
        # chat id is the same for private chat
        self._chat_id = self._from_user = bot_msg.chat.id
        if bot_msg.chat.type == enums.ChatType.GROUP or bot_msg.chat.type == enums.ChatType.SUPERGROUP:
            # if in group, we need to find out who send the message
            self._from_user = bot_msg.reply_to_message.from_user.id
        if task := getattr(bot_msg, "task", None):
            self._from_user = task.user_id
        self._id = bot_msg.id
        self._tempdir = tempfile.TemporaryDirectory(prefix="ytdl-")
        self._bot_msg: Types.Message = bot_msg
        self._redis = Redis()
        if task := getattr(bot_msg, "task", None):
            self._quality, self._format = task.quality, task.format
        else:
            self._quality = get_quality_settings(self._chat_id)
            self._format = get_format_settings(self._chat_id)

    def __del__(self):
        self._tempdir.cleanup()

    @staticmethod
    def __remove_bash_color(text):
        return re.sub(r"\u001b|\[0;94m|\u001b\[0m|\[0;32m|\[0m|\[0;33m", "", text)

    @staticmethod
    def __tqdm_progress(desc, total, finished, speed="", eta=""):
        def more(title, initial):
            if initial:
                return f"{title} {initial}"
            else:
                return ""

        f = StringIO()
        tqdm(
            total=total,
            initial=finished,
            file=f,
            ascii=False,
            unit_scale=True,
            ncols=30,
            bar_format="{l_bar}{bar} |{n_fmt}/{total_fmt} ",
        )
        raw_output = f.getvalue()
        tqdm_output = raw_output.split("|")
        progress = f"`[{tqdm_output[1]}]`"
        detail = tqdm_output[2].replace("[A", "")
        text = f"""
    {desc}

    {progress}
    {detail}
    {more("Speed:", speed)}
    {more("ETA:", eta)}
        """
        f.close()
        return text

    def download_hook(self, d: dict):
        if d["status"] == "downloading":
            downloaded = d.get("downloaded_bytes", 0)
            total = d.get("total_bytes") or d.get("total_bytes_estimate", 0)

            if max(total, downloaded) > TG_NORMAL_MAX_SIZE:
                msg = f"Your download file size {sizeof_fmt(total)} is too large for Telegram."
                raise Exception(msg)

            # percent = remove_bash_color(d.get("_percent_str", "N/A"))
            speed = self.__remove_bash_color(d.get("_speed_str", "N/A"))
            eta = self.__remove_bash_color(d.get("_eta_str", d.get("eta")))
            text = self.__tqdm_progress("Downloading...", total, downloaded, speed, eta)
            self.edit_text(text)

    def upload_hook(self, current, total):
        text = self.__tqdm_progress("Uploading...", total, current)
        self.edit_text(text)

    @debounce(5)
    def edit_text(self, text: str):
        self._bot_msg.edit_text(text)

    @abstractmethod
    def _setup_formats(self) -> list | None:
        pass

    @abstractmethod
    def _download(self, formats) -> list:
        # responsible for get format and download it
        pass

    @property
    def _methods(self):
        return {
            "document": self._client.send_document,
            "audio": self._client.send_audio,
            "video": self._client.send_video,
            "animation": self._client.send_animation,
            "photo": self._client.send_photo,
        }

    def send_something(self, *, chat_id, files, _type, caption=None, thumb=None, **kwargs):
        if getattr(self, "_cache_lock_lost", None) and self._cache_lock_lost.is_set():
            raise RuntimeError("Cache lock lost")
        self._client.send_chat_action(chat_id, enums.ChatAction.UPLOAD_DOCUMENT)
        is_cache = kwargs.pop("cache", False)
        if getattr(self._bot_msg, "task", None):
            self._client.usage_cached = is_cache
        media_types = kwargs.pop("media_types", [])
        if len(files) > 1:
            if is_cache:
                constructors = {
                    "document": types.InputMediaDocument,
                    "video": types.InputMediaVideo,
                    "audio": types.InputMediaAudio,
                    "photo": types.InputMediaPhoto,
                }
                inputs = [constructors[kind](media=file_id) for kind, file_id in zip(media_types, files, strict=True)]
                inputs[0].caption = caption
            else:
                inputs = generate_input_media(files, caption)
            return self._client.send_media_group(chat_id, inputs)
        else:
            return self._methods[_type](
                chat_id,
                files[0],
                caption=caption,
                thumb=thumb,
                progress=self.upload_hook,
                # progress_args=(self._bot_msg,),
                **kwargs,
            )

    def get_metadata(self):
        video_path = list(Path(self._tempdir.name).glob("*"))[0]
        filename = Path(video_path).name
        width = height = duration = 0
        try:
            video_streams = ffmpeg.probe(video_path, select_streams="v")
            for item in video_streams.get("streams", []):
                height = item["height"]
                width = item["width"]
            duration = int(float(video_streams["format"]["duration"]))
        except Exception as e:
            logging.error("Error while getting metadata: %s", e)
        try:
            thumb = Path(video_path).parent.joinpath(f"{uuid.uuid4().hex}-thunmnail.png").as_posix()
            # A thumbnail's width and height should not exceed 320 pixels.
            ffmpeg.input(video_path, ss=duration / 2).filter(
                "scale",
                "if(gt(iw,ih),300,-1)",  # If width > height, scale width to 320 and height auto
                "if(gt(iw,ih),-1,300)",
            ).output(thumb, vframes=1).run()
        except ffmpeg._run.Error:
            thumb = None

        caption = f"{self._url}\n{filename}\n\nResolution: {width}x{height}\nDuration: {duration} seconds"
        return dict(height=height, width=width, duration=duration, thumb=thumb, caption=caption)

    def _upload(self, files=None, meta=None):
        if files is None:
            files = list(Path(self._tempdir.name).glob("*"))
        if meta is None:
            meta = self.get_metadata()

        success = SimpleNamespace(document=None, video=None, audio=None, animation=None, photo=None)
        if self._format == "document":
            logging.info("Sending as document")
            success = self.send_something(
                chat_id=self._chat_id,
                files=files,
                _type="document",
                thumb=meta.get("thumb"),
                force_document=True,
                caption=meta["caption"],
                cache=meta.get("cache", False),
                media_types=meta.get("media_types", []),
            )
        elif self._format == "audio":
            logging.info("Sending as audio")
            success = self.send_something(
                chat_id=self._chat_id,
                files=files,
                _type="audio",
                caption=meta["caption"],
                cache=meta.get("cache", False),
                media_types=meta.get("media_types", []),
            )
        elif self._format == "video":
            logging.info("Sending as video")
            success = self.send_something(chat_id=self._chat_id, files=files, _type="video", **meta)
        else:
            logging.error("Unknown upload format settings")
            return

        video_key = self._calc_video_key()
        messages = success if isinstance(success, list) else [success]
        media = [
            next(
                (
                    (name, getattr(msg, name))
                    for name in ("document", "video", "audio", "animation", "photo")
                    if getattr(msg, name, None)
                ),
                None,
            )
            for msg in messages
        ]
        ids = [item[1].file_id for item in media if item is not None]
        if len(ids) != len(messages):
            raise ValueError("Upload returned no media identifier")
        mapping = {
            "file_id": json.dumps(ids),
            "meta": json.dumps(
                {
                    **{k: v for k, v in meta.items() if k not in {"thumb", "caption", "cache", "media_types"}},
                    "caption": "Cached media",
                    "media_types": [item[0] for item in media],
                },
                ensure_ascii=False,
            ),
        }

        if len(ids) == 1 or all(item[0] != "animation" for item in media):
            self._redis.add_cache(video_key, mapping)
        # change progress bar to done
        self._bot_msg.edit_text("✅ Success")
        return success

    def _get_video_cache(self):
        return self._redis.get_cache(self._calc_video_key())

    def _calc_video_key(self):
        parsed = urlsplit(self._url)
        normalized = urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path, parsed.query, ""))
        values = [normalized, self._quality, self._format, str(AUDIO_FORMAT)]
        version = "v4-shared"
        return (
            "ytdl:cache:" + version + ":" + hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()
        )

    @final
    def start(self):
        lock = self._redis.r.lock(
            self._calc_video_key() + ":lock", timeout=120, blocking_timeout=120, thread_local=False
        )
        acquired = False
        stop = threading.Event()
        self._cache_lock_lost = threading.Event()
        thread = None

        def renew():
            while not stop.wait(30):
                try:
                    if not lock.extend(120, replace_ttl=True):
                        self._cache_lock_lost.set()
                        return
                except Exception:
                    self._cache_lock_lost.set()
                    return

        try:
            acquired = lock.acquire()
            if not acquired:
                raise RuntimeError("A matching download is already in progress")
            thread = threading.Thread(target=renew, daemon=True)
            thread.start()
            if cache := self._get_video_cache():
                meta, file_id = json.loads(cache["meta"]), json.loads(cache["file_id"])
                if file_id and all(file_id) and len(meta.get("media_types", [])) == len(file_id):
                    meta["cache"] = True
                    try:
                        self._upload(file_id, meta)
                    except (FileIdInvalid, FileReferenceEmpty, FileReferenceExpired, FileReferenceInvalid):
                        self._redis.r.delete(self._calc_video_key())
                        self._start()
                else:
                    self._start()
            else:
                self._start()
        finally:
            stop.set()
            if thread:
                thread.join()
            if acquired:
                try:
                    lock.release()
                except Exception:
                    logging.warning("Cache lock was lost before release")
            self._tempdir.cleanup()

    @abstractmethod
    def _start(self):
        pass
