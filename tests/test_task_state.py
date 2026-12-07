import unittest
from unittest.mock import Mock, patch

import fakeredis
from download import DownloadTask
from task_state import TaskState
from worker_runtime import TrackedClient


class TaskReliability(unittest.TestCase):
    def setUp(self):
        self.redis = fakeredis.FakeRedis(decode_responses=True)
        self.state = TaskState('id', self.redis)
        self.state.create()
        self.task = DownloadTask('id', 1, 2, 1, 'https://example.org/file', 'direct')

    def test_duplicate_and_worker_loss_are_not_replayed(self):
        self.assertTrue(self.state.transition({'queued'}, 'running'))
        self.assertFalse(self.state.transition({'queued'}, 'running'))
        self.assertEqual(self.state.read()['status'], 'running')

    def test_upload_disconnect_is_uncertain(self):
        from queue_tasks import execute
        client = Mock()
        client.send_document.side_effect = ConnectionError('disconnected')
        with patch('queue_tasks.TaskState', return_value=self.state), patch('worker_runtime.deliver') as deliver:
            deliver.side_effect = lambda task, state: TrackedClient(client, state).send_document(1, 'file')
            with self.assertRaises(ConnectionError):
                execute.run(self.task.to_dict())
            self.assertEqual(self.state.read()['status'], 'uncertain')
            execute.run(self.task.to_dict())
            client.send_document.assert_called_once()

    def test_records_uploaded_message_id(self):
        self.state.transition({'queued'}, 'running')
        client = Mock()
        client.send_document.return_value.id = 42
        TrackedClient(client, self.state).send_document(1, 'file')
        self.assertEqual(self.state.read()['message_ids'], [42])
