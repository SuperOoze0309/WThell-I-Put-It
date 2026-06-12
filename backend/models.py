"""Pydantic models for the object memory API — standardized schema."""

from pydantic import BaseModel
from typing import Optional


class Bbox(BaseModel):
    x: float
    y: float
    w: float
    h: float


class Observation(BaseModel):
    id: Optional[int] = None
    object_name: str
    object_type: str = "unknown"
    location_hint: str = ""
    camera_id: str = "manual_cli"
    confidence: float = 0.5
    timestamp: Optional[str] = None
    image_path: str = ""
    bbox: Optional[Bbox] = None
    status: str = "observed"
    notes: str = ""


class ObservationCreate(BaseModel):
    object_name: str
    object_type: str = "unknown"
    location_hint: str = ""
    camera_id: str = "manual_cli"
    confidence: float = 0.5
    image_path: str = ""
    bbox: Optional[Bbox] = None
    status: str = "observed"
    notes: str = ""


class SettingsUpdate(BaseModel):
    camera_source: Optional[str] = None
    min_confidence: Optional[float] = None
    retention_days: Optional[int] = None


class Stats(BaseModel):
    total: int
    unique_objects: int
    latest_object: Optional[str] = None
