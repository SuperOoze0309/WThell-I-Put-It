"""Multipart record + snapshot creation tests; uses temporary storage only."""
import asyncio
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from PIL import Image

import database
import main
import snapshots


def jpeg():
    out = io.BytesIO()
    exif = Image.Exif()
    exif[271] = "private camera"
    Image.new("RGB", (12, 8), "blue").save(out, format="JPEG", exif=exif)
    return out.getvalue()


def parts(observation, photo=None, content_type="image/jpeg"):
    return {
        "observation": (None, observation),
        "snapshot": ("camera.jpg", jpeg() if photo is None else photo, content_type),
    }


class AtomicSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.image_dir = os.path.join(self.tmp.name, "images")
        db_patch = patch.object(database, "DB_PATH", os.path.join(self.tmp.name, "memory.db"))
        image_patch = patch.object(main, "SNAPSHOT_DIR", self.image_dir)
        db_patch.start()
        image_patch.start()
        self.addCleanup(db_patch.stop)
        self.addCleanup(image_patch.stop)
        database.init_db()
        self.client = TestClient(main.app, base_url="http://localhost", raise_server_exceptions=False)
        self.addCleanup(self.client.close)
        self.url = "/api/observations/with-snapshot"

    def assert_empty(self):
        self.assertEqual(database.get_stats()["total"], 0)
        self.assertEqual(os.listdir(self.image_dir) if os.path.exists(self.image_dir) else [], [])

    def test_success_saves_one_record_and_photo_and_strips_exif(self):
        value = json.dumps({"object_name": "keys", "location_hint": "desk", "observed_at": "2026-12-01T15:30:00-08:00"})
        response = self.client.post(self.url, files=parts(value))
        self.assertEqual(response.status_code, 201, response.text)
        obs = response.json()
        self.assertEqual(obs["observed_at"], "2026-12-01T23:30:00+00:00")
        self.assertTrue(obs["image_path"].startswith("where-"))
        self.assertEqual(database.get_stats()["total"], 1)
        self.assertEqual(self.client.get(f"/api/observations/{obs['id']}").json(), obs)
        image = self.client.get("/api/snapshots/" + obs["image_path"])
        with Image.open(io.BytesIO(image.content)) as stored:
            self.assertEqual(stored.size, (12, 8))
            self.assertFalse(stored.getexif())
        self.assertEqual(len(os.listdir(self.image_dir)), 1)

    def test_invalid_observation_or_image_leaves_no_record_or_file(self):
        cases = [
            (parts('{"object_name":', jpeg()), 422),
            (parts(json.dumps({"object_name": ""})), 422),
            (parts(json.dumps({"object_name": "keys", "image_path": "evil.jpg"})), 422),
            (parts(json.dumps({"object_name": "keys"}), b"not an image"), 422),
            (parts(json.dumps({"object_name": "keys"}), jpeg(), "image/png"), 422),
            (parts(json.dumps({"object_name": "keys"}), jpeg(), "image/gif"), 415),
            (parts(json.dumps({"object_name": "keys"}), b"x" * (snapshots.MAX_BYTES + 1)), 413),
        ]
        for files, expected in cases:
            response = self.client.post(self.url, files=files)
            self.assertEqual(response.status_code, expected, response.text)
            self.assert_empty()

    def test_malformed_duplicate_missing_and_incomplete_form_are_rejected(self):
        value = json.dumps({"object_name": "keys"})
        self.assertEqual(self.client.post(self.url, json={"observation": value}).status_code, 415)
        self.assertEqual(self.client.post(self.url, files={"observation": (None, value)}).status_code, 422)
        repeated = [("observation", (None, value)), ("observation", (None, value)), ("snapshot", ("x.jpg", jpeg(), "image/jpeg"))]
        self.assertEqual(self.client.post(self.url, files=repeated).status_code, 400)
        prefix = (b'--test\r\nContent-Disposition: form-data; name="observation"\r\n\r\n'
                  + value.encode() + b'\r\n--test\r\nContent-Disposition: form-data; name="snapshot"; filename="x.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'
                  + jpeg() + b'\r\n--test\r\n')
        response = self.client.post(self.url, content=prefix, headers={"Content-Type": "multipart/form-data; boundary=test"})
        self.assertEqual(response.status_code, 400, response.text)
        self.assert_empty()

    def test_insert_failure_cleans_file_but_uncertain_commit_keeps_reference(self):
        value = json.dumps({"object_name": "keys"})
        with patch.object(database, "add_observation", side_effect=RuntimeError("failure")):
            self.assertEqual(self.client.post(self.url, files=parts(value)).status_code, 500)
        self.assert_empty()
        real_insert = database.add_observation
        def insert_then_raise(data):
            real_insert(data)
            raise RuntimeError("injected post-commit error")
        with patch.object(database, "add_observation", side_effect=insert_then_raise):
            self.assertEqual(self.client.post(self.url, files=parts(value)).status_code, 500)
        rows = database.get_observations()
        self.assertEqual(len(rows), 1)
        self.assertTrue(os.path.isfile(os.path.join(self.image_dir, rows[0]["image_path"])))

    def test_over_limit_chunked_request_closes_temporary_upload(self):
        opened = []
        real_temp = tempfile.SpooledTemporaryFile
        def track_temp(*args, **kwargs):
            file = real_temp(*args, **kwargs)
            opened.append(file)
            return file
        class ChunkedBody(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield (b'--test\r\nContent-Disposition: form-data; name="snapshot"; filename="x.jpg"\r\n'
                       b'Content-Type: image/jpeg\r\n\r\n' + b'x' * 128)
                yield b'x' * 2048
        async def request():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://localhost") as client:
                return await client.post(self.url, content=ChunkedBody(), headers={"Content-Type": "multipart/form-data; boundary=test"})
        with patch("starlette.formparsers.SpooledTemporaryFile", side_effect=track_temp), patch.object(main, "_MAX_MULTIPART_BODY", 1024):
            response = asyncio.run(request())
        self.assertEqual(response.status_code, 413, response.text)
        self.assertTrue(opened)
        self.assertTrue(all(file.closed for file in opened))
        self.assert_empty()


if __name__ == "__main__":
    unittest.main()
