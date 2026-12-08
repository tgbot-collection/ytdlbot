#!/usr/local/bin/python3
# coding: utf-8

# ytdlbot - config.py
# 8/28/21 15:01
#

__author__ = "Benny <benny.think@gmail.com>"

import os


def get_env(name: str, default=None):
    val = os.getenv(name, default)
    if val is None:
        return None
    if isinstance(val, str):
        if val.lower() == "true":
            return True
        if val.lower() == "false":
            return False
        if val.isdigit() and name != "AUTHORIZED_USER":
            return int(val)
    return val


# general settings
DEMO_MODE = get_env("DEMO_MODE", False)
DAILY_DOWNLOAD_LIMIT = get_env("DAILY_DOWNLOAD_LIMIT", 3)
if not isinstance(DEMO_MODE, bool):
    raise ValueError("DEMO_MODE must be true or false")
if DEMO_MODE and (type(DAILY_DOWNLOAD_LIMIT) is not int or DAILY_DOWNLOAD_LIMIT < 1):
    raise ValueError("DAILY_DOWNLOAD_LIMIT must be a positive integer")

WORKERS: int = get_env("WORKERS", 100)
APP_ID: int = get_env("APP_ID")
APP_HASH = get_env("APP_HASH")
BOT_TOKEN = get_env("BOT_TOKEN")
OWNER = [int(i.strip()) for i in str(get_env("OWNER", "")).split(",") if i.strip()]
# db settings
AUTHORIZED_USER: str = get_env("AUTHORIZED_USER", "")
DB_DSN = get_env("DB_DSN", "sqlite:///ytdlbot.sqlite")
REDIS_HOST = get_env("REDIS_HOST")

ENABLE_FFMPEG = get_env("ENABLE_FFMPEG")
AUDIO_FORMAT = get_env("AUDIO_FORMAT", "m4a")


TG_NORMAL_MAX_SIZE = 2000 * 1024 * 1024
CAPTION_URL_LENGTH_LIMIT = 150


def validate_config():
    required = {"APP_ID": APP_ID, "APP_HASH": APP_HASH, "BOT_TOKEN": BOT_TOKEN, "OWNER": OWNER, "DB_DSN": DB_DSN}
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise ValueError("Missing required bot configuration: " + ", ".join(missing))
    if not isinstance(APP_ID, int):
        raise ValueError("APP_ID must be an integer")
