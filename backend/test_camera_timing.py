"""Deterministic cadence checks do not access cameras or sleep."""
import unittest

from camera_adapter.timing import Cadence, parse_density


class CameraTimingTests(unittest.TestCase):
    def test_density_and_bounds(self):
        self.assertAlmostEqual(parse_density("20/s"), .05)
        self.assertAlmostEqual(parse_density("120/min"), .5)
        self.assertAlmostEqual(parse_density("60/h"), 60)
        self.assertAlmostEqual(parse_density("60/s"), 1 / 60)
        for invalid in ("0/s", "61/s", "nan/s", "1/day", "", "1/-s"):
            with self.assertRaises(ValueError):
                parse_density(invalid)

    def test_monotonic_targets_skip_without_backfill(self):
        cadence = Cadence(.05, now=10)
        self.assertEqual(cadence.advance(10), 0)
        self.assertAlmostEqual(cadence.next_tick, 10.05)
        self.assertEqual(cadence.advance(10.16), 2)
        self.assertAlmostEqual(cadence.next_tick, 10.20)
        with self.assertRaises(ValueError):
            cadence.advance(10.19)
        self.assertEqual(cadence.skip_overdue(10.201), 1)
        self.assertAlmostEqual(cadence.next_tick, 10.25)
