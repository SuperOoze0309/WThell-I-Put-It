"""Cross-process synthetic capture and durable queue tests; no real camera or data."""

from contextlib import closing, contextmanager
from datetime import datetime
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image, ImageChops

import database
import main
from camera_adapter.outbox import CaptureOutbox, OutboxFull
from camera_adapter.sources import SimulatedSource


ROOT = Path(__file__).resolve().parent.parent


class CameraQueueEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.queue_path = self.root / "capture-queue.sqlite3"
        self.image_dir = self.root / "storage" / "snapshots"
        for module, name, value in (
            (database, "DB_PATH", str(self.root / "memory.db")),
            (main, "SNAPSHOT_DIR", str(self.image_dir)),
        ):
            p = patch.object(module, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.client = TestClient(main.app, base_url="http://127.0.0.1:8000")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.env = os.environ.copy()
        self.env["WHERE_DATA_DIR"] = self.temp.name
        self.env["PYTHONIOENCODING"] = "utf-8"

    @contextmanager
    def fault_server(self):
        app = self.client
        state = {"mode": "offline", "calls": [], "cut_key": None}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                content_type = self.headers["Content-Type"]
                key = self.headers.get("Idempotency-Key")
                mode = state["mode"]
                state["calls"].append((mode, key, content_type, body))
                if mode in ("offline", "permanent"):
                    self.send_response(503 if mode == "offline" else 422)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                response = app.post(self.path, content=body, headers={
                    "Content-Type": content_type, "Idempotency-Key": key,
                })
                if mode == "cut_after_commit" and response.status_code == 201:
                    state["cut_key"] = key
                    state["mode"] = "online"
                    self.close_connection = True
                    self.connection.shutdown(socket.SHUT_RDWR)
                    return
                self.send_response(response.status_code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response.content)))
                self.end_headers()
                self.wfile.write(response.content)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", state
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=5)

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "camera_adapter", *args], cwd=ROOT, env=self.env,
            capture_output=True, text=True, encoding="utf-8", timeout=20,
        )

    def queued_rows(self):
        with closing(sqlite3.connect(self.queue_path)) as conn:
            return conn.execute("SELECT request_id, observation_json, image, observed_at, state FROM captures ORDER BY seq").fetchall()

    def test_offline_frames_persist_and_restart_drain_survives_lost_response(self):
        producer = """
import json, sys
from camera_adapter.outbox import CaptureOutbox
from camera_adapter.runner import run_scheduled
from camera_adapter.sources import SimulatedSource
class StopAfterThree(SimulatedSource):
    n = 0
    def capture(self):
        if self.n == 3:
            raise KeyboardInterrupt
        self.n += 1
        return super().capture()
queue = CaptureOutbox(sys.argv[1], sys.argv[2])
result = run_scheduled(queue, sys.argv[2], {'object_name':'synthetic','location_hint':'test shelf'},
                       interval=.1, count=4, attempts=1, timeout=2, retry_delay=0, source=StopAfterThree())
print(json.dumps(result))
"""
        with self.fault_server() as (url, state):
            first = subprocess.run([sys.executable, "-c", producer, str(self.queue_path), url], cwd=ROOT, env=self.env,
                                   capture_output=True, text=True, encoding="utf-8", timeout=15)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(json.loads(first.stdout)["captured"], 3)
            self.assertTrue(json.loads(first.stdout)["interrupted"])
            queued = self.queued_rows()
            self.assertEqual(len(queued), 3)
            self.assertEqual(len({row[0] for row in queued}), 3)
            expected = {key: (json.loads(metadata), image, observed) for key, metadata, image, observed, _ in queued}
            self.assertTrue(all(observation["observed_at"] == observed and image for observation, image, observed in expected.values()))
            self.assertEqual(database.get_stats()["total"], 0)

            state["mode"] = "cut_after_commit"
            second = self.cli("--drain", "--queue", str(self.queue_path), "--url", url,
                              "--attempts", "2", "--timeout", "2", "--retry-delay", "0")
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(json.loads(second.stdout)["queue"]["total"], 0)
            self.assertEqual(self.queued_rows(), [])
            self.assertEqual(database.get_stats()["total"], 3)
            self.assertEqual(len(list(self.image_dir.iterdir())), 3)
            self.assertIn(state["cut_key"], expected)
            delivered = [call for call in state["calls"] if call[0] in ("cut_after_commit", "online")]
            for _, key, content_type, body in delivered:
                self.assertIn(key, expected)
                parsed = BytesParser(policy=default).parsebytes(
                    b"Content-Type: " + content_type.encode("ascii") + b"\r\nMIME-Version: 1.0\r\n\r\n" + body
                )
                parts = {part.get_param("name", header="content-disposition"): part for part in parsed.iter_parts()}
                observation, image, _ = expected[key]
                self.assertEqual(json.loads(parts["observation"].get_content()), observation)
                self.assertEqual(parts["snapshot"].get_payload(decode=True), image)
            lost = [call for call in delivered if call[1] == state["cut_key"]]
            self.assertGreaterEqual(len(lost), 2)
            self.assertEqual(lost[0][2:], lost[1][2:])
            with closing(sqlite3.connect(self.root / "memory.db")) as conn:
                rows = conn.execute("SELECT k.key, o.observed_at, o.image_path FROM idempotency_keys k JOIN observations o ON o.id=k.observation_id").fetchall()
            self.assertEqual({row[0] for row in rows}, set(expected))
            for key, observed, filename in rows:
                self.assertEqual(datetime.fromisoformat(observed), datetime.fromisoformat(expected[key][2]))
                with Image.open(io.BytesIO(expected[key][1])) as source, Image.open(self.image_dir / filename) as stored:
                    self.assertIsNone(ImageChops.difference(source.convert("RGB"), stored.convert("RGB")).getbbox())

    def test_full_queue_retains_existing_frames(self):
        url = "http://127.0.0.1:1"
        queue = CaptureOutbox(self.queue_path, url, max_items=2)
        source = SimulatedSource()
        captures = [source.capture() for _ in range(3)]
        for capture in captures[:2]:
            self.assertTrue(queue.enqueue(capture, {"object_name": "test", "observed_at": capture.observed_at}))
        with self.assertRaises(OutboxFull):
            queue.enqueue(captures[2], {"object_name": "test", "observed_at": captures[2].observed_at})
        reopened = CaptureOutbox(self.queue_path, url)
        self.assertEqual(reopened.counts()["total"], 2)
        self.assertEqual([row[0] for row in self.queued_rows()], [item.request_id for item in captures[:2]])
        self.assertEqual([row[2] for row in self.queued_rows()], [item.image for item in captures[:2]])

    def test_same_scheduled_process_drains_automatically_after_recovery(self):
        with self.fault_server() as (url, state):
            command = [sys.executable, "-m", "camera_adapter", "--interval", "0.1", "--count", "2",
                       "--queue", str(self.queue_path), "--url", url, "--attempts", "1",
                       "--timeout", "2", "--retry-delay", "0"]
            process = subprocess.Popen(command, cwd=ROOT, env=self.env, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try:
                deadline = time.monotonic() + 10
                queued = []
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        self.fail("Scheduled capture exited before the offline backlog was created")
                    if self.queue_path.is_file():
                        try:
                            queued = self.queued_rows()
                        except sqlite3.OperationalError:
                            pass  # Schema initialization can still be in progress.
                    if len(queued) == 2 and state["calls"]:
                        break
                    time.sleep(.05)
                self.assertEqual(len(queued), 2)
                self.assertTrue(state["calls"])
                self.assertTrue(all(call[0] == "offline" for call in state["calls"]))
                self.assertEqual(database.get_stats()["total"], 0)
                expected = {row[0]: row[3] for row in queued}
                state["mode"] = "online"
                stdout, stderr = process.communicate(timeout=15)
                self.assertEqual(process.returncode, 0, stderr.decode(errors="replace"))
                result = json.loads(stdout)
                self.assertEqual((result["captured"], result["delivered"], result["queue"]["total"]), (2, 2, 0))
                self.assertEqual(database.get_stats()["total"], 2)
                self.assertEqual(len(list(self.image_dir.iterdir())), 2)
                with closing(sqlite3.connect(self.root / "memory.db")) as conn:
                    saved = conn.execute("SELECT k.key, o.observed_at FROM idempotency_keys k JOIN observations o ON o.id=k.observation_id").fetchall()
                self.assertEqual({key for key, _ in saved}, set(expected))
                for key, observed in saved:
                    self.assertEqual(datetime.fromisoformat(observed), datetime.fromisoformat(expected[key]))
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate(timeout=5)

    def test_permanent_failure_remains_on_disk_without_automatic_retry(self):
        with self.fault_server() as (url, state):
            queue = CaptureOutbox(self.queue_path, url)
            capture = SimulatedSource().capture()
            queue.enqueue(capture, {"object_name": "test", "observed_at": capture.observed_at})
            state["mode"] = "permanent"
            result = self.cli("--drain", "--queue", str(self.queue_path), "--url", url,
                              "--attempts", "3", "--timeout", "2", "--retry-delay", "0")
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(json.loads(result.stdout)["queue"]["failed"], 1)
            self.assertEqual(len(state["calls"]), 1)
            row = self.queued_rows()[0]
            self.assertEqual((row[0], row[2], row[3], row[4]), (capture.request_id, capture.image, capture.observed_at, "failed"))
            state["mode"] = "online"
            restored = self.cli("--retry-failed", "--drain", "--queue", str(self.queue_path), "--url", url,
                                "--attempts", "2", "--timeout", "2", "--retry-delay", "0")
            self.assertEqual(restored.returncode, 0, restored.stderr)
            self.assertEqual(json.loads(restored.stdout)["queue"]["total"], 0)
            self.assertEqual(database.get_stats()["total"], 1)


if __name__ == "__main__":
    unittest.main()
