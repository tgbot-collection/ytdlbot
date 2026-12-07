"""Direct HTTP engine adapter."""

from download import DownloadEngine
from engine.base import BaseDownloader


class DirectDownload(BaseDownloader):
    _requests_download = DownloadEngine._requests_download
    _extract_audio = DownloadEngine._extract_audio

    def _setup_formats(self):
        return None

    def _download(self, formats=None):
        return self._requests_download()

    def _start(self):
        self._download()
        self._upload()
