#!/usr/bin/env python3
# coding: utf-8

# ytdlbot - cache.py


import logging

import fakeredis
import redis

from config import REDIS_HOST


class Redis:
    def __init__(self):
        import os

        self.r = redis.Redis.from_url(
            os.environ.get("CACHE_REDIS_URL") or f"redis://{REDIS_HOST or 'redis'}:6379/1", decode_responses=True
        )
        self.r.ping()

    def __del__(self):
        if hasattr(self, "r"):
            self.r.close()

    def add_cache(self, key, mapping):
        self.r.hset(key, mapping=mapping)

    def get_cache(self, k: str):
        return self.r.hgetall(k)
