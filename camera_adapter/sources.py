"""Capture-source contract and a synthetic, camera-free test source."""

import struct
import uuid
import zlib
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from typing import Protocol


@dataclass(frozen=True)
class Capture:
    """One capture and the stable metadata used for every upload attempt."""

    image: bytes
    content_type: str
    observed_at: str
    request_id: str


class Source(Protocol):
    """A source returns one image; future sources may acquire one differently."""

    def capture(self) -> Capture:
        ...


def _chunk(kind: bytes, data: bytes) -> bytes:
    payload = kind + data
    return struct.pack(">I", len(data)) + payload + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)


@lru_cache(maxsize=1)
def _synthetic_png() -> bytes:
    """Create a small color-bar test pattern using only the standard library."""
    width, height = 320, 180
    colors = ((235, 235, 235), (239, 192, 41), (36, 176, 176),
              (50, 177, 80), (174, 59, 172), (215, 65, 65), (50, 75, 180))
    row = b"\x00" + b"".join(bytes(colors[min(x * len(colors) // width, len(colors) - 1)]) for x in range(width))
    pixels = row * height
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + _chunk(b"IDAT", zlib.compress(pixels))
        + _chunk(b"IEND", b"")
    )


class SimulatedSource:
    """Produce a fresh capture with a synthetic image and no device access."""

    def capture(self) -> Capture:
        observed_at = datetime.now(timezone.utc).isoformat()
        return Capture(
            image=_synthetic_png(),
            content_type="image/png",
            observed_at=observed_at,
            request_id=str(uuid.uuid4()),
        )


@dataclass(frozen=True)
class SimulationFrame:
    """A small RGB frame and the UTC time at which its pixels were sampled."""
    width: int
    height: int
    rgb: bytes
    observed_at: str

    def to_capture(self) -> Capture:
        """Encode evidence only when needed; preserve the original sample time."""
        return Capture(
            image=_png_from_rgb(self.width, self.height, self.rgb), content_type="image/png",
            observed_at=self.observed_at, request_id=str(uuid.uuid4()),
        )


def _png_from_rgb(width: int, height: int, rgb: bytes) -> bytes:
    stride = width * 3
    rows = b"".join(b"\x00" + rgb[y * stride:(y + 1) * stride] for y in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + _chunk(b"IDAT", zlib.compress(rows))
        + _chunk(b"IEND", b"")
    )


class MovingSimulation:
    """Synthetic scene with one red square; no camera or vision model is used.

    Positions are the square's top-left pixel, or None to hide the marker. The
    final position is held after the supplied sequence ends. Analysis must read
    pixels rather than consulting this generator's positions.
    """
    def __init__(self, positions=None, *, width=64, height=36, marker_size=5):
        if (type(width) is not int or type(height) is not int or type(marker_size) is not int
                or width < 2 or height < 2 or width * height > 65536
                or marker_size < 2 or marker_size > min(width, height)):
            raise ValueError("Invalid simulated frame size.")
        if positions is None:
            positions = ((5, 12), (5, 12), (10, 12), (15, 12), (20, 12),
                         (25, 12), (30, 12), (40, 12), (50, 12), (50, 12))
        positions = tuple(positions)
        if not positions:
            raise ValueError("At least one simulated position is required.")
        for pos in positions:
            if pos is None:
                continue
            if (not isinstance(pos, (tuple, list)) or len(pos) != 2
                    or type(pos[0]) is not int or type(pos[1]) is not int
                    or not 0 <= pos[0] <= width - marker_size or not 0 <= pos[1] <= height - marker_size):
                raise ValueError("Invalid simulated marker position.")
        self.width, self.height, self.marker_size = width, height, marker_size
        self._positions = tuple(None if pos is None else tuple(pos) for pos in positions)
        self._index = 0

    def read(self) -> SimulationFrame:
        position = self._positions[min(self._index, len(self._positions) - 1)]
        self._index += 1
        pixels = bytearray(bytes((24, 28, 34)) * (self.width * self.height))
        if position is not None:
            x0, y0 = position
            for y in range(y0, y0 + self.marker_size):
                for x in range(x0, x0 + self.marker_size):
                    offset = (y * self.width + x) * 3
                    pixels[offset:offset + 3] = bytes((240, 45, 45))
        rgb = bytes(pixels)
        return SimulationFrame(self.width, self.height, rgb, datetime.now(timezone.utc).isoformat())
