"""Create retries and race tests use only temporary SQLite databases and photos."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

import database
import main
import snapshots


def picture(color="blue"):
    out = io.BytesIO()
    Image.new("RGB", (10, 10), color).save(out, format="JPEG")
    return out.getvalue()


class IdempotencyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db_path = os.path.join(self.temp.name, "memory.db")
        self.image_dir = os.path.join(self.temp.name, "images")
        db_patch = patch.object(database, "DB_PATH", self.db_path)
        image_patch = patch.object(main, "SNAPSHOT_DIR", self.image_dir)
        db_patch.start()
        image_patch.start()
        self.addCleanup(db_patch.stop)
        self.addCleanup(image_patch.stop)
        database.init_db()
        self.client = TestClient(main.app, base_url="http://localhost")
        self.addCleanup(self.client.close)

    def form(self, data, image=None, filename="photo.jpg"):
        return {"observation": (None, json.dumps(data)), "snapshot": (filename, image if image is not None else picture(), "image/jpeg")}

    def test_plain_replay_conflict_deletion_and_old_clients(self):
        url = "/api/observations"
        headers = {"Idempotency-Key": "abc-123"}
        body = {"object_name": " keys ", "observed_at": "2026-12-01T15:30:00-08:00", "confidence": 0}
        first = self.client.post(url, headers=headers, json=body)
        self.assertEqual(first.status_code, 200)
        # Whitespace/defaults, offset-equivalent times and negative zero normalize.
        same = {"object_name": "keys", "observed_at": "2026-12-01T23:30:00Z", "confidence": -0.0}
        second = self.client.post(url, headers=headers, json=same)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.json(), second.json())
        self.assertEqual(database.get_stats()["total"], 1)
        different = self.client.post(url, headers=headers, json={**same, "notes": "changed"})
        self.assertEqual(different.status_code, 409)
        self.assertEqual(self.client.patch(f"{url}/{first.json()['id']}", json={"notes": "edited later"}).status_code, 200)
        self.assertEqual(self.client.post(url, headers=headers, json=same).json()["notes"], "edited later")
        self.assertEqual(self.client.delete(f"{url}/{first.json()['id']}").status_code, 204)
        self.assertEqual(self.client.post(url, headers=headers, json=same).status_code, 410)
        self.assertEqual(database.get_stats()["total"], 0)
        self.assertEqual(self.client.post(url, json={"object_name": "legacy"}).status_code, 200)
        self.assertEqual(self.client.post(url, json={"object_name": "legacy"}).status_code, 200)
        self.assertEqual(database.get_stats()["total"], 2)

    def test_snapshot_replay_ignores_boundary_and_filename_conflicts_and_deletion(self):
        url = "/api/observations/with-snapshot"
        headers = {"Idempotency-Key": "photo:abc_123"}
        body = {"object_name": "phone", "location_hint": "desk"}
        image = picture()
        first = self.client.post(url, headers=headers, files=self.form(body, image, "first.jpg"))
        self.assertEqual(first.status_code, 201, first.text)
        # HTTPX chooses a fresh multipart boundary for each request.
        with patch.object(snapshots, "encode_image", side_effect=RuntimeError("must not re-encode replay")):
            second = self.client.post(url, headers=headers, files=self.form(body, image, "other.jpg"))
        self.assertEqual(second.status_code, 201)
        self.assertEqual(first.json(), second.json())
        self.assertEqual(len(os.listdir(self.image_dir)), 1)
        self.assertEqual(self.client.post(url, headers=headers, files=self.form({**body, "notes": "changed"}, image)).status_code, 409)
        self.assertEqual(self.client.post(url, headers=headers, files=self.form(body, picture("red"))).status_code, 409)
        self.assertEqual(self.client.post("/api/observations", headers=headers, json=body).status_code, 409)
        self.assertEqual(self.client.delete(f"/api/observations/{first.json()['id']}").status_code, 204)
        self.assertEqual(self.client.post(url, headers=headers, files=self.form(body, image)).status_code, 410)
        self.assertEqual(database.get_stats()["total"], 0)
        self.assertEqual(os.listdir(self.image_dir), [])

    def test_header_validation_and_cors_preflight(self):
        url = "/api/observations"
        for key in ("", "x y", "x/y", "x" * 129, "x,y"):
            response = self.client.post(url, headers={"Idempotency-Key": key}, json={"object_name": "keys"})
            self.assertEqual(response.status_code, 400, repr(key))
            self.assertEqual(response.json()["detail"], "Invalid Idempotency-Key.")
        response = self.client.post(url, headers=[("Idempotency-Key", "a"), ("Idempotency-Key", "b")], json={"object_name": "keys"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.post(url, headers={"Idempotency-Key": "X" * 128}, json={"object_name": "keys"}).status_code, 200)
        response = self.client.options(url, headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type,idempotency-key"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("idempotency-key", response.headers["access-control-allow-headers"].lower())

    def test_simultaneous_processes_create_one_record_and_no_extra_photos(self):
        # Coordinate independent processes so the SQLite transaction—not the
        # per-process Python snapshot lock—is responsible for uniqueness.
        backend_dir = Path(__file__).resolve().parent
        source = r'''
import json, os, pathlib, sys, time
import database, idempotency, snapshots
from models import ObservationCreate
folder, index, kind = sys.argv[1:]
pathlib.Path(folder, 'ready-' + index).touch()
while not pathlib.Path(folder, 'go').exists(): time.sleep(.005)
data = ObservationCreate(object_name='parallel', location_hint='desk').model_dump()
key = 'same-key'
if kind == 'plain':
    fp = idempotency.fingerprint('observation', data)
    result = database.add_observation(data, idempotency_key=key, fingerprint=fp)
else:
    image = pathlib.Path(folder, 'source.jpg').read_bytes()
    fp = idempotency.fingerprint('with-snapshot', data, image, 'image/jpeg')
    result = snapshots.create_observation(str(pathlib.Path(folder, 'storage', 'snapshots')), data, image, 'image/jpeg', idempotency_key=key, fingerprint=fp)
print(json.dumps({'id':result['id'], 'image_path':result['image_path']}))
'''
        for kind in ("plain", "photo"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as folder:
                os.makedirs(os.path.join(folder, "storage", "snapshots"))
                Path(folder, "source.jpg").write_bytes(picture())
                env = os.environ.copy()
                env["WHERE_DATA_DIR"] = folder
                # Initialize once before launching workers, as the server does.
                init = subprocess.run([sys.executable, "-c", "import database; database.init_db()"], cwd=backend_dir, env=env, capture_output=True, timeout=20)
                self.assertEqual(init.returncode, 0, init.stderr.decode(errors="replace"))
                workers = [subprocess.Popen([sys.executable, "-c", source, folder, str(i), kind], cwd=backend_dir, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for i in range(6)]
                try:
                    deadline = time.monotonic() + 15
                    while sum(Path(folder, f"ready-{i}").exists() for i in range(6)) < 6 and time.monotonic() < deadline:
                        time.sleep(.02)
                    self.assertTrue(all(Path(folder, f"ready-{i}").exists() for i in range(6)))
                    Path(folder, "go").touch()
                    results = []
                    for worker in workers:
                        output, error = worker.communicate(timeout=20)
                        self.assertEqual(worker.returncode, 0, error.decode(errors="replace"))
                        results.append(json.loads(output))
                    self.assertEqual(len({item["id"] for item in results}), 1)
                    self.assertEqual(len({item["image_path"] for item in results}), 1)
                    with patch.object(database, "DB_PATH", os.path.join(folder, "memory.db")):
                        self.assertEqual(database.get_stats()["total"], 1)
                    images = os.listdir(os.path.join(folder, "storage", "snapshots"))
                    self.assertEqual(len(images), 0 if kind == "plain" else 1)
                    if kind != "plain":
                        self.assertEqual(images, [results[0]["image_path"]])
                finally:
                    for worker in workers:
                        if worker.poll() is None:
                            worker.kill()
                        worker.communicate(timeout=5)


if __name__ == "__main__":
    unittest.main()
