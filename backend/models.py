"""Pydantic models for the object memory API — standardized schema."""

import re
from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# Extended calendar dates with a time and offset. Permit the common space
# separator and ISO offsets with or without a colon; retain at most the six
# fractional digits supported by datetime rather than silently truncating.
_OBSERVED_AT_FORMAT = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt ]"
    r"[0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:[.,][0-9]{1,6})?)?"
    r"(?:[Zz]|[+-](?:[01][0-9]|2[0-3])(?::?[0-5][0-9])?)\Z"
)


def normalize_observed_at(value):
    """Accept only an ISO 8601 string with a timezone; store a UTC string."""
    if value is None:
        return None
    if not isinstance(value, str) or not _OBSERVED_AT_FORMAT.fullmatch(value):
        raise ValueError("Observed time must be an ISO 8601 string with a timezone and at most 6 fractional digits")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "Z" if value.endswith("z") else value)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("Observed time must include a timezone")
        return parsed.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError):
        raise ValueError("Observed time must be a valid ISO 8601 string with a timezone") from None


class Bbox(BaseModel):
    x: float = Field(ge=0, le=1, allow_inf_nan=False)
    y: float = Field(ge=0, le=1, allow_inf_nan=False)
    w: float = Field(gt=0, le=1, allow_inf_nan=False)
    h: float = Field(gt=0, le=1, allow_inf_nan=False)

    @model_validator(mode="after")
    def within_image(self):
        if self.x + self.w > 1 or self.y + self.h > 1:
            raise ValueError("Bounding box must fit within the image")
        return self


class MovementPosition(BaseModel):
    """Position in normalized image coordinates, with an optional named zone."""
    model_config = ConfigDict(extra="forbid")
    x: float = Field(ge=0, le=1, allow_inf_nan=False, strict=True)
    y: float = Field(ge=0, le=1, allow_inf_nan=False, strict=True)
    zone: Optional[str] = Field(default=None, min_length=1, max_length=120, strict=True)

    @field_validator("zone", mode="before")
    @classmethod
    def strip_zone(cls, value):
        return value.strip() if isinstance(value, str) else value


class Movement(BaseModel):
    """Read-only creation-time provenance, not an assertion of actual identity."""
    model_config = ConfigDict(extra="forbid")
    start: MovementPosition
    end: MovementPosition
    analyzed_frames: int = Field(ge=2, le=10000, strict=True)


class Observation(BaseModel):
    id: Optional[int] = None
    object_name: str
    object_type: str = "unknown"
    location_hint: str = ""
    camera_id: str = "manual_cli"
    confidence: float = 0.5
    timestamp: Optional[str] = None
    observed_at: Optional[str] = None
    image_path: str = ""
    bbox: Optional[Bbox] = None
    status: str = "observed"
    notes: str = ""
    movement: Optional[Movement] = None


class ObservationCreate(BaseModel):
    object_name: str = Field(min_length=1, max_length=200)
    object_type: str = Field(default="unknown", max_length=200)
    location_hint: str = Field(default="", max_length=1000)
    camera_id: str = Field(default="manual_cli", max_length=200)
    confidence: float = Field(default=0.5, ge=0, le=1, allow_inf_nan=False)
    image_path: str = Field(default="", max_length=255)
    bbox: Optional[Bbox] = None
    status: Literal["observed", "uncertain", "missing"] = "observed"
    notes: str = Field(default="", max_length=4000)
    observed_at: Optional[str] = None
    movement: Optional[Movement] = None

    @field_validator("observed_at", mode="before")
    @classmethod
    def validate_observed_at(cls, value):
        return normalize_observed_at(value)

    @field_validator("object_name", mode="before")
    @classmethod
    def strip_name(cls, value):
        return value.strip() if isinstance(value, str) else value


class SettingsUpdate(BaseModel):
    camera_source: Optional[str] = Field(default=None, max_length=1000)
    min_confidence: Optional[float] = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    retention_days: Optional[int] = Field(default=None, ge=1, le=365)


class ObservationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Defaults permit omitted fields; observed_at may also be explicitly cleared.
    object_name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    location_hint: Optional[str] = Field(default=None, max_length=1000)
    notes: Optional[str] = Field(default=None, max_length=4000)
    confidence: Optional[float] = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    observed_at: Optional[str] = None

    @field_validator("observed_at", mode="before")
    @classmethod
    def validate_observed_at(cls, value):
        return normalize_observed_at(value)

    @field_validator("object_name", "location_hint", "notes", "confidence", mode="before")
    @classmethod
    def reject_null_and_strip_name(cls, value, info):
        if value is None:
            raise ValueError("Field cannot be null")
        return value.strip() if info.field_name == "object_name" and isinstance(value, str) else value


class Stats(BaseModel):
    total: int
    unique_objects: int
    latest_object: Optional[str] = None
