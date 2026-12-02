"""Contracts and opt-in registry for trusted local recognition adapters.

No adapter is installed or imported automatically. Adapters are trusted Python
code, not a sandbox; review one before registering it. They receive snapshot
bytes and must return candidates only. The caller decides whether to save them.
"""
import os
import json
import queue
import re
import threading
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from models import Bbox

Capability = Literal["ocr", "objects"]
_ENV = {"ocr": "WHERE_OCR_PROVIDER", "objects": "WHERE_OBJECT_PROVIDER"}
_NAME = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")
_providers: dict[str, dict[str, Callable]] = {"ocr": {}, "objects": {}}
_busy = threading.Lock()
TIMEOUT_SECONDS = 30.0


class TextRegion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=4000)
    bbox: Bbox | None = None
    confidence: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)


class OcrOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(default="", max_length=40000)
    regions: list[TextRegion] = Field(default_factory=list, max_length=200)


class ObjectDetection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=200)
    bbox: Bbox | None = None
    confidence: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)


class ObjectOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    detections: list[ObjectDetection] = Field(default_factory=list, max_length=200)


class OcrResponse(OcrOutput):
    capability: Literal["ocr"]
    provider: str
    snapshot: str


class ObjectResponse(ObjectOutput):
    capability: Literal["objects"]
    provider: str
    snapshot: str


RecognitionResponse = OcrResponse | ObjectResponse


def register_provider(capability: Capability, name: str, recognize: Callable[[bytes], dict]):
    """Register trusted application code explicitly; never import from user input.

    recognize(snapshot_bytes) returns an OcrOutput/ObjectOutput-compatible dict.
    Select the registered name with WHERE_OCR_PROVIDER or WHERE_OBJECT_PROVIDER.
    Registration does not install a model, start a process, or enable a provider.
    """
    if capability not in _providers or not _NAME.fullmatch(name) or not callable(recognize):
        raise ValueError("Invalid recognition provider registration")
    if name in _providers[capability]:
        raise ValueError("Provider is already registered")
    _providers[capability][name] = recognize


def capability_status(capability: Capability):
    name = os.environ.get(_ENV[capability], "").strip()
    if not name:
        return {"status": "not_configured", "provider": None}
    if name not in _providers[capability]:
        return {"status": "unavailable", "provider": name[:64]}
    return {"status": "ready", "provider": name}


class RecognitionBusy(Exception):
    pass


class RecognitionTimeout(Exception):
    pass


class RecognitionFailed(Exception):
    pass


def run(capability: Capability, name: str, image: bytes):
    """Run one bounded request. Timed-out work remains busy until it finishes.

    Python cannot forcibly cancel a provider thread. The single global slot and
    daemon thread prevent accumulating unbounded tasks after a timeout.
    """
    if not _busy.acquire(blocking=False):
        raise RecognitionBusy()
    result = queue.Queue(maxsize=1)
    provider = _providers[capability][name]

    def invoke():
        try:
            output = provider(image)
            output_type = OcrOutput if capability == "ocr" else ObjectOutput
            validated = output_type.model_validate(output)
            if len(json.dumps(validated.model_dump(), ensure_ascii=False).encode("utf-8")) > 131072:
                raise ValueError("Recognition result exceeds size limit")
            result.put((True, validated))
        except BaseException:
            # No input image, model output or provider exception is logged.
            result.put((False, None))
        finally:
            _busy.release()

    try:
        threading.Thread(target=invoke, daemon=True, name="local-recognition").start()
    except Exception:
        _busy.release()
        raise RecognitionFailed() from None
    try:
        success, output = result.get(timeout=TIMEOUT_SECONDS)
    except queue.Empty:
        raise RecognitionTimeout() from None
    if not success:
        raise RecognitionFailed()
    return output
