import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.update(APP_ID="123", APP_HASH="test", BOT_TOKEN="123:test", OWNER="1", DB_DSN="sqlite:////tmp/ytdl-tests.db")

from engine.base import BaseDownloader
from engine.direct import DirectDownload
from engine.generic import YoutubeDownload
from engine.krakenfiles import krakenfiles_download
from main import check_link
import yt_dlp


class Regressions(unittest.TestCase):
    def test_direct_renamed_path(self):
        with tempfile.TemporaryDirectory() as temp:
            obj = object.__new__(DirectDownload)
            obj._tempdir = SimpleNamespace(name=temp, cleanup=lambda: None)
            obj._url = "https://example.org/file"
            response = Mock(headers={})
            response.iter_content.return_value = [b"data"]
            with (
                patch("engine.direct.requests.get", return_value=response),
                patch("engine.direct.filetype.guess_extension", return_value="mp4"),
            ):
                path = obj._requests_download()[0]
            self.assertTrue(Path(path).exists())
            self.assertTrue(path.endswith(".mp4"))

    def test_format_fallback(self):
        with tempfile.TemporaryDirectory() as temp:
            obj = object.__new__(YoutubeDownload)
            obj._tempdir, obj._url = SimpleNamespace(name=temp, cleanup=lambda: None), "https://example.org/"
            downloader = Mock()
            downloader.__enter__ = Mock(return_value=downloader)
            downloader.__exit__ = Mock(return_value=False)
            downloader.download.side_effect = [yt_dlp.utils.DownloadError("Requested format is not available"), None]
            with patch("engine.generic.yt_dlp.YoutubeDL", return_value=downloader):
                obj._download(["first", "second"])
            self.assertEqual(downloader.download.call_count, 2)

    def test_kraken_form(self):
        session = Mock()
        session.get.return_value.content = (
            b'<form id="dl-form" action="/submit"><input id="dl-token" value="abc"></form>'
        )
        session.post.return_value.json.return_value = {"url": "https://example.org/file"}
        with (
            patch("engine.krakenfiles.requests.Session", return_value=session),
            patch("engine.krakenfiles.DirectDownload") as direct,
        ):
            krakenfiles_download(Mock(), Mock(), "https://krakenfiles.com/test")
        session.post.assert_called_once_with("https://krakenfiles.com/submit", data={"token": "abc"})
        direct.return_value.start.assert_called_once()

    def test_m3u8_disabled(self):
        with patch("main.M3U8_SUPPORT", False), self.assertRaises(ValueError):
            check_link("https://example.org/test.m3u8")

    def test_album_is_not_cached_as_single_item(self):
        obj = object.__new__(DirectDownload)
        obj._tempdir = tempfile.TemporaryDirectory()
        obj._chat_id, obj._format, obj._url, obj._quality = 1, "document", "https://example.org", "high"
        obj._redis, obj._bot_msg = Mock(), Mock()
        obj.send_something = Mock(
            return_value=[
                SimpleNamespace(document=SimpleNamespace(file_id="one")),
                SimpleNamespace(document=SimpleNamespace(file_id="two")),
            ]
        )
        obj._upload(["one", "two"], {"caption": "caption", "thumb": None})
        obj._redis.add_cache.assert_not_called()

    def test_cleanup_on_failure(self):
        obj = object.__new__(DirectDownload)
        obj._tempdir = tempfile.TemporaryDirectory()
        path = obj._tempdir.name
        obj._from_user = 1
        with patch("engine.base.check_quota", side_effect=RuntimeError("fail")), self.assertRaises(RuntimeError):
            obj.start()
        self.assertFalse(Path(path).exists())


if __name__ == "__main__":
    unittest.main()
