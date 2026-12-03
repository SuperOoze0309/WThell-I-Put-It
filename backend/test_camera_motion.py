"""Synthetic pixel-based motion tests; no camera or user storage required."""
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from camera_adapter.motion import MotionSampler
from camera_adapter.sources import MovingSimulation, SimulatedSource, SimulationFrame


class MotionSamplerTests(unittest.TestCase):
    def test_movement_reads_actual_pixels_and_evidence_matches_frame(self):
        source = MovingSimulation([(3, 10), (10, 10), (20, 10)])
        sampler = MotionSampler(check_interval=1)
        start, middle, end = source.read(), source.read(), source.read()
        self.assertIsNone(sampler.feed(start, 0))
        self.assertIsNone(sampler.feed(middle, .5))
        result = sampler.feed(end, 1)
        self.assertEqual(result.status, "movement")
        self.assertEqual(result.label, "simulated red marker")
        self.assertEqual(result.analyzed_frames, 3)
        self.assertEqual(result.start, (5 / 63, 12 / 35))
        self.assertEqual(result.trajectory[1], (12 / 63, 12 / 35))
        self.assertEqual(result.end, (22 / 63, 12 / 35))
        self.assertFalse(result.truncated)
        self.assertEqual(result.evidence.observed_at, end.observed_at)
        with Image.open(io.BytesIO(result.evidence.image)) as image:
            self.assertEqual(image.convert("RGB").tobytes(), end.rgb)
            self.assertEqual(image.getpixel((22, 12)), (240, 45, 45))
            self.assertEqual(image.getpixel((5, 12)), (24, 28, 34))
        # A new baseline retains only the last check frame, not the whole history.
        self.assertEqual(sampler.retained_frames, 1)
        self.assertEqual(sampler.retained_bytes, len(end.rgb) + len(end.observed_at.encode("utf-8")))

    def test_static_and_move_out_and_back_do_not_trigger_frame_analysis(self):
        source = MovingSimulation([(4, 10), (4, 10), (4, 10), (20, 10), (4, 10)])
        sampler = MotionSampler(check_interval=1)
        with patch("camera_adapter.motion._marker_position", side_effect=AssertionError("must not analyze unchanged checks")), \
             patch("camera_adapter.sources._png_from_rgb", side_effect=AssertionError("must not encode unchanged frames")):
            self.assertIsNone(sampler.feed(source.read(), 0))
            self.assertIsNone(sampler.feed(source.read(), .5))
            first = sampler.feed(source.read(), 1)
            self.assertEqual((first.status, first.analyzed_frames), ("unchanged", 0))
            self.assertIsNone(sampler.feed(source.read(), 1.5))
            second = sampler.feed(source.read(), 2)
            self.assertEqual((second.status, second.analyzed_frames), ("unchanged", 0))
            self.assertIsNone(second.evidence)

    def test_count_and_byte_caps_mark_truncated_windows_indeterminate(self):
        source = MovingSimulation([(2, 10), (5, 10), (10, 10), (15, 10), (20, 10)])
        frames = [source.read() for _ in range(5)]
        sampler = MotionSampler(check_interval=1, max_frames=3, max_bytes=1024 * 1024)
        for time, frame in zip((0, .25, .5, .75, 1), frames):
            result = sampler.feed(frame, time)
            self.assertLessEqual(sampler.retained_frames, 3)
            self.assertLessEqual(sampler.retained_bytes, sampler.max_bytes)
        self.assertEqual(result.status, "indeterminate")
        self.assertTrue(result.truncated)
        self.assertEqual(result.dropped_frames, 2)
        self.assertEqual(result.analyzed_frames, 3)
        # A byte limit may permit either frame alone but not both together.
        sizes = [len(f.rgb) + len(f.observed_at.encode("utf-8")) for f in frames]
        limit = max(sizes) + min(sizes) - 1
        sampler = MotionSampler(check_interval=1, max_frames=20, max_bytes=limit)
        self.assertIsNone(sampler.feed(frames[0], 0))
        self.assertIsNone(sampler.feed(frames[1], .5))
        result = sampler.feed(frames[2], 1)
        self.assertEqual(result.status, "indeterminate")
        self.assertTrue(result.truncated)
        self.assertLessEqual(sampler.retained_bytes, limit)

    def test_missing_marker_missed_frames_and_missed_checks_are_not_asserted(self):
        source = MovingSimulation([(3, 10), None, (20, 10)])
        sampler = MotionSampler(check_interval=1)
        sampler.feed(source.read(), 0)
        sampler.feed(source.read(), .5)
        result = sampler.feed(source.read(), 1)
        self.assertEqual(result.status, "indeterminate")
        self.assertIn("not visible", result.reason)
        self.assertEqual(result.analyzed_frames, 3)
        source = MovingSimulation([(3, 10), (10, 10), (20, 10)])
        sampler = MotionSampler(check_interval=1, max_frame_gap=.6)
        sampler.feed(source.read(), 0)
        sampler.feed(source.read(), .5, missed_frames=2)
        result = sampler.feed(source.read(), 3)
        self.assertEqual(result.status, "indeterminate")
        self.assertEqual(result.missed_frames, 2)
        self.assertEqual(result.missed_checks, 2)
        self.assertTrue(result.gap_exceeded)
        # After a late check, the next check follows the original grid at t=4.
        self.assertIsNone(sampler.feed(source.read(), 3.5))
        self.assertEqual(sampler.feed(source.read(), 4).status, "unchanged")

    def test_multiple_red_components_and_resolution_change_are_indeterminate(self):
        source = MovingSimulation([(3, 10), (10, 10), (20, 10)])
        first, middle, last = source.read(), source.read(), source.read()
        rgb = bytearray(middle.rgb)
        rgb[:3] = bytes((240, 45, 45))  # another disconnected red component
        noisy = SimulationFrame(middle.width, middle.height, bytes(rgb), middle.observed_at)
        sampler = MotionSampler(check_interval=1)
        sampler.feed(first, 0)
        sampler.feed(noisy, .5)
        self.assertEqual(sampler.feed(last, 1).status, "indeterminate")
        other = MovingSimulation([(2, 2)], width=32, height=24).read()
        sampler.reset()
        sampler.feed(first, 0)
        sampler.feed(middle, .5)
        self.assertEqual(sampler.feed(other, 1).status, "indeterminate")

    def test_reset_timing_and_old_simulation_bytes(self):
        self.assertEqual(MotionSampler(check_interval=86400, max_frame_gap=108000).max_frame_gap, 108000)
        source = MovingSimulation([(3, 10), (8, 10)])
        sampler = MotionSampler(check_interval=1)
        sampler.feed(source.read(), 1)
        with self.assertRaises(ValueError):
            sampler.feed(source.read(), .9)
        sampler.reset()
        self.assertEqual((sampler.retained_frames, sampler.retained_bytes), (0, 0))
        self.assertIsNone(sampler.feed(source.read(), 10))
        old = SimulatedSource()
        first, second = old.capture(), old.capture()
        self.assertIs(first.image, second.image)
        self.assertNotEqual(first.request_id, second.request_id)
        self.assertTrue(first.observed_at.endswith("+00:00"))
        self.assertTrue(second.observed_at.endswith("+00:00"))


if __name__ == "__main__":
    unittest.main()
