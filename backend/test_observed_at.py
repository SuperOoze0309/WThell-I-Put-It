"""Observed time API and migration tests; all storage is temporary."""
import os
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient

import database
import main


class ObservedAtTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "test.db")
        self.image_dir = os.path.join(self.tmp.name, "images")
        self.db_patch = patch.object(database, "DB_PATH", self.db_path)
        self.image_patch = patch.object(main, "SNAPSHOT_DIR", self.image_dir)
        self.db_patch.start()
        self.image_patch.start()
        self.addCleanup(self.db_patch.stop)
        self.addCleanup(self.image_patch.stop)

    def create_legacy_database(self):
        os.makedirs(self.image_dir, exist_ok=True)
        with open(os.path.join(self.image_dir, "legacy.jpg"), "wb") as image:
            image.write(b"original bytes")
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute("""CREATE TABLE observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT, object_name TEXT NOT NULL,
                object_type TEXT DEFAULT 'unknown', location_hint TEXT DEFAULT '',
                camera_id TEXT DEFAULT 'manual_cli', confidence REAL NOT NULL,
                timestamp TEXT NOT NULL, image_path TEXT DEFAULT '',
                bbox_x REAL, bbox_y REAL, bbox_w REAL, bbox_h REAL,
                status TEXT DEFAULT 'observed', notes TEXT DEFAULT ''
            )""")
            conn.execute("""INSERT INTO observations
                (object_name, confidence, timestamp, image_path, notes)
                VALUES (?, ?, ?, ?, ?)""",
                ("old keys", .8, "2024-10-27 01:30:00", "legacy.jpg", "preserve"))

    def test_legacy_database_migrates_idempotently_without_touching_rows_or_images(self):
        self.create_legacy_database()
        database.init_db()
        database.init_db()
        obs = database.get_observation_by_id(1)
        self.assertEqual(obs["timestamp"], "2024-10-27 01:30:00")
        self.assertEqual(obs["image_path"], "legacy.jpg")
        self.assertEqual(obs["notes"], "preserve")
        self.assertIsNone(obs["observed_at"])
        with open(os.path.join(self.image_dir, "legacy.jpg"), "rb") as image:
            self.assertEqual(image.read(), b"original bytes")
        with closing(sqlite3.connect(self.db_path)) as conn:
            names = [row[1] for row in conn.execute("PRAGMA table_info(observations)")]
            self.assertEqual(names.count("observed_at"), 1)

    def test_concurrent_initialization_on_legacy_database(self):
        self.create_legacy_database()
        # Start workers at the same time, exercising schema inspection and ALTER.
        barrier = threading.Barrier(6)
        def migrate():
            barrier.wait(timeout=5)
            database.init_db()
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = [pool.submit(migrate) for _ in range(6)]
            for future in futures:
                future.result(timeout=15)
        self.assertIsNone(database.get_observation_by_id(1)["observed_at"])
        with closing(sqlite3.connect(self.db_path)) as conn:
            self.assertEqual(sum(row[1] == "observed_at" for row in conn.execute("PRAGMA table_info(observations)")), 1)

    def test_api_utc_normalization_patch_clear_and_invalid_input(self):
        database.init_db()
        with TestClient(main.app, base_url="http://localhost") as client:
            created = client.post("/api/observations", json={
                "object_name": "keys", "location_hint": "table",
                "observed_at": "2026-12-01T15:30:00-08:00",
            })
            self.assertEqual(created.status_code, 200, created.text)
            obs = created.json()
            self.assertEqual(obs["observed_at"], "2026-12-01T23:30:00+00:00")
            recorded = obs["timestamp"]
            route = f"/api/observations/{obs['id']}"
            self.assertEqual(client.get(route).json()["observed_at"], obs["observed_at"])
            self.assertEqual(client.patch(route, json={"notes": "updated"}).json()["observed_at"], obs["observed_at"])
            changed = client.patch(route, json={"observed_at": "2026-12-02T08:10:00.250+08:00"}).json()
            self.assertEqual(changed["observed_at"], "2026-12-02T00:10:00.250000+00:00")
            self.assertEqual(changed["timestamp"], recorded)
            cleared = client.patch(route, json={"observed_at": None})
            self.assertEqual(cleared.status_code, 200)
            self.assertIsNone(cleared.json()["observed_at"])
            for value in ("2026-12-01T15:30:00", "2026-02-31T15:30:00Z", "", 123, True):
                self.assertEqual(client.post("/api/observations", json={"object_name": "bad", "observed_at": value}).status_code, 422, value)
                self.assertEqual(client.patch(route, json={"observed_at": value}).status_code, 422, value)
            self.assertEqual(client.post("/api/observations", json={"object_name": "no observed time"}).json()["observed_at"], None)

    def test_recorded_time_still_controls_order(self):
        database.init_db()
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute("INSERT INTO observations (object_name, confidence, timestamp, observed_at) VALUES (?, ?, ?, ?)", ("earlier recorded", .5, "2025-01-01 00:00:00", "2028-01-01T00:00:00+00:00"))
            conn.execute("INSERT INTO observations (object_name, confidence, timestamp, observed_at) VALUES (?, ?, ?, ?)", ("later recorded", .5, "2026-01-01 00:00:00", "2024-01-01T00:00:00+00:00"))
        self.assertEqual([row["object_name"] for row in database.get_observations()], ["later recorded", "earlier recorded"])

    def test_explicit_iso_formats_and_precision_without_silent_truncation(self):
        database.init_db()
        valid = {
            "2026-12-01T15:30:00Z": "2026-12-01T15:30:00+00:00",
            "2026-12-01T15:30-08:00": "2026-12-01T23:30:00+00:00",
            "2026-12-01 15:30:00-0800": "2026-12-01T23:30:00+00:00",
            "2026-12-01t15:30:00.123456z": "2026-12-01T15:30:00.123456+00:00",
            "2026-12-01T15:30:00,123456+08": "2026-12-01T07:30:00.123456+00:00",
        }
        invalid = (
            "2026-12-01X15:30:00-08:00",
            "2026-12-01\n15:30:00-08:00",
            "2026-12-01T15:30:00.123456789-08:00",
            "2026-12-01T15:30:00.0000000Z",
            "2026-12-01T15:30:00+08:00:00",
            "2026-12-01T15:30:00+08:99",
            "2026-12-01T15:30:00",
        )
        with TestClient(main.app, base_url="http://localhost") as client:
            created = client.post("/api/observations", json={"object_name": "precision test"}).json()
            route = f"/api/observations/{created['id']}"
            for value, expected in valid.items():
                response = client.patch(route, json={"observed_at": value})
                self.assertEqual(response.status_code, 200, value)
                self.assertEqual(response.json()["observed_at"], expected)
            last_value = client.get(route).json()["observed_at"]
            for value in invalid:
                self.assertEqual(client.patch(route, json={"observed_at": value}).status_code, 422, value)
                self.assertEqual(client.post("/api/observations", json={"object_name": "invalid", "observed_at": value}).status_code, 422, value)
                self.assertEqual(client.get(route).json()["observed_at"], last_value)
            self.assertEqual(client.get("/api/stats").json()["total"], 1)


if __name__ == "__main__":
    unittest.main()
