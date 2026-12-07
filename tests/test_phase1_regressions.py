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
                patch("download.public_get", return_value=response),
                patch("download.filetype.guess_extension", return_value="mp4"),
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
            with patch("download.yt_dlp.YoutubeDL", return_value=downloader):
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
            patch("engine.krakenfiles.validate_url"),
            patch("engine.krakenfiles.DirectDownload") as direct,
        ):
            krakenfiles_download(Mock(), Mock(), "https://krakenfiles.com/test")
        session.post.assert_called_once_with(
            "https://krakenfiles.com/submit", data={"token": "abc"}, timeout=(10, 30), allow_redirects=False
        )
        direct.return_value.start.assert_called_once()

    def test_album_cache_contains_all_items(self):
        obj = object.__new__(DirectDownload)
        obj._tempdir = tempfile.TemporaryDirectory()
        obj._chat_id, obj._format, obj._url, obj._quality = 1, "document", "https://example.org", "high"
        obj._from_user = 1
        obj._redis, obj._bot_msg = Mock(), Mock()
        obj.send_something = Mock(
            return_value=[
                SimpleNamespace(document=SimpleNamespace(file_id="one")),
                SimpleNamespace(document=SimpleNamespace(file_id="two")),
            ]
        )
        obj._upload(["one", "two"], {"caption": "caption", "thumb": None})
        import json

        mapping = obj._redis.add_cache.call_args.args[1]
        self.assertEqual(json.loads(mapping["file_id"]), ["one", "two"])
        self.assertEqual(json.loads(mapping["meta"])["media_types"], ["document", "document"])

    def test_cleanup_on_failure(self):
        obj = object.__new__(DirectDownload)
        obj._tempdir = tempfile.TemporaryDirectory()
        path = obj._tempdir.name
        obj._from_user = 1
        obj._redis = Mock()
        obj._calc_video_key = Mock(return_value="key")
        with patch.object(obj, "_get_video_cache", side_effect=RuntimeError("fail")), self.assertRaises(RuntimeError):
            obj.start()
        self.assertFalse(Path(path).exists())


if __name__ == "__main__":
    unittest.main()


class SecurityChecks(unittest.TestCase):
    def test_private_and_redirect_rejected(self):
        from engine.security import public_get, validate_url

        for url in ("http://127.0.0.1/", "http://169.254.169.254/", "file:///etc/passwd"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_url(url)
        response = Mock(is_redirect=True, headers={"Location": "http://127.0.0.1/"})
        with (
            patch("engine.security.validate_url", wraps=validate_url) as check,
            patch("engine.security.requests.get", return_value=response),
        ):
            with patch(
                "engine.security.socket.getaddrinfo",
                side_effect=[[(2, 1, 6, "", ("8.8.8.8", 80))], [(2, 1, 6, "", ("127.0.0.1", 80))]],
            ):
                with self.assertRaises(ValueError):
                    public_get("http://example.org/")
            self.assertEqual(check.call_count, 2)

    def test_stream_size_limit(self):
        with tempfile.TemporaryDirectory() as temp:
            obj = object.__new__(DirectDownload)
            obj._tempdir = SimpleNamespace(name=temp, cleanup=lambda: None)
            obj._url = "https://example.org/file"
            response = Mock()
            response.iter_content.return_value = [b"too large"]
            with patch("download.public_get", return_value=response), patch("download.TG_NORMAL_MAX_SIZE", 3):
                with self.assertRaises(ValueError):
                    obj._requests_download()

    def test_unauthorized(self):
        from main import private_use
        from pyrogram import enums

        message = Mock()
        message.chat.type = enums.ChatType.PRIVATE
        message.from_user.id = 2
        with patch("main.AUTHORIZED_USER", "1"):
            handler = Mock()
            private_use(handler)(Mock(), message)
        handler.assert_not_called()
        message.reply_text.assert_called_once()
