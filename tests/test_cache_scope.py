import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock


class CacheScope(unittest.TestCase):
    def downloader(self):
        from engine.direct import DirectDownload

        obj = object.__new__(DirectDownload)
        obj._tempdir = tempfile.TemporaryDirectory()
        obj._chat_id, obj._from_user = 1, 2
        obj._format, obj._quality = 'document', 'high'
        obj._url = 'https://example.org/file?token=secret#fragment'
        obj._redis, obj._bot_msg = Mock(), Mock()
        return obj

    def test_key_is_scoped_and_does_not_expose_url(self):
        obj = self.downloader()
        key = obj._calc_video_key()
        self.assertNotIn('secret', key)
        obj._from_user = 3
        self.assertNotEqual(key, obj._calc_video_key())
        obj._from_user, obj._chat_id = 2, 4
        self.assertNotEqual(key, obj._calc_video_key())

    def test_cached_metadata_omits_signed_caption(self):
        obj = self.downloader()
        obj.send_something = Mock(return_value=SimpleNamespace(document=SimpleNamespace(file_id='file')))
        obj._upload(['file'], {'caption': obj._url, 'thumb': None})
        mapping = obj._redis.add_cache.call_args.args[1]
        self.assertNotIn('secret', str(mapping))
