"""Load named rectangles in normalized camera coordinates."""

import json
from dataclasses import dataclass
from pathlib import Path

_MAX_BYTES = 32 * 1024
_MAX_ZONES = 32


@dataclass(frozen=True)
class Zone:
    name: str
    bounds: tuple[float, float, float, float]

    def contains(self, x, y):
        left, top, right, bottom = self.bounds
        return (
            (left <= x < right or x == right == 1)
            and (top <= y < bottom or y == bottom == 1)
        )


def load_zones(path):
    try:
        with Path(path).open("rb") as file:
            raw = file.read(_MAX_BYTES + 1)
    except OSError:
        raise ValueError("Could not read the zones file.") from None
    if len(raw) > _MAX_BYTES:
        raise ValueError("The zones file must be at most 32 KiB.")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise ValueError("The zones file must be UTF-8 JSON.") from None
    if (not isinstance(data, dict) or set(data) != {"zones"} or not isinstance(data["zones"], list)
            or not 1 <= len(data["zones"]) <= _MAX_ZONES):
        raise ValueError("The zones file must contain a 'zones' list with 1 to 32 entries.")

    zones = []
    for entry in data["zones"]:
        if not isinstance(entry, dict) or set(entry) != {"name", "bounds"}:
            raise ValueError("Each zone needs a name and bounds.")
        name, bounds = entry["name"], entry["bounds"]
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
            raise ValueError("A zone name must contain 1 to 120 characters.")
        name = name.strip()
        try:
            name.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("A zone name must use valid Unicode characters.") from None
        if (not isinstance(bounds, list) or len(bounds) != 4
                or any(type(value) not in (int, float) or not 0 <= value <= 1 for value in bounds)):
            raise ValueError("Zone bounds must be four numbers between 0 and 1.")
        left, top, right, bottom = bounds
        if left >= right or top >= bottom:
            raise ValueError("Zone bounds must enclose an area in left, top, right, bottom order.")
        for zone in zones:
            other_left, other_top, other_right, other_bottom = zone.bounds
            if max(left, other_left) < min(right, other_right) and max(top, other_top) < min(bottom, other_bottom):
                raise ValueError("Zone interiors must not overlap.")
        zones.append(Zone(name, (left, top, right, bottom)))
    return tuple(zones)


def describe_point(position, zones):
    x, y = position
    point = {"x": x, "y": y}
    for zone in zones:
        if zone.contains(x, y):
            point["zone"] = zone.name
            break
    return point
