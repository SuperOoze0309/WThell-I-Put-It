"""End-to-end camera-adapter retries using only synthetic images and a temporary database."""

from contextlib import contextmanager
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import database
import main
from camera_adapter.client import UploadError, save_capture
from camera_adapter.sources import SimulatedSource


class CameraAdapterTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.image_dir = Path(folder) / "storage" / "snapshots"
        # Runtime paths are resolved at import time; mirror the same configured
        # paths in this process while keeping every file under a temporary root.
        self.enterContext(patch.dict(os.environ, {"WHERE_DATA_DIR": folder}))
        self.enterContext(patch.object(database, "DB_PATH", os.path.join(folder, "memory.db")))
        self.enterContext(patch.object(main, "SNAPSHOT_DIR", str(self.image_dir)))
        self.client = self.enterContext(TestClient(main.app, base_url="http://127.0.0.1:8000"))

    @contextmanager
    def fault_server(self, mode):
        """Forward to the actual app but cut one connection at a chosen point."""
        app = self.client
        attempts = []
        forwarded_statuses = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                key = self.headers.get("Idempotency-Key")
                content_type = self.headers["Content-Type"]
                attempts.append((key, content_type, body))
                first = len(attempts) == 1
                if first and mode == "before_commit":
                    self.close_connection = True
                    self.connection.shutdown(socket.SHUT_RDWR)
                    return
                if mode == "permanent_error":
                    self.send_response(422)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                response = app.post(
                    self.path, content=body,
                    headers={"Content-Type": content_type, "Idempotency-Key": key},
                )
                forwarded_statuses.append(response.status_code)
                if first and mode in ("after_commit", "after_commit_remove_photo"):
                    assert response.status_code == 201
                    if mode == "after_commit_remove_photo":
                        obs_id = response.json()["id"]
                        assert app.delete(f"/api/observations/{obs_id}/snapshot").status_code == 200
                    self.close_connection = True
                    self.connection.shutdown(socket.SHUT_RDWR)
                    return
                result = response.content
                self.send_response(response.status_code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(result)))
                self.end_headers()
                self.wfile.write(result)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", attempts, forwarded_statuses
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def assert_same_capture(self, attempts, capture):
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0], attempts[1], "Retries must resend identical key, content type and bytes")
        key, content_type, body = attempts[0]
        self.assertEqual(key, capture.request_id)
        parsed = BytesParser(policy=default).parsebytes(
            b"Content-Type: " + content_type.encode("ascii") + b"\r\nMIME-Version: 1.0\r\n\r\n" + body
        )
        parts = {part.get_param("name", header="content-disposition"): part for part in parsed.iter_parts()}
        observation = json.loads(parts["observation"].get_content())
        self.assertEqual(observation["observed_at"], capture.observed_at)
        self.assertEqual(parts["snapshot"].get_payload(decode=True), capture.image)

    def run_retry_case(self, mode):
        capture = SimulatedSource().capture()
        observation = {"object_name": "synthetic", "location_hint": "test shelf", "observed_at": capture.observed_at}
        retries = []
        with self.fault_server(mode) as (url, attempts, forwarded_statuses):
            result = save_capture(
                url, observation, capture.image, capture.content_type, capture.request_id,
                attempts=3, timeout=2, retry_delay=0,
                on_retry=lambda *args: retries.append(args),
            )
            self.assert_same_capture(attempts, capture)
            self.assertEqual(forwarded_statuses, [201, 201] if mode == "after_commit" else [201])
        self.assertEqual(len(retries), 1)
        records = database.get_observations()
        self.assertEqual(len(records), 1)
        self.assertEqual(result["id"], records[0]["id"])
        self.assertEqual(records[0]["observed_at"], capture.observed_at)
        files = list(self.image_dir.iterdir())
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].name, records[0]["image_path"])

    def test_connection_failure_then_retry(self):
        self.run_retry_case("before_commit")

    def test_response_lost_after_commit_then_retry(self):
        self.run_retry_case("after_commit")

    def test_retry_confirms_record_after_its_photo_was_removed(self):
        capture = SimulatedSource().capture()
        with self.fault_server("after_commit_remove_photo") as (url, attempts, statuses):
            result = save_capture(url, {"object_name": "synthetic"}, capture.image,
                                  capture.content_type, capture.request_id,
                                  attempts=2, timeout=2, retry_delay=0)
        self.assertEqual(statuses, [201, 201])
        self.assertEqual(attempts[0], attempts[1])
        self.assertEqual(result["image_path"], "")
        self.assertEqual(database.get_stats()["total"], 1)
        self.assertEqual(list(self.image_dir.iterdir()), [])

    def test_permanent_error_is_not_retried(self):
        capture = SimulatedSource().capture()
        with self.fault_server("permanent_error") as (url, attempts, forwarded_statuses):
            with self.assertRaises(UploadError) as error:
                save_capture(url, {"object_name": "synthetic", "observed_at": capture.observed_at},
                             capture.image, capture.content_type, capture.request_id,
                             attempts=3, timeout=2, retry_delay=0)
            self.assertEqual(error.exception.status_code, 422)
            self.assertFalse(error.exception.retryable)
            self.assertEqual(error.exception.request_id, capture.request_id)
            self.assertEqual(len(attempts), 1)
            self.assertEqual(forwarded_statuses, [])
        self.assertEqual(database.get_stats()["total"], 0)
        self.assertEqual(list(self.image_dir.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
