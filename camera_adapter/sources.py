"""Capture-source contract and a synthetic, camera-free test source."""

import struct
import uuid
import zlib
from dataclasses import dataclass
from datetime import datetime, timezone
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
