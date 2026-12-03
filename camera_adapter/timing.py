"""Bounded uniform sampling rates and monotonic, skip-ahead scheduling."""

import math
import re
import time

MIN_PERIOD = 1 / 60
MAX_PERIOD = 86400
_DENSITY = re.compile(r"\s*(\d+(?:\.\d+)?|\.\d+)\s*/\s*(s|sec|min|h)\s*\Z", re.IGNORECASE)


def parse_density(value):
    """Return period in seconds for e.g. 20/s or 120/min (max 60/s)."""
    match = _DENSITY.fullmatch(value)
    if not match:
        raise ValueError("Use a density such as 20/s, 120/min, or 60/h.")
    amount = float(match.group(1))
    seconds = {"s": 1, "sec": 1, "min": 60, "h": 3600}[match.group(2).lower()]
    if not math.isfinite(amount) or amount <= 0:
        raise ValueError("Sampling density must be a positive finite number.")
    period = seconds / amount
    if not math.isfinite(period) or not MIN_PERIOD <= period <= MAX_PERIOD:
        raise ValueError("Sampling density must be between 1/day and 60/s.")
    return period


class Cadence:
    """Schedule targets on a monotonic clock, skipping overdue slots."""

    def __init__(self, period, *, now=None):
        if not math.isfinite(period) or not MIN_PERIOD <= period <= MAX_PERIOD:
            raise ValueError("Sampling interval must be between 1/60 and 86400 seconds.")
        self.period = period
        self.next_tick = time.monotonic() if now is None else now

    def advance(self, now):
        """Mark a due frame and return the number of older slots skipped."""
        if now < self.next_tick:
            raise ValueError("Sampling target is not due yet.")
        skipped = max(0, math.floor((now - self.next_tick) / self.period))
        self.next_tick += (skipped + 1) * self.period
        if self.next_tick <= now:
            self.next_tick = now + self.period
        return skipped

    def wait(self, stop_event):
        """Wait for one target; return skipped count or None on stop."""
        while not stop_event.is_set():
            now = time.monotonic()
            delay = self.next_tick - now
            if delay <= 0:
                return self.advance(now)
            if stop_event.wait(delay):
                return None
        return None

    def skip_overdue(self, now):
        """Skip targets passed while acquiring/processing the current frame."""
        if now < self.next_tick:
            return 0
        skipped = math.floor((now - self.next_tick) / self.period) + 1
        self.next_tick += skipped * self.period
        if self.next_tick <= now:
            self.next_tick = now + self.period
        return skipped
