import os
import unittest
from unittest.mock import patch
import fakeredis
from routing import Heartbeat, available, queue_for, worker_queues


class RoutingTests(unittest.TestCase):
    def test_heartbeats_expire_and_are_isolated_by_queue(self):
        db = fakeredis.FakeRedis(decode_responses=True)
        worker = Heartbeat(['video'], db)
        worker.refresh()
        self.assertTrue(available('video', db))
        self.assertFalse(available('audio', db))
        key = next(db.scan_iter(match='ytdl:worker:video:*'))
        self.assertGreater(db.ttl(key), 0)
        worker.stop()
        self.assertFalse(available('video', db))

    def test_configured_routes_and_queues(self):
        with patch.dict(os.environ, {'QUEUE_DIRECT': 'direct', 'WORKER_QUEUES': 'direct,generic'}):
            self.assertEqual(queue_for('direct'), 'direct')
            self.assertEqual(worker_queues(), ['direct', 'generic'])
