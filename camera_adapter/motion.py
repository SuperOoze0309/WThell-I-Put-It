"""Bounded, sample-based motion experiment for the synthetic red marker only.

The detector reads the small RGB pixels supplied by a source. It does not use
the simulator's planned positions, run a model, or identify real-world objects.
"""
import math
from collections import deque
from dataclasses import dataclass
from datetime import datetime

from .sources import Capture, SimulationFrame


@dataclass(frozen=True)
class MotionResult:
    status: str  # unchanged, movement, or indeterminate
    changed: bool
    label: str | None
    start: tuple[float, float] | None
    end: tuple[float, float] | None
    trajectory: tuple[tuple[float, float], ...]
    analyzed_frames: int
    truncated: bool
    dropped_frames: int
    missed_checks: int
    missed_frames: int
    gap_exceeded: bool
    reason: str
    evidence: Capture | None


def _marker_position(frame: SimulationFrame):
    """Locate exactly one connected red component in actual RGB pixels."""
    pixels = frame.rgb
    width, height = frame.width, frame.height
    red = set()
    for index in range(width * height):
        r, g, b = pixels[3 * index:3 * index + 3]
        if r >= 180 and g <= 80 and b <= 80:
            red.add(index)
    if len(red) < 4 or len(red) > 4096:
        return None
    count = len(red)
    stack = [red.pop()]
    total_x = total_y = 0
    while stack:
        index = stack.pop()
        x, y = index % width, index // width
        total_x += x
        total_y += y
        for neighbor in ((index - 1 if x else -1), (index + 1 if x + 1 < width else -1),
                         (index - width if y else -1), (index + width if y + 1 < height else -1)):
            if neighbor in red:
                red.remove(neighbor)
                stack.append(neighbor)
    if red:  # Multiple red components: identity is ambiguous.
        return None
    return (total_x / count / (width - 1), total_y / count / (height - 1))


def _different(first: SimulationFrame, second: SimulationFrame, threshold: float):
    if first.width != second.width or first.height != second.height:
        return True
    a, b = first.rgb, second.rgb
    if a == b:
        return False
    changed = 0
    for i in range(0, len(a), 3):
        if max(abs(a[i] - b[i]), abs(a[i + 1] - b[i + 1]), abs(a[i + 2] - b[i + 2])) >= 30:
            changed += 1
    return changed / (first.width * first.height) >= threshold


