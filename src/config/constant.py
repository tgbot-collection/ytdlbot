#!/usr/local/bin/python3
# coding: utf-8

# ytdlbot - constant.py
# 8/16/21 16:59
#

__author__ = "Benny <benny.think@gmail.com>"

import typing

from pyrogram import Client, types


class BotText:
    start = """
    Welcome to YouTube Download bot. Type /help for more information.
    Join https://t.me/ytdlbot0 for updates.\n\n"""

    help = """
1. For YouTube and any websites supported by yt-dlp, just send the link and we will engine and send it to you.

2. For specific links use `/spdl {URL}`. More info at https://github.com/tgbot-collection/ytdlbot#supported-websites 

3. If the bot doesn't work, try again or join https://t.me/ytdlbot0 for updates.

Use /usage to see your personal download counts, files, total size, and cache hits.

4. Want to deploy it yourself?\nHere's the source code: https://github.com/tgbot-collection/ytdlbot
    """

    about = "YouTube Downloader by @BennyThink.\n\nOpen source on GitHub: https://github.com/tgbot-collection/ytdlbot"

    settings = """
Please choose the preferred format and video quality for your video. Video quality selection applies to YouTube. Sending type applies to downloaded media.
Audio mode extracts the audio track; the source must contain audio.
High: 1080P
Medium: 720P
Low: 480P

If you choose to send the video as a document, Telegram client will not be able stream it.

Your current settings:
Video quality: {}
Sending type: {}
"""


class Types:
    Message = typing.Union[types.Message, typing.Coroutine]
    Client = Client
