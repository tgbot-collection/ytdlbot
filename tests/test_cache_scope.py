import tempfile
import unittest
import json
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock


class CacheScope(unittest.TestCase):
    def downloader(self):
        from engine.direct import DirectDownload

        obj = object.__new__(DirectDownload)
        obj._tempdir = tempfile.TemporaryDirectory()
        obj._chat_id, obj._from_user = 1, 2
        obj._format, obj._quality = "document", "high"
        obj._url = "https://example.org/file?token=secret#fragment"
        obj._redis, obj._bot_msg = Mock(), Mock()
        return obj

    def test_key_is_shared_across_users_and_does_not_expose_url(self):
        obj = self.downloader()
        key = obj._calc_video_key()
        self.assertNotIn("secret", key)
        obj._from_user = 3
        self.assertEqual(key, obj._calc_video_key())
        obj._from_user, obj._chat_id = 2, 4
        self.assertEqual(key, obj._calc_video_key())
        self.assertTrue(key.startswith("ytdl:cache:v4-shared:"))

    def test_key_separates_quality_and_format(self):
        obj = self.downloader()
        key = obj._calc_video_key()
        obj._quality = "low"
        self.assertNotEqual(key, obj._calc_video_key())
        obj._quality, obj._format = "high", "video"
        self.assertNotEqual(key, obj._calc_video_key())

    def test_second_user_reuses_file_id_in_their_chat(self):
        first, second = self.downloader(), self.downloader()
        second._chat_id, second._from_user = 3, 4
        cache = {}
        shared_redis = Mock()
        shared_redis.add_cache.side_effect = lambda key, mapping: cache.update({key: mapping})
        shared_redis.get_cache.side_effect = cache.get
        for obj in (first, second):
            obj._redis = shared_redis
            obj.send_something = Mock(return_value=SimpleNamespace(document=SimpleNamespace(file_id="shared-file")))
        first._upload(["local-file"], {"caption": "first upload"})
        second._start = Mock()
        second.start()
        second._start.assert_not_called()
        sent = second.send_something.call_args.kwargs
        self.assertEqual(sent["chat_id"], 3)
        self.assertEqual(sent["files"], ["shared-file"])
        self.assertTrue(sent["cache"])

    def test_cached_metadata_omits_signed_caption(self):
        obj = self.downloader()
        obj.send_something = Mock(return_value=SimpleNamespace(document=SimpleNamespace(file_id="file")))
        obj._upload(["file"], {"caption": obj._url, "thumb": None})
        mapping = obj._redis.add_cache.call_args.args[1]
        self.assertNotIn("secret", str(mapping))

    def test_invalid_file_id_is_evicted_and_downloaded_again(self):
        from pyrogram.errors import FileIdInvalid

        obj = self.downloader()
        obj._redis.get_cache.return_value = {
            "file_id": json.dumps(["expired"]),
            "meta": json.dumps({"caption": "cached", "media_types": ["document"]}),
        }
        obj._upload = Mock(side_effect=FileIdInvalid())
        obj._start = Mock()
        obj.start()
        obj._redis.r.delete.assert_called_once()
        obj._start.assert_called_once()

    def test_cached_album_preserves_media_types(self):
        from pyrogram import types

        obj = self.downloader()
        obj._client = Mock()
        obj.send_something(
            chat_id=1, files=["photo-id", "video-id"], _type="document", cache=True, media_types=["photo", "video"]
        )
        media = obj._client.send_media_group.call_args.args[1]
        self.assertIsInstance(media[0], types.InputMediaPhoto)
        self.assertIsInstance(media[1], types.InputMediaVideo)

    @unittest.skipUnless(shutil.which("redis-server"), "redis-server unavailable")
    def test_concurrent_same_key_downloads_once(self):
        import redis

        with tempfile.TemporaryDirectory() as directory:
            socket = str(Path(directory) / "redis.sock")
            process = subprocess.Popen(
                ["redis-server", "--port", "0", "--unixsocket", socket, "--save", "", "--appendonly", "no"],
                stdout=subprocess.DEVNULL,
            )
            self.addCleanup(lambda: process.poll() is None and process.terminate())
            try:
                db = redis.Redis(unix_socket_path=socket, decode_responses=True)
                for _ in range(100):
                    try:
                        db.ping()
                        break
                    except redis.ConnectionError:
                        time.sleep(0.02)
                else:
                    self.fail("Redis did not start")
                downloads = []
                objects = [self.downloader(), self.downloader()]
                objects[1]._chat_id, objects[1]._from_user = 3, 4
                for obj in objects:
                    obj._redis = SimpleNamespace(r=db, get_cache=db.hgetall)
                    obj._upload = Mock()

                    def download(obj=obj):
                        downloads.append(1)
                        time.sleep(0.2)
                        db.hset(
                            obj._calc_video_key(),
                            mapping={
                                "file_id": json.dumps(["one"]),
                                "meta": json.dumps({"caption": "cached", "media_types": ["document"]}),
                            },
                        )

                    obj._start = download
                with ThreadPoolExecutor(max_workers=2) as pool:
                    list(pool.map(lambda obj: obj.start(), objects))
                self.assertEqual(len(downloads), 1)
                self.assertEqual(sum(obj._upload.call_count for obj in objects), 1)
            finally:
                process.terminate()
                process.wait(timeout=5)
