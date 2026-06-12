"""Pydantic models for the object memory API."""

from pydantic import BaseModel
from typing import Optional


class Observation(BaseModel):
    id: Optional[int] = None
    object: str
    location: str
    timestamp: str
    confidence: float
    source: str = "manual_cli"
    note: str = ""
    snapshot_path: str = ""
    bbox_x: Optional[float] = None
    bbox_y: Optional[float] = None
    bbox_w: Optional[float] = None
    bbox_h: Optional[float] = None


class ObservationCreate(BaseModel):
    object: str
    location: str
    confidence: float
    source: str = "manual_cli"
    note: str = ""
    snapshot_path: str = ""
    bbox_x: Optional[float] = None
    bbox_y: Optional[float] = None
    bbox_w: Optional[float] = None
    bbox_h: Optional[float] = None


class SettingsUpdate(BaseModel):
    camera_source: Optional[str] = None
    min_confidence: Optional[float] = None
    retention_days: Optional[int] = None


class Stats(BaseModel):
    total: int
    unique_objects: int
    latest_object: Optional[str] = None
