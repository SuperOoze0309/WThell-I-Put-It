"""Data directory tests use only temporary locations and subprocesses."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"


def run_python(args, *, directory, data_dir=None):
    env = os.environ.copy()
    env.pop("WHERE_DATA_DIR", None)
    if data_dir is not None:
        env["WHERE_DATA_DIR"] = data_dir
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, *args], cwd=directory, env=env,
        text=True, encoding="utf-8", capture_output=True, timeout=20,
    )


class RuntimePathTests(unittest.TestCase):
    def test_default_paths_and_expanduser_without_touching_data(self):
        script = (
            "import json, runtime_paths as p; "
            "print(json.dumps([p.DATA_DIR, p.DB_PATH, p.SNAPSHOT_DIR, "
            "p.resolve_data_dir('~')]))"
        )
        result = run_python(["-c", script], directory=BACKEND)
        self.assertEqual(result.returncode, 0, result.stderr)
        data_dir, db_path, snapshot_dir, home = json.loads(result.stdout)
        self.assertEqual(Path(data_dir), BACKEND)
        self.assertEqual(Path(db_path), BACKEND / "memory.db")
        self.assertEqual(Path(snapshot_dir), BACKEND / "storage" / "snapshots")
        self.assertEqual(Path(home), Path.home())

    def test_configured_directory_is_shared_by_cli_and_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "nested" / "where-data"
            cli = run_python(
                ["src/demo.py", "add", "path test", "temporary shelf", "0.9"],
                directory=ROOT, data_dir=str(data_dir),
            )
            self.assertEqual(cli.returncode, 0, cli.stderr)
            self.assertTrue((data_dir / "memory.db").is_file())
            script = (
                "import json; from fastapi.testclient import TestClient; from main import app; "
                "\nwith TestClient(app, base_url='http://localhost') as c: "
                "print(json.dumps(c.get('/api/observations/search', params={'q':'path test'}).json()))"
            )
            api = run_python(["-c", script], directory=BACKEND, data_dir=str(data_dir))
            self.assertEqual(api.returncode, 0, api.stderr)
            self.assertEqual(json.loads(api.stdout)[0]["location_hint"], "temporary shelf")
            self.assertTrue((data_dir / "storage" / "snapshots").is_dir())

    def test_relative_directory_is_rejected_without_printing_path(self):
        result = run_python(["-c", "import runtime_paths"], directory=BACKEND, data_dir="relative-secret")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("WHERE_DATA_DIR must be an absolute path", result.stderr)
        self.assertNotIn("relative-secret", result.stderr)

    def test_record_and_snapshot_survive_restart_in_custom_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            save = """
import io, json
from PIL import Image
from fastapi.testclient import TestClient
from main import app
with TestClient(app, base_url='http://localhost') as c:
    response = c.post('/api/observations', json={'object_name': 'restart item', 'location_hint': 'shelf'})
    assert response.status_code == 200, response.text
    obs = response.json()
    image = io.BytesIO()
    Image.new('RGB', (20, 10), 'red').save(image, format='PNG')
    response = c.put(f'/api/observations/{obs["id"]}/snapshot', content=image.getvalue(), headers={'Content-Type': 'image/png'})
    assert response.status_code == 200, response.text
    print(json.dumps(response.json()))
"""
            first = run_python(["-c", save], directory=BACKEND, data_dir=str(data_dir))
            self.assertEqual(first.returncode, 0, first.stderr)
            saved = json.loads(first.stdout)
            self.assertTrue((data_dir / "storage" / "snapshots" / saved["image_path"]).is_file())
            restore = """
import io, json
from PIL import Image
from fastapi.testclient import TestClient
from main import app
with TestClient(app, base_url='http://localhost') as c:
    result = c.get('/api/observations/search', params={'q': 'restart item'})
    assert result.status_code == 200, result.text
    obs = result.json()[0]
    snapshot = c.get('/api/snapshots/' + obs['image_path'])
    assert snapshot.status_code == 200, snapshot.text
    with Image.open(io.BytesIO(snapshot.content)) as image:
        size = image.size
    print(json.dumps({'location': obs['location_hint'], 'size': size}))
"""
            second = run_python(["-c", restore], directory=BACKEND, data_dir=str(data_dir))
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(json.loads(second.stdout), {"location": "shelf", "size": [20, 10]})


if __name__ == "__main__":
    unittest.main()
