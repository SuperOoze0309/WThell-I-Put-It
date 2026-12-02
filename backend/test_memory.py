"""Install requirements-dev.txt, then run python -m unittest discover -s backend."""
import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
import database
import main
import snapshots
from main import app


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(database, "DB_PATH", os.path.join(self.tmp.name, "memory.db"))
        self.db_patch.start()
        self.snapshot_patch = patch.object(main, "SNAPSHOT_DIR", os.path.join(self.tmp.name, "snapshots"))
        self.snapshot_patch.start()
        database.init_db()

    def tearDown(self):
        self.db_patch.stop()
        self.snapshot_patch.stop()
        self.tmp.cleanup()

    def test_import_is_explicit_atomic_and_never_automatic_after_deletion(self):
        sample = os.path.join(self.tmp.name, "sample.json")
        with open(sample, "w", encoding="utf-8") as f:
            json.dump([
                {"object_name": "later", "timestamp": "2026-02-01 10:00:00"},
                {"object_name": "earlier", "timestamp": "2026-01-01 10:00:00"},
            ], f)
        with patch.object(database, "_JSON_PATH", sample):
            database.init_db()
            self.assertEqual(database.get_stats()["total"], 0)
            self.assertEqual(database.import_demo_data(), 2)
            self.assertEqual([o["object_name"] for o in database.get_observations()], ["later", "earlier"])
            self.assertEqual(database.get_stats()["latest_object"], "later")
            for obs in database.get_observations():
                database.delete_observation(obs["id"])
            database.init_db()
            self.assertEqual(database.get_stats()["total"], 0)
            with self.assertRaises(ValueError):
                database.import_demo_data()

    def test_search_literal_wildcards_and_unicode(self):
        for name in ("a%b", "a_b", "axb", "Straße"):
            database.add_observation({"object_name": name})
        self.assertEqual([o["object_name"] for o in database.search_observations("%")], ["a%b"])
        self.assertEqual([o["object_name"] for o in database.search_observations("_")], ["a_b"])
        self.assertEqual([o["object_name"] for o in database.search_observations("STRASSE")], ["Straße"])

    def test_search_pagination_and_casefolded_stats(self):
        for name in ("Straße", "unrelated", "STRASSE", "other", "strasse"):
            database.add_observation({"object_name": name})
        self.assertEqual(database.get_stats()["unique_objects"], 3)
        with TestClient(app, base_url="http://localhost") as client:
            page1 = client.get("/api/observations/search", params={"q": "strasse", "limit": 2}).json()
            page2 = client.get("/api/observations/search", params={"q": "strasse", "limit": 2, "offset": 2}).json()
            self.assertEqual([o["object_name"] for o in page1], ["strasse", "STRASSE"])
            self.assertEqual([o["object_name"] for o in page2], ["Straße"])
            self.assertEqual(client.get("/api/observations/search", params={"q": "strasse", "offset": 3}).json(), [])
            for params in ({"q": "x", "limit": 0}, {"q": "x", "limit": 201}, {"q": "x", "offset": -1}):
                self.assertEqual(client.get("/api/observations/search", params=params).status_code, 422)

    def test_import_failure_does_not_leave_partial_data(self):
        sample = os.path.join(self.tmp.name, "bad.json")
        with open(sample, "w", encoding="utf-8") as f:
            json.dump([{"object_name": "good"}, {"object_name": "bad", "bbox": {"x": 0}}], f)
        with patch.object(database, "_JSON_PATH", sample):
            with self.assertRaises(KeyError):
                database.import_demo_data()
        self.assertEqual(database.get_stats()["total"], 0)

    def test_cli_and_api_share_database_and_example_is_untouched(self):
        path = os.path.join(os.path.dirname(__file__), "..", "src", "demo.py")
        spec = importlib.util.spec_from_file_location("memory_cli", path)
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        with open(database._JSON_PATH, "rb") as f:
            before = f.read()
        with contextlib.redirect_stdout(io.StringIO()):
            cli.cmd_add(["keys", "desk", "0.9", "note"])
        with TestClient(app, base_url="http://localhost") as client:
            self.assertEqual(client.get("/api/observations/search", params={"q": "keys"}).json()[0]["location_hint"], "desk")
            created = client.post("/api/observations", json={"object_name": "phone", "location_hint": "shelf"})
            self.assertEqual(created.status_code, 200)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                cli.cmd_find(["PHONE"])
            self.assertIn("shelf", out.getvalue())
            self.assertEqual(client.delete(f"/api/observations/{created.json()['id']}").status_code, 204)
            self.assertEqual(client.delete(f"/api/observations/{created.json()['id']}").status_code, 404)
        with open(database._JSON_PATH, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_api_validation_and_cors(self):
        with TestClient(app, base_url="http://localhost") as client:
            for body in ({"object_name": "  "}, {"object_name": "x", "confidence": 2},
                         {"object_name": "x", "bbox": {"x": .9, "y": 0, "w": .2, "h": .2}},
                         {"object_name": "x", "status": "invalid"}):
                self.assertEqual(client.post("/api/observations", json=body).status_code, 422)
            self.assertEqual(client.put("/api/settings", json={"retention_days": -1}).status_code, 422)
            response = client.get("/api/observations", headers={"Origin": "https://example.com"})
            self.assertEqual(response.status_code, 403)
            self.assertNotIn("access-control-allow-origin", response.headers)
            response = client.get("/api/observations", headers={"Origin": "http://localhost:5173"})
            self.assertEqual(response.headers["access-control-allow-origin"], "http://localhost:5173")
            response = client.options("/api/observations/1", headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "PATCH",
                "Access-Control-Request-Headers": "content-type",
            })
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["access-control-allow-origin"], "http://localhost:5173")
            self.assertIn("PATCH", response.headers["access-control-allow-methods"])

    def test_edit_preserves_other_fields_and_validates_input(self):
        with TestClient(app, base_url="http://localhost") as client:
            original = client.post("/api/observations", json={"object_name": "keys", "object_type": "tool", "camera_id": "cam", "location_hint": "desk", "notes": "old", "confidence": 0.9}).json()
            obs_id = original["id"]
            response = client.patch(f"/api/observations/{obs_id}", json={"object_name": "  Keys  ", "location_hint": "shelf", "notes": "new", "confidence": 0.7})
            self.assertEqual(response.status_code, 200)
            updated = response.json()
            self.assertEqual((updated["object_name"], updated["location_hint"], updated["notes"], updated["confidence"]), ("Keys", "shelf", "new", 0.7))
            for field in ("id", "object_type", "camera_id", "timestamp", "status", "bbox", "image_path"):
                self.assertEqual(updated[field], original[field])
            self.assertEqual(client.patch(f"/api/observations/{obs_id}", json={"notes": "only note"}).json()["location_hint"], "shelf")
            for invalid in ({"object_name": "  "}, {"confidence": 1.1}, {"notes": None}, {"camera_id": "changed"}):
                self.assertEqual(client.patch(f"/api/observations/{obs_id}", json=invalid).status_code, 422)
            self.assertEqual(client.patch("/api/observations/99999", json={"notes": "x"}).status_code, 404)

    def test_snapshot_upload_replace_detach_and_delete(self):
        out = io.BytesIO()
        exif = Image.Exif()
        exif[271] = "private-camera"
        exif[274] = 6  # rotate the image when displayed
        Image.new("RGB", (6, 4), "red").save(out, format="JPEG", exif=exif)
        headers = {"Content-Type": "image/jpeg"}
        with TestClient(app, base_url="http://localhost") as client:
            obs_id = client.post("/api/observations", json={"object_name": "keys"}).json()["id"]
            route = f"/api/observations/{obs_id}/snapshot"
            result = client.put(route, content=out.getvalue(), headers=headers)
            self.assertEqual(result.status_code, 200, result.text)
            name = result.json()["image_path"]
            self.assertTrue(os.path.exists(os.path.join(main.SNAPSHOT_DIR, name)))
            image_response = client.get(f"/api/snapshots/{name}")
            self.assertEqual(image_response.status_code, 200)
            with Image.open(io.BytesIO(image_response.content)) as image:
                self.assertEqual(image.size, (4, 6))
                self.assertFalse(image.getexif())
                self.assertNotIn("private-camera", str(image.info))
            self.assertEqual(client.put(route, content=b"not an image", headers=headers).status_code, 422)
            self.assertEqual(client.get(f"/api/observations/{obs_id}").json()["image_path"], name)
            self.assertEqual(client.put(route, content=out.getvalue(), headers={"Content-Type": "image/png"}).status_code, 422)
            self.assertEqual(client.put(route, content=out.getvalue(), headers={"Content-Type": "image/gif"}).status_code, 415)
            with patch.object(snapshots, "MAX_PIXELS", 10):
                self.assertEqual(client.put(route, content=out.getvalue(), headers=headers).status_code, 422)
            self.assertEqual(client.put(route, content=b"x" * (snapshots.MAX_BYTES + 1), headers=headers).status_code, 413)
            self.assertEqual(client.put("/api/observations/99999/snapshot", content=out.getvalue(), headers=headers).status_code, 404)
            self.assertEqual(len(os.listdir(main.SNAPSHOT_DIR)), 1)

            replacement = client.put(route, content=out.getvalue(), headers=headers).json()["image_path"]
            self.assertNotEqual(name, replacement)
            self.assertFalse(os.path.exists(os.path.join(main.SNAPSHOT_DIR, name)))
            # A second record referring to the same image protects it from deletion.
            second = client.post("/api/observations", json={"object_name": "shared", "image_path": replacement}).json()["id"]
            self.assertEqual(client.delete(route).json()["image_path"], "")
            self.assertTrue(os.path.exists(os.path.join(main.SNAPSHOT_DIR, replacement)))
            self.assertEqual(client.delete(f"/api/observations/{second}").status_code, 204)
            self.assertFalse(os.path.exists(os.path.join(main.SNAPSHOT_DIR, replacement)))
            self.assertEqual(client.delete("/api/observations/99999/snapshot").status_code, 404)

    def test_snapshot_legacy_retained_and_failed_database_write_cleans_new_file(self):
        image = io.BytesIO()
        Image.new("RGB", (2, 2)).save(image, format="PNG")
        headers = {"Content-Type": "image/png"}
        with TestClient(app, base_url="http://localhost") as client:
            os.makedirs(main.SNAPSHOT_DIR, exist_ok=True)
            legacy = os.path.join(main.SNAPSHOT_DIR, "legacy.png")
            with open(legacy, "wb") as f:
                f.write(image.getvalue())
            obs_id = client.post("/api/observations", json={"object_name": "old", "image_path": "legacy.png"}).json()["id"]
            route = f"/api/observations/{obs_id}/snapshot"
            with patch.object(database, "set_snapshot", side_effect=RuntimeError("failed")):
                with self.assertRaises(RuntimeError):
                    client.put(route, content=image.getvalue(), headers=headers)
            self.assertEqual(os.listdir(main.SNAPSHOT_DIR), ["legacy.png"])
            self.assertEqual(client.get(f"/api/observations/{obs_id}").json()["image_path"], "legacy.png")
            self.assertEqual(client.delete(route).status_code, 200)
            self.assertTrue(os.path.exists(legacy))

    def test_lightweight_preview_is_bounded_cached_and_removed(self):
        snapshots._cached_preview.cache_clear()
        self.addCleanup(snapshots._cached_preview.cache_clear)
        source = io.BytesIO()
        Image.new("RGBA", (1600, 1200), (0, 0, 0, 0)).save(source, format="PNG")
        with TestClient(app, base_url="http://localhost") as client:
            obs_id = client.post("/api/observations", json={"object_name": "preview test"}).json()["id"]
            route = f"/api/observations/{obs_id}/snapshot"
            result = client.put(route, content=source.getvalue(), headers={"Content-Type": "image/png"})
            self.assertEqual(result.status_code, 200)
            name = result.json()["image_path"]
            url = f"/api/snapshots/{name}"
            original = client.get(url)
            with Image.open(io.BytesIO(original.content)) as image:
                self.assertEqual(image.format, "PNG")
                self.assertEqual(image.size, (1600, 1200))
            first = client.get(url, params={"preview": "true"})
            self.assertEqual(first.status_code, 200)
            self.assertEqual(first.headers["content-type"], "image/jpeg")
            self.assertEqual(first.headers["cache-control"], "no-store")
            with Image.open(io.BytesIO(first.content)) as image:
                self.assertEqual(image.size, (960, 720))
                self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))
                self.assertFalse(image.getexif())
            self.assertEqual(client.get(url, params={"preview": "true"}).content, first.content)
            self.assertEqual(snapshots._cached_preview.cache_info().hits, 1)
            self.assertEqual(client.get(url).content, original.content)
            with patch.object(snapshots, "MAX_PIXELS", 10):
                # Clear the cache to exercise validation of an uncached preview.
                snapshots._cached_preview.cache_clear()
                self.assertEqual(client.get(url, params={"preview": "true"}).status_code, 422)
            self.assertEqual(client.get(url, params={"preview": "true"}).status_code, 200)
            self.assertEqual(client.delete(route).status_code, 200)
            self.assertEqual(snapshots._cached_preview.cache_info().currsize, 0)
            self.assertEqual(client.get(url, params={"preview": "true"}).status_code, 404)

    def test_preview_respects_legacy_orientation_and_cache_bound(self):
        snapshots._cached_preview.cache_clear()
        self.addCleanup(snapshots._cached_preview.cache_clear)
        os.makedirs(main.SNAPSHOT_DIR, exist_ok=True)
        with TestClient(app, base_url="http://localhost") as client:
            for index in range(5):
                image = Image.new("RGB", (1200, 600), "red")
                metadata = Image.Exif()
                metadata[274] = 6
                path = os.path.join(main.SNAPSHOT_DIR, f"legacy-{index}.jpg")
                image.save(path, format="JPEG", exif=metadata)
                result = client.get(f"/api/snapshots/legacy-{index}.jpg?preview=true")
                self.assertEqual(result.status_code, 200)
                with Image.open(io.BytesIO(result.content)) as preview:
                    self.assertEqual(preview.size, (480, 960))
                    self.assertFalse(preview.getexif())
            self.assertEqual(snapshots._cached_preview.cache_info().currsize, 4)
            self.assertEqual(len(os.listdir(main.SNAPSHOT_DIR)), 5)


if __name__ == "__main__":
    unittest.main()
