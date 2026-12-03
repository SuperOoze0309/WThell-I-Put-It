"""Structured movement migration, validation, and idempotency tests."""
import io
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

import database
import idempotency
import main
import snapshots
from models import ObservationCreate


class MovementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = os.path.join(self.temp.name, "memory.db")
        self.img = os.path.join(self.temp.name, "images")
        self.db_patch = patch.object(database, "DB_PATH", self.db)
        self.img_patch = patch.object(main, "SNAPSHOT_DIR", self.img)
        self.db_patch.start()
        self.img_patch.start()
        self.addCleanup(self.db_patch.stop)
        self.addCleanup(self.img_patch.stop)
        self.movement = {"start": {"x": .1, "y": .4, "zone": " left "},
                         "end": {"x": .8, "y": .4, "zone": " right "}, "analyzed_frames": 5}

    def test_plain_create_read_edit_and_validation(self):
        database.init_db()
        with TestClient(main.app, base_url="http://localhost") as c:
            plain = c.post("/api/observations", json={"object_name": "ordinary"})
            self.assertIsNone(plain.json()["movement"])
            result = c.post("/api/observations", json={"object_name": "marker", "movement": self.movement})
            self.assertEqual(result.status_code, 200, result.text)
            obs = result.json()
            expected = {**self.movement, "start": {"x": .1, "y": .4, "zone": "left"},
                        "end": {"x": .8, "y": .4, "zone": "right"}}
            self.assertEqual(obs["movement"], expected)
            self.assertEqual(c.get(f"/api/observations/{obs['id']}").json()["movement"], expected)
            self.assertEqual(c.get("/api/observations/search", params={"q": "marker"}).json()[0]["movement"], expected)
            changed = c.patch(f"/api/observations/{obs['id']}", json={"notes": "edit"})
            self.assertEqual(changed.json()["movement"], expected)
            self.assertEqual(c.patch(f"/api/observations/{obs['id']}", json={"movement": None}).status_code, 422)
            bad_values = [
                {**self.movement, "start": {"x": -1, "y": .4}},
                {**self.movement, "start": {"x": True, "y": .4}},
                {**self.movement, "start": {"x": "0.1", "y": .4}},
                {**self.movement, "start": {"x": .1, "y": .4, "zone": "  "}},
                {**self.movement, "start": {"x": .1, "y": .4, "zone": "x" * 121}},
                {**self.movement, "start": {"x": .1, "y": .4, "unknown": 1}},
                {**self.movement, "analyzed_frames": True},
                {**self.movement, "analyzed_frames": 1},
                {**self.movement, "unknown": 1},
            ]
            for item in bad_values:
                self.assertEqual(c.post("/api/observations", json={"object_name": "bad", "movement": item}).status_code, 422, item)
            for token in ("NaN", "Infinity", "-Infinity"):
                payload = '{"object_name":"bad","movement":{"start":{"x":' + token + ',"y":0},"end":{"x":1,"y":1},"analyzed_frames":3}}'
                self.assertEqual(c.post("/api/observations", content=payload, headers={"Content-Type":"application/json"}).status_code, 422)
            self.assertEqual(database.get_stats()["total"], 2)

    def test_multipart_round_trip_and_key_conflict(self):
        database.init_db()
        with TestClient(main.app, base_url="http://localhost") as c:
            image = io.BytesIO()
            Image.new("RGB", (10, 10), "red").save(image, format="PNG")
            img = image.getvalue()
            body = {"object_name": "marker", "movement": self.movement}
            def send(data):
                return c.post("/api/observations/with-snapshot", headers={"Idempotency-Key":"movement-test"},
                              files={"observation": (None, json.dumps(data)), "snapshot": ("frame.png", img, "image/png")})
            first = send(body)
            self.assertEqual(first.status_code, 201, first.text)
            self.assertEqual(first.json()["movement"]["start"]["zone"], "left")
            second = send(body)
            self.assertEqual(second.json(), first.json())
            self.assertEqual(send({**body, "movement": {**self.movement, "analyzed_frames": 6}}).status_code, 409)
            self.assertEqual(database.get_stats()["total"], 1)
            self.assertEqual(len(os.listdir(self.img)), 1)

    def test_existing_idempotency_fingerprint_replays_without_movement(self):
        database.init_db()
        # Simulate a key/fingerprint created by the previous version, whose
        # model dump did not have the movement field at all.
        data = ObservationCreate(object_name="keys").model_dump()
        del data["movement"]
        old_fingerprint = idempotency.fingerprint("observation", data)
        original = database.add_observation(data, idempotency_key="legacy-key", fingerprint=old_fingerprint)
        with TestClient(main.app, base_url="http://localhost") as c:
            for body in ({"object_name":"keys"}, {"object_name":"keys", "movement":None}):
                replay = c.post("/api/observations", headers={"Idempotency-Key":"legacy-key"}, json=body)
                self.assertEqual(replay.status_code, 200, replay.text)
                self.assertEqual(replay.json()["id"], original["id"])
                self.assertIsNone(replay.json()["movement"])
            self.assertEqual(c.post("/api/observations", headers={"Idempotency-Key":"legacy-key"}, json={"object_name":"keys", "movement":self.movement}).status_code, 409)
            self.assertEqual(database.get_stats()["total"], 1)

    def test_existing_multipart_idempotency_fingerprint_remains_compatible(self):
        database.init_db()
        image = io.BytesIO()
        Image.new("RGB", (8, 8), "red").save(image, format="PNG")
        raw = image.getvalue()
        data = ObservationCreate(object_name="old capture").model_dump()
        del data["movement"]
        old_fingerprint = idempotency.fingerprint("with-snapshot", data, raw, "image/png")
        original = snapshots.create_observation(self.img, data, raw, "image/png", idempotency_key="old-photo", fingerprint=old_fingerprint)
        with TestClient(main.app, base_url="http://localhost") as c:
            replay = c.post("/api/observations/with-snapshot", headers={"Idempotency-Key":"old-photo"},
                            files={"observation": (None, json.dumps({"object_name":"old capture"})), "snapshot": ("image.png", raw, "image/png")})
            self.assertEqual(replay.status_code, 201, replay.text)
            self.assertEqual(replay.json()["id"], original["id"])
            self.assertIsNone(replay.json()["movement"])
            self.assertEqual(database.get_stats()["total"], 1)
            self.assertEqual(len(os.listdir(self.img)), 1)

    def test_existing_database_migrates_concurrently_without_changing_data(self):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("""CREATE TABLE observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT, object_name TEXT NOT NULL,
                object_type TEXT DEFAULT 'unknown', location_hint TEXT DEFAULT '',
                camera_id TEXT DEFAULT 'manual_cli', confidence REAL NOT NULL,
                timestamp TEXT NOT NULL, observed_at TEXT, image_path TEXT DEFAULT '',
                bbox_x REAL, bbox_y REAL, bbox_w REAL, bbox_h REAL,
                status TEXT DEFAULT 'observed', notes TEXT DEFAULT ''
            )""")
            conn.execute("INSERT INTO observations(object_name,confidence,timestamp,image_path,notes) VALUES(?,?,?,?,?)", ("keys",.8,"2024-01-01 00:00:00","legacy.png","keep"))
        barrier = threading.Barrier(6)
        def migrate():
            barrier.wait(timeout=5)
            database.init_db()
        with ThreadPoolExecutor(max_workers=6) as pool:
            for future in [pool.submit(migrate) for _ in range(6)]:
                future.result(timeout=15)
        database.init_db()
        row = database.get_observation_by_id(1)
        self.assertEqual((row["object_name"], row["image_path"], row["notes"], row["timestamp"]), ("keys", "legacy.png", "keep", "2024-01-01 00:00:00"))
        self.assertIsNone(row["movement"])
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(sum(row[1] == "movement_json" for row in conn.execute("PRAGMA table_info(observations)")), 1)


if __name__ == "__main__":
    unittest.main()
