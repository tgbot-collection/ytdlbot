import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import fakeredis
import health


class HealthTest(unittest.TestCase):
    def test_worker_requires_own_heartbeat_and_redis(self):
        redis = fakeredis.FakeRedis(decode_responses=True)
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(health, "PATH", Path(directory) / "health.json"),
            patch.dict(os.environ, {"ROLE": "worker"}),
            patch("health.redis.Redis.from_url", return_value=redis),
        ):
            health.PATH.write_text(
                json.dumps(
                    {
                        "pid": os.getpid(),
                        "role": "worker",
                        "time": time.time(),
                        "ready": True,
                        "identifier": "own",
                        "queues": ["downloads"],
                    }
                )
            )
            redis.set("ytdl:worker:downloads:other", "online")
            self.assertFalse(health.check())
            redis.set("ytdl:worker:downloads:own", "online")
            self.assertTrue(health.check())
            with patch.object(redis, "ping", side_effect=ConnectionError):
                with self.assertRaises(ConnectionError):
                    health.check()
            data = json.loads(health.PATH.read_text())
            data["time"] -= 30
            health.PATH.write_text(json.dumps(data))
            self.assertFalse(health.check())


if __name__ == "__main__":
    unittest.main()
