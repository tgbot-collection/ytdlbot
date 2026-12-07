"""Telegram-independent download engines. Caller owns result files until close()."""

import os
import tempfile

import ffmpeg
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import uuid4
import filetype
import yt_dlp
from config import AUDIO_FORMAT, TG_NORMAL_MAX_SIZE
from engine.security import public_get
from utils import is_youtube


@dataclass(frozen=True)
class DownloadTask:
    task_id: str
    chat_id: int
    message_id: int
    user_id: int
    url: str
    engine: str = "generic"
    quality: str = "high"
    format: str = "video"

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        task = cls(**data)
        if task.engine not in {"generic", "direct", "special"} or task.format not in {"video", "audio", "document"}:
            raise ValueError("Invalid task options")
        return task


@dataclass
class DownloadResult:
    files: list[str]


def match_filter(info_dict):
    if info_dict.get("is_live"):
        raise NotImplementedError("Skipping live video")


class DownloadEngine:
    def __init__(self, task, progress=None):
        self._url, self._quality, self._format = task.url, task.quality, task.format
        self._tempdir = tempfile.TemporaryDirectory(prefix="ytdl-")
        self.download_hook = progress or (lambda event: None)

    def close(self):
        self._tempdir.cleanup()

    def run(self, engine="generic"):
        files = self._requests_download() if engine == "direct" else self._download(self._setup_formats())
        if not files:
            raise ValueError("Download produced no files")
        return DownloadResult([str(path) for path in files])

    @staticmethod
    def get_format(m):
        return [
            f"bestvideo[ext=mp4][height={m}]+bestaudio[ext=m4a]",
            f"bestvideo[vcodec^=avc][height={m}]+bestaudio[acodec^=mp4a]/best[vcodec^=avc]/best",
        ]

    def _setup_formats(self) -> list | None:
        if self._format == "audio":
            return ["bestaudio/best"]
        if not is_youtube(self._url):
            return [None]

        quality, format_ = self._quality, self._format
        # quality: high, medium, low, custom
        # format: audio, video, document
        formats = []
        defaults = [
            # webm , vp9 and av01 are not streamable on telegram, so we'll extract only mp4
            "bestvideo[ext=mp4][vcodec!*=av01][vcodec!*=vp09]+bestaudio[ext=m4a]/bestvideo+bestaudio",
            "bestvideo[vcodec^=avc]+bestaudio[acodec^=mp4a]/best[vcodec^=avc]/best",
            None,
        ]
        audio = AUDIO_FORMAT or "m4a"
        maps = {
            "high-audio": [f"bestaudio[ext={audio}]"],
            "high-video": defaults,
            "high-document": defaults,
            "medium-audio": [f"bestaudio[ext={audio}]"],  # no mediumaudio :-(
            "medium-video": self.get_format(720),
            "medium-document": self.get_format(720),
            "low-audio": [f"bestaudio[ext={audio}]"],
            "low-video": self.get_format(480),
            "low-document": self.get_format(480),
            "custom-audio": "",
            "custom-video": "",
            "custom-document": "",
        }

        if quality == "custom":
            pass
            # TODO not supported yet
            # get format from ytdlp, send inlinekeyboard button to user so they can choose
            # another callback will be triggered to download the video
            # available_options = {
            #     "480P": "best[height<=480]",
            #     "720P": "best[height<=720]",
            #     "1080P": "best[height<=1080]",
            # }
            # markup, temp_row = [], []
            # for quality, data in available_options.items():
            #     temp_row.append(types.InlineKeyboardButton(quality, callback_data=data))
            #     if len(temp_row) == 3:  # Add a row every 3 buttons
            #         markup.append(temp_row)
            #         temp_row = []
            # # Add any remaining buttons as the last row
            # if temp_row:
            #     markup.append(temp_row)
            # self._bot_msg.edit_text("Choose the format", reply_markup=types.InlineKeyboardMarkup(markup))
            # return None

        formats.extend(maps[f"{quality}-{format_}"])
        # extend default formats if not high*
        if quality != "high":
            formats.extend(defaults)
        return formats

    def _download(self, formats) -> list:
        output = Path(self._tempdir.name, "%(title).70s.%(ext)s").as_posix()
        ydl_opts = {
            "progress_hooks": [lambda d: self.download_hook(d)],
            "outtmpl": output,
            "restrictfilenames": False,
            "quiet": True,
            "socket_timeout": 30,
            "max_filesize": 2000 * 1024 * 1024,
            "match_filter": match_filter,
        }
        # setup cookies for youtube only
        if is_youtube(self._url):
            if os.path.isfile("youtube-cookies.txt") and os.path.getsize("youtube-cookies.txt") > 100:
                ydl_opts["cookiefile"] = "youtube-cookies.txt"

        if self._url.startswith("https://drive.google.com"):
            # Always use the `source` format for Google Drive URLs.
            formats = ["source"] + formats

        for index, fmt in enumerate(formats):
            ydl_opts["format"] = fmt
            try:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    ydl.download([self._url])
                return self._extract_audio(list(Path(self._tempdir.name).glob("*")))
            except yt_dlp.utils.DownloadError as exc:
                if "Requested format is not available" not in str(exc) or index == len(formats) - 1:
                    raise
        return []

    def _requests_download(self):

        response = public_get(self._url, stream=True)
        response.raise_for_status()
        file = Path(self._tempdir.name).joinpath(uuid4().hex)
        with open(file, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
                if f.tell() > TG_NORMAL_MAX_SIZE:
                    raise ValueError("Download exceeds size limit")
        ext = filetype.guess_extension(file)
        if ext is not None:
            new_name = file.with_suffix(f".{ext}")
            file.rename(new_name)
            file = new_name

        return self._extract_audio([file.as_posix()])

    def _extract_audio(self, files):
        """Produce audio-only files before upload, including for plain video URLs."""
        if getattr(self, "_format", "video") != "audio":
            return files
        extension = AUDIO_FORMAT or "m4a"
        if extension not in {"m4a", "mp3", "wav", "aac", "flac", "opus", "ogg"}:
            raise ValueError("Unsupported AUDIO_FORMAT")
        outputs = []
        for file in files:
            source = Path(file)
            target = source.with_name(source.stem + ".audio." + extension)
            try:
                ffmpeg.input(str(source)).output(str(target), vn=None).run(capture_stdout=True, capture_stderr=True)
            except ffmpeg.Error:
                target.unlink(missing_ok=True)
                raise ValueError("Audio extraction failed; verify that the media contains audio") from None
            source.unlink()
            outputs.append(str(target))
        return outputs
