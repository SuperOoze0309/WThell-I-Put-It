import json
import tempfile
import unittest
from pathlib import Path

from camera_adapter.zones import describe_point, load_zones


class CameraZoneTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "zones.json"

    def load(self, entries):
        self.path.write_text(json.dumps({"zones": entries}), encoding="utf-8-sig")
        return load_zones(self.path)

    def test_touching_zones_outer_edge_and_unmapped_points(self):
        zones = self.load([
            {"name": " 书桌 ", "bounds": [0, 0, .5, 1]},
            {"name": "置物架", "bounds": [.5, .4, 1, 1]},
        ])
        self.assertEqual(describe_point((0, 1), zones), {"x": 0, "y": 1, "zone": "书桌"})
        self.assertEqual(describe_point((.5, .4), zones)["zone"], "置物架")
        self.assertEqual(describe_point((1, 1), zones)["zone"], "置物架")
        self.assertEqual(describe_point((.8, .1), zones), {"x": .8, "y": .1})

    def test_invalid_zone_configuration_is_rejected(self):
        zone = {"name": "Desk", "bounds": [0, 0, .6, 1]}
        for entries in (
            [],
            [zone, {"name": "Shelf", "bounds": [.5, 0, 1, 1]}],
            [{**zone, "bounds": [True, 0, 1, 1]}],
            [{**zone, "bounds": [float("nan"), 0, 1, 1]}],
            [{**zone, "bounds": [.6, 0, .6, 1]}],
            [{**zone, "name": "   "}],
            [{**zone, "name": "\ud800"}],
        ):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                self.load(entries)

    def test_missing_invalid_and_oversized_files_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "read"):
            load_zones(self.path)
        self.path.write_bytes(b"\xff")
        with self.assertRaisesRegex(ValueError, "UTF-8 JSON"):
            load_zones(self.path)
        self.path.write_bytes(b" " * (32 * 1024 + 1))
        with self.assertRaisesRegex(ValueError, "32 KiB"):
            load_zones(self.path)
