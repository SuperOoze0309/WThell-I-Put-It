"""Durable capture queue tests. Only temporary databases/images are used."""
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from camera_adapter.outbox import (CaptureOutbox, OutboxBindingError, OutboxConflict, OutboxError,
                                    OutboxFull, OutboxInvalidError, OutboxOversized)
from camera_adapter.sources import Capture, SimulatedSource


class CaptureOutboxTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name, "queue.sqlite")
        self.url = "http://localhost:8000"

    def event(self, key="capture-1"):
        base = SimulatedSource().capture()
        capture = Capture(base.image, base.content_type, base.observed_at, key)
        return capture, {"object_name": "keys", "location_hint": "desk", "observed_at": capture.observed_at}

    def test_enqueue_reopen_exact_payload_duplicate_and_bounds(self):
        queue = CaptureOutbox(self.path, self.url, max_items=1, max_bytes=4096)
        capture, metadata = self.event()
        self.assertTrue(queue.enqueue(capture, metadata))
        self.assertFalse(queue.enqueue(capture, dict(reversed(list(metadata.items())))))
        self.assertEqual(queue.counts()["total"], 1)
        self.assertFalse(queue.has_capacity())
        with self.assertRaises(OutboxConflict):
            queue.enqueue(capture, {**metadata, "location_hint": "changed"})
        another, other_metadata = self.event("capture-2")
        with self.assertRaises(OutboxFull):
            queue.enqueue(another, other_metadata)
        reopened = CaptureOutbox(self.path, "http://127.0.0.1:8000")
        self.assertEqual((reopened.max_items, reopened.max_bytes), (1, 4096))
        item = reopened.claim_ready()
        self.assertEqual(item.image, capture.image)
        self.assertEqual(item.observation, metadata)
        self.assertEqual((item.content_type, item.observed_at, item.request_id),
                         (capture.content_type, capture.observed_at, capture.request_id))
        self.assertTrue(reopened.ack(item.request_id, item.lease_token))
        self.assertTrue(reopened.has_capacity())
        self.assertEqual(reopened.counts()["total"], 0)

    def test_oversized_and_invalid_capture_do_not_mutate_queue(self):
        queue = CaptureOutbox(self.path, self.url, max_bytes=10)
        capture, metadata = self.event()
        with self.assertRaises(OutboxOversized):
            queue.enqueue(capture, metadata)
        self.assertEqual(queue.counts()["total"], 0)
        with self.assertRaises(OutboxInvalidError):
            queue.enqueue(capture, {**metadata, "observed_at": "different"})
        with self.assertRaises(OutboxInvalidError):
            queue.enqueue(Capture(b"not an image", "image/png", capture.observed_at, "id"), metadata)
        self.assertEqual(queue.counts()["total"], 0)

    def test_lease_timeout_reclaims_token_and_stale_owner_cannot_ack(self):
        queue = CaptureOutbox(self.path, self.url)
        capture, metadata = self.event()
        with patch("camera_adapter.outbox.time.time", return_value=1000):
            queue.enqueue(capture, metadata)
            first = queue.claim_ready(lease_seconds=10)
            self.assertEqual(first.attempts, 1)
            self.assertIsNone(queue.claim_ready())
        with patch("camera_adapter.outbox.time.time", return_value=1011):
            reopened = CaptureOutbox(self.path, self.url)
            second = reopened.claim_ready()
            self.assertEqual(second.attempts, 2)
            self.assertNotEqual(first.lease_token, second.lease_token)
            self.assertFalse(queue.ack(first.request_id, first.lease_token))
            self.assertFalse(queue.mark_retry(first.request_id, first.lease_token, 0, "failed"))
            self.assertTrue(reopened.ack(second.request_id, second.lease_token))
        self.assertEqual(queue.counts()["total"], 0)

    def test_expired_owner_can_ack_only_if_not_reclaimed(self):
        queue = CaptureOutbox(self.path, self.url)
        capture, metadata = self.event()
        with patch("camera_adapter.outbox.time.time", return_value=1000):
            queue.enqueue(capture, metadata)
            item = queue.claim_ready(lease_seconds=1)
        with patch("camera_adapter.outbox.time.time", return_value=1002):
            self.assertTrue(queue.ack(item.request_id, item.lease_token))
            self.assertIsNone(queue.claim_ready())

    def test_retry_backoff_and_failed_items_persist(self):
        queue = CaptureOutbox(self.path, self.url)
        capture, metadata = self.event()
        with patch("camera_adapter.outbox.time.time", return_value=1000):
            queue.enqueue(capture, metadata)
            first = queue.claim_ready()
            self.assertTrue(queue.mark_retry(first.request_id, first.lease_token, 30, "temporary"))
            self.assertIsNone(queue.claim_ready())
        with patch("camera_adapter.outbox.time.time", return_value=1031):
            second = CaptureOutbox(self.path, self.url).claim_ready()
            self.assertEqual(second.attempts, 2)
            self.assertTrue(queue.mark_failed(second.request_id, second.lease_token, "HTTP 422"))
            self.assertEqual(queue.counts()["failed"], 1)
            self.assertEqual(queue.failed_items(), [{"request_id": capture.request_id, "attempts": 2, "last_error": "HTTP 422"}])
            self.assertIsNone(queue.claim_ready())
            self.assertEqual(queue.retry_all_failed(), 1)
            third = queue.claim_ready()
            self.assertEqual(third.image, capture.image)
            self.assertEqual(third.observation, metadata)
            self.assertEqual(third.attempts, 3)
            self.assertTrue(queue.ack(third.request_id, third.lease_token))

    def test_backend_binding_capacity_and_unrelated_database_protection(self):
        queue = CaptureOutbox(self.path, self.url, max_items=2, max_bytes=8192)
        self.assertEqual(queue.base_url, "http://127.0.0.1:8000")
        CaptureOutbox(self.path, "http://127.0.0.1:8000")
        with self.assertRaises(OutboxBindingError):
            CaptureOutbox(self.path, "http://127.0.0.1:8001")
        with self.assertRaises(OutboxBindingError):
            CaptureOutbox(self.path, self.url, max_items=3)
        for url in ("http://example.com:8000", "https://localhost:8000", "http://localhost", "http://localhost:8000/path"):
            with self.assertRaises(OutboxInvalidError):
                CaptureOutbox(Path(self.tmp.name, "other.sqlite"), url)
        unrelated = Path(self.tmp.name, "memory.db")
        with closing(sqlite3.connect(unrelated)) as conn, conn:
            conn.execute("CREATE TABLE observations (id INTEGER PRIMARY KEY, value TEXT)")
            conn.execute("INSERT INTO observations VALUES (1, 'untouched')")
        before = unrelated.read_bytes()
        with self.assertRaises(OutboxBindingError):
            CaptureOutbox(unrelated, self.url)
        self.assertEqual(unrelated.read_bytes(), before)
        with closing(sqlite3.connect(unrelated)) as conn:
            self.assertEqual(conn.execute("SELECT value FROM observations").fetchone()[0], "untouched")

    def test_concurrent_processes_enqueue_and_claim_only_once(self):
        queue = CaptureOutbox(self.path, self.url)
        source = r'''
import os, pathlib, sys, time
from camera_adapter.outbox import CaptureOutbox
from camera_adapter.sources import Capture, _synthetic_png
folder, index = sys.argv[1:]
q=CaptureOutbox(pathlib.Path(folder,'queue.sqlite'), 'http://localhost:8000')
pathlib.Path(folder, 'ready-'+index).touch()
while not pathlib.Path(folder,'go').exists(): time.sleep(.005)
capture=Capture(_synthetic_png(),'image/png','2026-12-02T10:00:00+00:00','same-id')
inserted=q.enqueue(capture, {'object_name':'same','observed_at':capture.observed_at})
item=q.claim_ready()
print(('1' if inserted else '0') + ('1' if item else '0'))
'''
        processes = [subprocess.Popen([sys.executable, "-c", source, self.tmp.name, str(i)], cwd=ROOT,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE) for i in range(6)]
        try:
            deadline = time.monotonic() + 15
            while not all(Path(self.tmp.name, f"ready-{i}").exists() for i in range(6)) and time.monotonic() < deadline:
                time.sleep(.02)
            self.assertTrue(all(Path(self.tmp.name, f"ready-{i}").exists() for i in range(6)))
            Path(self.tmp.name, "go").touch()
            results = []
            for proc in processes:
                output, error = proc.communicate(timeout=20)
                self.assertEqual(proc.returncode, 0, error.decode(errors="replace"))
                results.append(output.decode().strip())
            self.assertEqual(sum(item[0] == "1" for item in results), 1)
            self.assertEqual(sum(item[1] == "1" for item in results), 1)
            self.assertEqual(queue.counts()["leased"], 1)
        finally:
            for proc in processes:
                if proc.poll() is None:
                    proc.kill()
                proc.communicate(timeout=5)

    def test_process_exit_recovers_committed_capture_and_expired_lease(self):
        source = r'''
import os, pathlib, sys
from camera_adapter.outbox import CaptureOutbox
from camera_adapter.sources import Capture, _synthetic_png
folder=sys.argv[1]
q=CaptureOutbox(pathlib.Path(folder,'queue.sqlite'), 'http://localhost:8000')
capture=Capture(_synthetic_png(),'image/png','2026-12-02T10:00:00+00:00','crash-id')
q.enqueue(capture, {'object_name':'persisted','observed_at':capture.observed_at})
item=q.claim_ready(lease_seconds=60)
print(item.lease_token, flush=True)
os._exit(0)
'''
        result = subprocess.run([sys.executable, "-c", source, self.tmp.name], cwd=ROOT,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        old_token = result.stdout.decode().strip()
        queue = CaptureOutbox(self.path, self.url)
        self.assertEqual(queue.counts()["leased"], 1)
        with patch("camera_adapter.outbox.time.time", return_value=time.time() + 120):
            recovered = queue.claim_ready()
            self.assertEqual(recovered.request_id, "crash-id")
            self.assertEqual(recovered.attempts, 2)
            self.assertFalse(queue.ack("crash-id", old_token))
            self.assertTrue(queue.ack("crash-id", recovered.lease_token))
        self.assertEqual(queue.counts()["total"], 0)

    def test_lost_or_corrupt_queue_is_not_silently_replaced_or_dropped(self):
        path = Path(self.tmp.name, "带空格 %#", "queue.sqlite")
        queue = CaptureOutbox(path, self.url)
        capture, metadata = self.event()
        queue.enqueue(capture, metadata)
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.execute("UPDATE captures SET observation_json = '{' WHERE request_id = ?", (capture.request_id,))
        with self.assertRaises(OutboxError):
            queue.claim_ready()
        self.assertEqual(queue.counts()["pending"], 1)
        path.unlink()
        with self.assertRaises(OutboxError):
            queue.counts()
        self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
