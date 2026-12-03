"""Isolated synthetic-motion integration tests; no physical camera or user data."""

from contextlib import closing
from datetime import datetime
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest

from PIL import Image

import database
from camera_adapter.sources import MovingSimulation
import test_camera_queue_e2e as queue_fixture

ROOT = Path(__file__).resolve().parent.parent


PRODUCER = r"""
import json, sqlite3, sys, time
from contextlib import closing
from camera_adapter.motion import MotionSampler
from camera_adapter.outbox import CaptureOutbox
from camera_adapter.sources import MovingSimulation
from camera_adapter.zones import load_zones
import camera_adapter.runner as runner

# A deterministic clock avoids CI scheduling jitter masking a known trajectory;
# the real sampler still analyzes every generated frame's RGB pixels.
class ImmediateCadence:
    def __init__(self, *args, **kwargs): pass
    def wait(self, stop): return 0
    def skip_overdue(self, now): return 0
class FixedTimeSampler(MotionSampler):
    tick = -1
    def feed(self, frame, now, *, missed_frames=0):
        self.tick += 1
        return super().feed(frame, self.tick / 10, missed_frames=missed_frames)
class Source(MovingSimulation):
    def __init__(self, mode, queue):
        super().__init__(positions=[(5,12)] if mode == 'static' else [(5,12),(10,12),(20,12),(30,12),(50,12)])
        self.n = 0
        self.mode = mode
        self.queue = queue
    def read(self):
        if self.n == 5 and self.mode == 'offline':
            # Ensure the worker really attempted the queued frame and received
            # the simulated outage before the producer stops.
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                with closing(sqlite3.connect(self.queue)) as conn:
                    if conn.execute("SELECT 1 FROM captures WHERE attempts>0 AND state='pending'").fetchone():
                        raise KeyboardInterrupt
                time.sleep(.02)
            raise RuntimeError('No offline attempt observed')
        self.n += 1
        return super().read()

runner.Cadence = ImmediateCadence
queue = CaptureOutbox(sys.argv[1], sys.argv[2])
mode = sys.argv[3]
result = runner.run_motion(queue, sys.argv[2], {'object_name':'simulated object','location_hint':'test scene'},
                           interval=.4, detail_interval=.1, count=2 if mode == 'offline' else 1,
                           attempts=1, timeout=2, retry_delay=0, source=Source(mode, sys.argv[1]),
                           sampler=FixedTimeSampler(check_interval=.4), zones=load_zones(sys.argv[4]))
print(json.dumps(result))
"""


