"""Atomic UTC daily quota, including outstanding deliveries across midnight."""

from config import DEMO_MODE, DAILY_DOWNLOAD_LIMIT
from task_state import connection

_SCRIPT = """
local now = tonumber(redis.call('TIME')[1])
local day = math.floor(now / 86400)
local key = KEYS[1]
if tonumber(redis.call('HGET', key, 'day')) ~= day then
    redis.call('HSET', key, 'day', day, 'success', 0)
end
local field = 'task:' .. ARGV[2]
local pending = tonumber(redis.call('HGET', key, 'pending') or '0')
local held = redis.call('HEXISTS', key, field) == 1
if ARGV[1] == 'reserve' then
    if held then return 1 end
    local success = tonumber(redis.call('HGET', key, 'success') or '0')
    if success + pending >= tonumber(ARGV[3]) then return 0 end
    redis.call('HSET', key, field, 1)
    redis.call('HINCRBY', key, 'pending', 1)
    redis.call('PERSIST', key)
elseif held then
    redis.call('HDEL', key, field)
    redis.call('HINCRBY', key, 'pending', -1)
    if ARGV[1] == 'commit' then redis.call('HINCRBY', key, 'success', 1) end
end
if tonumber(redis.call('HGET', key, 'pending') or '0') == 0 then
    redis.call('EXPIREAT', key, (day + 1) * 86400)
end
return 1
"""


class DailyLimitReached(Exception):
    pass


class DemoQuota:
    def __init__(self, task, client=None):
        self.task = task
        self.client = client

    def _change(self, operation):
        client = self.client if self.client is not None else connection()
        return client.eval(
            _SCRIPT,
            1,
            f"ytdl:demo:quota:{self.task.user_id}",
            operation,
            self.task.task_id,
            DAILY_DOWNLOAD_LIMIT,
        )

    def reserve(self):
        if not self._change("reserve"):
            raise DailyLimitReached()

    def commit(self):
        self._change("commit")

    def release(self):
        self._change("release")
