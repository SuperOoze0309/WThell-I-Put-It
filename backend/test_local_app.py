"""Tests for the single-process serving mode without building node assets."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import database
import main
from local_app import create_local_app


class LocalAppTests(unittest.TestCase):
    def test_build_required(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(RuntimeError, "npm run build"):
                create_local_app(Path(temp))

    def test_assets_deep_links_and_api_share_one_origin(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            web_dir = root / "dist"
            assets = web_dir / "assets"
            assets.mkdir(parents=True)
            (web_dir / "index.html").write_text('<div id="root"></div>', encoding="utf-8")
            (assets / "app.js").write_text('console.log("Where");', encoding="utf-8")
            with patch.object(database, "DB_PATH", root / "memory.db"), patch.object(main, "SNAPSHOT_DIR", root / "snapshots"):
                with TestClient(create_local_app(web_dir), base_url="http://127.0.0.1:8001") as client:
                    for path in ("/", "/observation/1"):
                        response = client.get(path)
                        self.assertEqual(response.status_code, 200)
                        self.assertIn('<div id="root">', response.text)
                    self.assertIn('console.log("Where");', client.get("/assets/app.js").text)
                    self.assertEqual(client.get("/assets/missing.js").status_code, 404)
                    self.assertEqual(client.get("/api/missing").json(), {"detail": "Not Found"})
                    response = client.post("/api/observations", headers={"Origin": "http://127.0.0.1:8001"}, json={"object_name": "keys"})
                    self.assertEqual(response.status_code, 200)
                    cross_port = client.post("/api/observations", headers={"Origin": "http://127.0.0.1:8002"}, json={"object_name": "blocked"})
                    self.assertEqual(cross_port.status_code, 403)
                    self.assertEqual(client.get("/api/observations").json()[0]["object_name"], "keys")
                    self.assertEqual(client.get("/", headers={"Host": "outside.example"}).status_code, 400)