class CameraMotionIntegrationTests(unittest.TestCase):
    # Reuse only the isolated fixture and TCP fault proxy, not its test methods.
    setUp = queue_fixture.CameraQueueEndToEndTests.setUp
    fault_server = queue_fixture.CameraQueueEndToEndTests.fault_server
    cli = queue_fixture.CameraQueueEndToEndTests.cli
    queued_rows = queue_fixture.CameraQueueEndToEndTests.queued_rows

    def producer(self, url, mode):
        zones = self.root / "zones.json"
        zones.write_text(json.dumps({"zones": [
            {"name": "书桌", "bounds": [0, 0, .4, 1]},
            {"name": "置物架", "bounds": [.65, 0, 1, 1]},
        ]}, ensure_ascii=False), encoding="utf-8")
        return subprocess.run([sys.executable, "-c", PRODUCER, str(self.queue_path), url, mode, str(zones)],
                              cwd=ROOT,
                              env=self.env, capture_output=True, text=True, encoding="utf-8", timeout=15)

    def test_motion_event_survives_outage_and_lost_response_without_duplicates(self):
        with self.fault_server() as (url, state):
            first = self.producer(url, "offline")
            self.assertEqual(first.returncode, 0, first.stderr)
            result = json.loads(first.stdout)
            self.assertEqual((result["movement_events"], result["check_windows"], result["indeterminate_checks"]), (1, 1, 0))
            self.assertTrue(result["interrupted"])
            self.assertGreaterEqual(result["detail_frames"], 5)
            self.assertEqual(database.get_stats()["total"], 0)
            queued = self.queued_rows()
            self.assertEqual(len(queued), 1)
            key, raw_metadata, image, observed_at, _ = queued[0]
            metadata = json.loads(raw_metadata)
            self.assertEqual(metadata["object_name"], "simulated red marker")
            self.assertEqual(metadata["location_hint"], "test scene")
            movement = metadata["movement"]
            self.assertEqual(movement["start"]["zone"], "书桌")
            self.assertEqual(movement["end"]["zone"], "置物架")
            self.assertAlmostEqual(movement["start"]["x"], 7 / 63)
            self.assertAlmostEqual(movement["start"]["y"], 14 / 35)
            self.assertAlmostEqual(movement["end"]["x"], 52 / 63)
            self.assertAlmostEqual(movement["end"]["y"], 14 / 35)
            self.assertEqual(movement["analyzed_frames"], 5)
            self.assertEqual(metadata["observed_at"], observed_at)
            with Image.open(io.BytesIO(image)) as evidence:
                self.assertEqual(evidence.convert("RGB").tobytes(), MovingSimulation(positions=[(50, 12)]).read().rgb)

            state["mode"] = "cut_after_commit"
            second = self.cli("--drain", "--queue", str(self.queue_path), "--url", url,
                              "--attempts", "2", "--timeout", "2", "--retry-delay", "0")
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(json.loads(second.stdout)["queue"]["total"], 0)
            self.assertEqual(database.get_stats()["total"], 1)
            self.assertEqual(len(list(self.image_dir.iterdir())), 1)
            self.assertEqual(state["cut_key"], key)
            attempts = [call for call in state["calls"] if call[1] == key and call[0] in ("cut_after_commit", "online")]
            self.assertGreaterEqual(len(attempts), 2)
            self.assertEqual(attempts[0][2:], attempts[1][2:])
            with closing(sqlite3.connect(self.root / "memory.db")) as conn:
                stored = conn.execute("SELECT k.key, o.observed_at, o.image_path FROM idempotency_keys k JOIN observations o ON o.id=k.observation_id").fetchone()
            self.assertEqual(stored[0], key)
            self.assertEqual(datetime.fromisoformat(stored[1]), datetime.fromisoformat(observed_at))
            result = self.client.get("/api/observations/search", params={"q": "simulated red marker"})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()[0]["movement"], movement)
            with Image.open(self.image_dir / stored[2]) as saved:
                self.assertEqual(saved.convert("RGB").tobytes(), MovingSimulation(positions=[(50, 12)]).read().rgb)

    def test_static_window_does_not_create_an_event(self):
        with self.fault_server() as (url, state):
            state["mode"] = "online"
            result = self.producer(url, "static")
            self.assertEqual(result.returncode, 0, result.stderr)
            output = json.loads(result.stdout)
            self.assertEqual((output["check_windows"], output["movement_events"], output["unchanged_endpoints"]), (1, 0, 1))
            self.assertEqual(output["queue"]["total"], 0)
            self.assertEqual(database.get_stats()["total"], 0)
            self.assertEqual(list(self.image_dir.iterdir()), [])
            self.assertEqual(state["calls"], [])

    def test_default_one_shot_remains_available(self):
        with self.fault_server() as (url, state):
            state["mode"] = "online"
            result = self.cli("--url", url, "--attempts", "1", "--timeout", "2")
            self.assertEqual(result.returncode, 0, result.stderr)
            obs = json.loads(result.stdout)
            self.assertEqual(obs["object_name"], "simulated object")
            self.assertTrue(obs["image_path"])
            self.assertIsNone(obs["movement"])
            self.assertEqual(database.get_stats()["total"], 1)
            self.assertEqual(len(list(self.image_dir.iterdir())), 1)

    def test_invalid_overlapping_zones_fail_before_queue_creation(self):
        zones = self.root / "overlapping.json"
        zones.write_text(json.dumps({"zones": [
            {"name": "A", "bounds": [0, 0, .7, 1]},
            {"name": "B", "bounds": [.6, 0, 1, 1]},
        ]}), encoding="utf-8")
        result = self.cli("--motion", "--interval", "1", "--count", "1", "--zones", str(zones),
                          "--queue", str(self.queue_path), "--url", "http://127.0.0.1:1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("overlap", result.stderr.lower())
        self.assertFalse(self.queue_path.exists())
        self.assertEqual(database.get_stats()["total"], 0)


if __name__ == "__main__":
    unittest.main()