class MotionSampler:
    """Compare sparse check frames; examine bounded intermediate frames on change.

    feed() takes a source frame and its actual monotonic sampling time. Missing
    detail frames must be reported explicitly by the caller. `max_frame_gap`,
    when set, marks large actual gaps indeterminate. The retained byte budget
    covers RGB and timestamp bytes, not Python object overhead. PNG evidence is
    encoded only after a movement has been established.
    """
    def __init__(self, *, check_interval, max_frames=256, max_bytes=48 * 1024 * 1024,
                 max_frame_gap=None, min_changed_fraction=0.003):
        if (isinstance(check_interval, bool) or not isinstance(check_interval, (int, float))
                or not math.isfinite(check_interval) or not .001 <= check_interval <= 86400
                or type(max_frames) is not int or not 2 <= max_frames <= 10000
                or type(max_bytes) is not int or not 1 <= max_bytes <= 256 * 1024 * 1024
                or isinstance(min_changed_fraction, bool) or not isinstance(min_changed_fraction, (int, float))
                or not math.isfinite(min_changed_fraction) or not 0 < min_changed_fraction <= 1):
            raise ValueError("Invalid motion sampling limits.")
        if (max_frame_gap is not None and (isinstance(max_frame_gap, bool)
                or not isinstance(max_frame_gap, (int, float)) or not math.isfinite(max_frame_gap) or max_frame_gap <= 0)):
            raise ValueError("Invalid maximum frame gap.")
        self.check_interval = float(check_interval)
        self.max_frames, self.max_bytes = max_frames, max_bytes
        self.max_frame_gap = max_frame_gap
        self.min_changed_fraction = min_changed_fraction
        self.reset()

    def reset(self):
        """Discard baseline and buffered samples after a pause or source reset."""
        self._origin = None
        self._next_slot = 1
        self._last_time = None
        self._baseline = None
        self._frames = deque()
        self._bytes = 0
        self._dropped = 0
        self._missed = 0
        self._gap_exceeded = False

    @property
    def retained_frames(self):
        return (1 if self._baseline is not None else 0) + len(self._frames)

    @property
    def retained_bytes(self):
        return self._bytes

    @staticmethod
    def _size(frame):
        return len(frame.rgb) + len(frame.observed_at.encode("utf-8"))

    def _append(self, frame, *, check):
        size = self._size(frame)
        base_size = self._size(self._baseline)
        while self._frames and (self.retained_frames + 1 > self.max_frames or self._bytes + size > self.max_bytes):
            old = self._frames.popleft()
            self._bytes -= self._size(old)
            self._dropped += 1
        if base_size + size > self.max_bytes:
            if not check:
                self._dropped += 1
            return False
        self._frames.append(frame)
        self._bytes += size
        return True

    def feed(self, frame: SimulationFrame, now: float, *, missed_frames=0) -> MotionResult | None:
        if (not isinstance(frame, SimulationFrame) or type(frame.width) is not int or type(frame.height) is not int
                or frame.width < 2 or frame.height < 2 or frame.width * frame.height > 65536
                or not isinstance(frame.rgb, bytes) or len(frame.rgb) != frame.width * frame.height * 3
                or not isinstance(frame.observed_at, str) or not frame.observed_at or len(frame.observed_at) > 64
                or not frame.observed_at.isascii()
                or self._size(frame) > self.max_bytes):
            raise ValueError("Invalid or oversized small frame.")
        if (isinstance(now, bool) or not isinstance(now, (int, float)) or not math.isfinite(now)
                or (self._last_time is not None and now < self._last_time)
                or type(missed_frames) is not int or missed_frames < 0):
            raise ValueError("Invalid monotonic frame time or missed-frame count.")
        try:
            observed = datetime.fromisoformat(frame.observed_at)
            if observed.tzinfo is None or observed.utcoffset() is None:
                raise ValueError
        except (ValueError, OverflowError):
            raise ValueError("Frame time must include a valid timezone.") from None
        now = float(now)
        if self._origin is not None and not math.isfinite((now - self._origin) / self.check_interval):
            raise ValueError("Frame time is outside the supported sampling range.")
        if self._baseline is None:
            self._baseline = frame
            self._origin = self._last_time = now
            self._bytes = self._size(frame)
            return None

        if self.max_frame_gap is not None and now - self._last_time > self.max_frame_gap:
            self._gap_exceeded = True
        self._last_time = now
        self._missed += missed_frames
        due = self._origin + self._next_slot * self.check_interval
        is_check = now >= due
        kept = self._append(frame, check=is_check)
        if not is_check:
            return None

        slot = max(self._next_slot, math.floor((now - self._origin) / self.check_interval))
        missed_checks = slot - self._next_slot
        self._next_slot = slot + 1
        truncated = self._dropped > 0 or not kept
        changed = _different(self._baseline, frame, self.min_changed_fraction)
        frames = [self._baseline, *self._frames]
        if not kept:
            frames.append(frame)  # Process current input without retaining it.
        dropped, missed, gap = self._dropped, self._missed, self._gap_exceeded
        if not changed:
            result = MotionResult("unchanged", False, None, None, None, (), 0,
                                  truncated, dropped, missed_checks, missed, gap,
                                  "No difference at the two check frames. Intermediate movement may be missed.", None)
        else:
            positions = [_marker_position(item) for item in frames]
            path = tuple(pos for pos in positions if pos is not None)
            start, end = positions[0], positions[-1]
            reasons = []
            if truncated:
                reasons.append("Frame buffer was truncated")
            if missed_checks or missed or gap:
                reasons.append("Scheduled checks or detail frames were missed")
            if len(frames) < 3:
                reasons.append("No intermediate frame was available")
            if any(item.width != frame.width or item.height != frame.height for item in frames):
                reasons.append("Frame dimensions changed")
            if any(pos is None for pos in positions):
                reasons.append("A unique red marker was not visible in every analyzed frame")
            if start is not None and end is not None and math.dist(start, end) < 0.01:
                reasons.append("No supported marker movement was established")
            status = "indeterminate" if reasons else "movement"
            result = MotionResult(status, True, "simulated red marker" if start and end else None,
                                  start, end, path, len(frames), truncated, dropped, missed_checks,
                                  missed, gap, ". ".join(reasons) + "." if reasons else "Synthetic marker positions from sampled pixels.",
                                  frame.to_capture() if status == "movement" else None)

        # The just-checked frame becomes the next baseline; no double-counting.
        self._baseline = frame
        self._frames.clear()
        self._bytes = self._size(frame)
        self._dropped = self._missed = 0
        self._gap_exceeded = False
        return result
