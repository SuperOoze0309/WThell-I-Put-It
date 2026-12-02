"""Recognition API tests with explicit fake providers and isolated snapshots."""
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import database
import main
import recognition


class RecognitionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(database, "DB_PATH", os.path.join(self.temp.name, "memory.db"))
        self.dir_patch = patch.object(main, "SNAPSHOT_DIR", self.temp.name)
        self.registry_patch = patch.object(recognition, "_providers", {"ocr": {}, "objects": {}})
        self.env_patch = patch.dict(os.environ, {"WHERE_OCR_PROVIDER": "", "WHERE_OBJECT_PROVIDER": ""})
        for p in (self.db_patch, self.dir_patch, self.registry_patch, self.env_patch):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.temp.cleanup)
        database.init_db()
        self.obs = database.add_observation({"object_name": "test"})
        self.client = TestClient(main.app, base_url="http://localhost")
        self.addCleanup(self.client.close)

    def set_snapshot(self, filename="picture.jpg", data=b"test image"):
        with open(os.path.join(self.temp.name, filename), "wb") as f:
            f.write(data)
        database.set_snapshot(self.obs["id"], filename)

    def test_disabled_unknown_and_explicit_registration(self):
        self.assertEqual(self.client.get("/api/recognition/capabilities").json(), {
            "ocr": {"status": "not_configured", "provider": None},
            "objects": {"status": "not_configured", "provider": None},
        })
        url = f"/api/observations/{self.obs['id']}/recognition/ocr"
        self.assertEqual(self.client.post(url).status_code, 503)
        os.environ["WHERE_OCR_PROVIDER"] = "fake"
        self.assertEqual(self.client.get("/api/recognition/capabilities").json()["ocr"]["status"], "unavailable")
        recognition.register_provider("ocr", "fake", lambda image: {"text": image.decode(), "regions": []})
        self.assertEqual(self.client.get("/api/recognition/capabilities").json()["ocr"], {"status": "ready", "provider": "fake"})
        self.assertEqual(self.client.post(url).status_code, 409)
        self.set_snapshot()
        response = self.client.post(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"capability": "ocr", "provider": "fake", "snapshot": "picture.jpg", "text": "test image", "regions": []})
        # Candidates are not written to the observation or indexed as text.
        self.assertEqual(database.get_observation_by_id(self.obs["id"])["object_name"], "test")
        self.assertEqual(database.search_observations("test image"), [])
        self.assertEqual(self.client.post(f"/api/observations/99999/recognition/ocr").status_code, 404)

    def test_objects_validation_and_path_restrictions(self):
        recognition.register_provider("objects", "fake", lambda _: {"detections": [{"label": "keys", "confidence": .8, "bbox": {"x": 0, "y": 0, "w": .5, "h": .5}}]})
        os.environ["WHERE_OBJECT_PROVIDER"] = "fake"
        self.set_snapshot()
        url = f"/api/observations/{self.obs['id']}/recognition/objects"
        self.assertEqual(self.client.post(url).json()["detections"][0]["label"], "keys")
        database.set_snapshot(self.obs["id"], "../outside.png")
        self.assertEqual(self.client.post(url).status_code, 409)
        database.set_snapshot(self.obs["id"], "missing.png")
        self.assertEqual(self.client.post(url).status_code, 409)
        self.set_snapshot()
        recognition._providers["objects"]["fake"] = lambda _: {"detections": [{"label": "bad", "confidence": 7}]}
        self.assertEqual(self.client.post(url).status_code, 502)
        recognition._providers["objects"]["fake"] = lambda _: {"detections": [{"label": "a" * 201}]}
        self.assertEqual(self.client.post(url).status_code, 502)

    def test_changed_snapshot_does_not_return_stale_result(self):
        self.set_snapshot()
        def replace_while_running(_):
            database.set_snapshot(self.obs["id"], "different.jpg")
            return {"text": "stale"}
        recognition.register_provider("ocr", "fake", replace_while_running)
        os.environ["WHERE_OCR_PROVIDER"] = "fake"
        self.assertEqual(self.client.post(f"/api/observations/{self.obs['id']}/recognition/ocr").status_code, 409)

    def test_timeout_remains_busy_until_provider_finishes(self):
        self.set_snapshot()
        started, release, finished = threading.Event(), threading.Event(), threading.Event()
        def slow(_):
            started.set()
            release.wait(2)
            finished.set()
            return {"text": "done"}
        recognition.register_provider("ocr", "slow", slow)
        os.environ["WHERE_OCR_PROVIDER"] = "slow"
        url = f"/api/observations/{self.obs['id']}/recognition/ocr"
        try:
            with patch.object(recognition, "TIMEOUT_SECONDS", .05):
                self.assertEqual(self.client.post(url).status_code, 504)
                self.assertTrue(started.is_set())
                self.assertEqual(self.client.post(url).status_code, 503)
        finally:
            release.set()
            self.assertTrue(finished.wait(2))


if __name__ == "__main__":
    unittest.main()
