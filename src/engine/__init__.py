#!/usr/bin/env python3
# coding: utf-8

# ytdlbot - __init__.py.py

from urllib.parse import urlparse

from engine.generic import YoutubeDownload
from engine.direct import DirectDownload
from engine.pixeldrain import pixeldrain_download
from engine.instagram import InstagramDownload
from engine.krakenfiles import krakenfiles_download


def youtube_entrance(client, bot_message, url):
    youtube = YoutubeDownload(client, bot_message, url)
    youtube.start()


def direct_entrance(client, bot_message, url):
    dl = DirectDownload(client, bot_message, url)
    dl.start()


def special_download_entrance(client, bot_message, url):
    """Specific link downloader"""
    domain = urlparse(url).hostname
    if domain in {"youtube.com", "www.youtube.com", "youtu.be"}:
        raise ValueError("ERROR: For Youtube links, just send the link.")
    elif domain in {"instagram.com", "www.instagram.com"}:
        dl = YoutubeDownload(client, bot_message, url)
        dl.start()
    elif domain in {"pixeldrain.com", "www.pixeldrain.com"}:
        return pixeldrain_download(client, bot_message, url)
    elif domain in {"krakenfiles.com", "www.krakenfiles.com"}:
        return krakenfiles_download(client, bot_message, url)
    else:
        raise ValueError("No specific link function found for this host")
