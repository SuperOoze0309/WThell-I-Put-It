"""
Super Ooze Lab :: local-first object memory API

Start:  uvicorn main:app --reload --host 127.0.0.1 --port 8000
"""

import os
import re
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import ValidationError
from python_multipart.multipart import parse_options_header
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

import database
import idempotency
from local_guard import LocalRequestGuard
import snapshots
import recognition
from models import ObservationCreate, ObservationUpdate, SettingsUpdate
from runtime_paths import SNAPSHOT_DIR

# ---- app setup ----

routes = APIRouter()

_MAX_OBSERVATION_FIELD = 64 * 1024
_MAX_MULTIPART_BODY = snapshots.MAX_BYTES + 128 * 1024
_IDEMPOTENCY_PARAMETER = {
    "name": "Idempotency-Key", "in": "header", "required": False,
    "description": "Reuse for an identical creation request; never reuse for different content.",
    "schema": {"type": "string", "minLength": 1, "maxLength": 128, "pattern": "^[A-Za-z0-9_.:-]+$"},
}


class _MultipartTooLarge(Exception):
    pass


class _CompleteMultipartParser(MultiPartParser):
    """Track the final boundary; python-multipart.finalize does not check it."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.complete = False

    def on_end(self):
        self.complete = True


@asynccontextmanager
async def lifespan(app: FastAPI):
    database.init_db()
    os.makedirs(SNAPSHOT_DIR, exist_ok=True)
    yield


def create_app():
    app = FastAPI(title="Where API", version="0.1.0", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError):
        # Pydantic's invalid input may contain NaN/Infinity, which cannot be
        # JSON-encoded in an error response. Omit raw inputs and contexts too,
        # so private image metadata and text are not reflected to callers.
        errors = [{"type": error["type"], "loc": error["loc"], "msg": error["msg"]}
                  for error in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": errors})

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Idempotency-Key"],
    )
    app.add_middleware(LocalRequestGuard)
    app.include_router(routes)
    return app


# ---- observations ----

@routes.get("/api/observations")
def list_observations(limit: int = Query(20, ge=1, le=200), offset: int = Query(0, ge=0)):
    return database.get_observations(limit=limit, offset=offset)


@routes.get("/api/observations/search")
def search_observations(
    q: str = Query(..., min_length=1),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    return database.search_observations(q, limit=limit, offset=offset)


@routes.post(
    "/api/observations/with-snapshot", status_code=201,
    openapi_extra={"parameters": [_IDEMPOTENCY_PARAMETER], "requestBody": {"required": True, "content": {"multipart/form-data": {
        "schema": {"type": "object", "required": ["observation", "snapshot"], "properties": {
            "observation": {"type": "string", "description": "JSON-encoded ObservationCreate"},
            "snapshot": {"type": "string", "format": "binary"},
        }}
    }}}},
)
async def create_observation_with_snapshot(request: Request):
    """Create a record and its image with one bounded multipart request."""
    key = idempotency.request_key(request)
    try:
        media_type, parameters = parse_options_header(request.headers.get("content-type", ""))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid multipart content type.") from None
    if media_type != b"multipart/form-data":
        raise HTTPException(status_code=415, detail="Use multipart/form-data with observation and snapshot fields.")
    boundary = parameters.get(b"boundary", b"")
    if not re.fullmatch(rb"[A-Za-z0-9'()+_,./:=? \-]{1,70}", boundary) or boundary.endswith(b" "):
        raise HTTPException(status_code=400, detail="Invalid multipart boundary.")
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            length = int(content_length)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid content length.") from None
        if length < 0:
            raise HTTPException(status_code=400, detail="Invalid content length.")
        if length > _MAX_MULTIPART_BODY:
            raise HTTPException(status_code=413, detail="Multipart request exceeds the size limit.")

    async def bounded_stream():
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > _MAX_MULTIPART_BODY:
                raise _MultipartTooLarge()
            yield chunk

    parser = _CompleteMultipartParser(
        request.headers, bounded_stream(), max_files=1, max_fields=1,
        max_part_size=_MAX_OBSERVATION_FIELD,
    )
    try:
        form = await parser.parse()
    except _MultipartTooLarge:
        raise HTTPException(status_code=413, detail="Multipart request exceeds the size limit.") from None
    except MultiPartException:
        raise HTTPException(status_code=400, detail="Invalid multipart form or too many fields.") from None
    try:
        if not parser.complete:
            raise HTTPException(status_code=400, detail="Incomplete multipart form.")
        parts = form.multi_items()
        if len(parts) != 2 or {key for key, _ in parts} != {"observation", "snapshot"}:
            raise HTTPException(status_code=422, detail="Provide one observation field and one snapshot file.")
        raw, photo = form.get("observation"), form.get("snapshot")
        if not isinstance(raw, str) or not isinstance(photo, UploadFile):
            raise HTTPException(status_code=422, detail="Observation must be JSON text and snapshot must be a file.")
        try:
            body = ObservationCreate.model_validate_json(raw)
        except ValidationError:
            raise HTTPException(status_code=422, detail="Invalid observation data.") from None
        if body.image_path:
            raise HTTPException(status_code=422, detail="Snapshot path is assigned by the server.")
        content_type = (photo.content_type or "").split(";", 1)[0].strip().lower()
        if content_type not in snapshots.FORMATS:
            raise HTTPException(status_code=415, detail="Use a JPEG, PNG, or WebP image.")
        if photo.size is not None and photo.size > snapshots.MAX_BYTES:
            raise HTTPException(status_code=413, detail="Image exceeds the 8 MiB limit.")
        image = await photo.read(snapshots.MAX_BYTES + 1)
        if len(image) > snapshots.MAX_BYTES:
            raise HTTPException(status_code=413, detail="Image exceeds the 8 MiB limit.")
    finally:
        await form.close()
    # No request resource cleanup may fail after the database has committed.
    try:
        data = body.model_dump()
        fingerprint = None
        if key:
            # Hashing up to 8 MiB and accessing SQLite should not occupy the
            # event loop while other local UI requests are waiting.
            def lookup():
                value = idempotency.fingerprint("with-snapshot", data, image, content_type)
                return value, database.find_idempotent(key, value)
            fingerprint, previous = await run_in_threadpool(lookup)
            if previous is not None:
                return previous
        return await run_in_threadpool(
            snapshots.create_observation, SNAPSHOT_DIR, data, image, content_type,
            idempotency_key=key, fingerprint=fingerprint,
        )
    except database.IdempotencyConflict:
        raise HTTPException(status_code=409, detail="Idempotency-Key was used for a different request.") from None
    except database.IdempotencyGone:
        raise HTTPException(status_code=410, detail="The original observation was deleted; it will not be recreated.") from None
    except snapshots.InvalidSnapshot as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@routes.get("/api/observations/{obs_id}")
def get_observation(obs_id: int):
    obs = database.get_observation_by_id(obs_id)
    if not obs:
        raise HTTPException(status_code=404, detail="Observation not found")
    return obs


@routes.post("/api/observations", openapi_extra={"parameters": [_IDEMPOTENCY_PARAMETER]})
def create_observation(body: ObservationCreate, request: Request):
    key = idempotency.request_key(request)
    data = body.model_dump()
    fingerprint = idempotency.fingerprint("observation", data) if key else None
    try:
        with snapshots.lock:
            return database.add_observation(data, idempotency_key=key, fingerprint=fingerprint)
    except database.IdempotencyConflict:
        raise HTTPException(status_code=409, detail="Idempotency-Key was used for a different request.") from None
    except database.IdempotencyGone:
        raise HTTPException(status_code=410, detail="The original observation was deleted; it will not be recreated.") from None


@routes.delete("/api/observations/{obs_id}", status_code=204)
def delete_observation(obs_id: int):
    if not snapshots.delete_observation(SNAPSHOT_DIR, obs_id):
        raise HTTPException(status_code=404, detail="Observation not found")


@routes.patch("/api/observations/{obs_id}")
def update_observation(obs_id: int, body: ObservationUpdate):
    obs = database.update_observation(obs_id, body.model_dump(exclude_unset=True))
    if obs is None:
        raise HTTPException(status_code=404, detail="Observation not found")
    return obs


# ---- stats ----

@routes.get("/api/stats")
def get_stats():
    return database.get_stats()


# ---- optional local recognition ----

@routes.get("/api/recognition/capabilities")
def recognition_capabilities():
    return {name: recognition.capability_status(name) for name in ("ocr", "objects")}


@routes.post("/api/observations/{obs_id}/recognition/{capability}", response_model=recognition.RecognitionResponse)
def recognize_snapshot(obs_id: int, capability: Literal["ocr", "objects"]):
    status = recognition.capability_status(capability)
    if status["status"] != "ready":
        raise HTTPException(status_code=503, detail="No local provider is configured for this capability.")
    # Read only the record's stored snapshot, never a user-provided path. The
    # snapshot lock protects the read against normal in-process replacement.
    with snapshots.lock:
        obs = database.get_observation_by_id(obs_id)
        if obs is None:
            raise HTTPException(status_code=404, detail="Observation not found")
        filename = obs.get("image_path") or ""
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", filename) or filename in (".", ".."):
            raise HTTPException(status_code=409, detail="This observation has no usable snapshot.")
        path = os.path.join(SNAPSHOT_DIR, filename)
        try:
            if os.path.islink(path):
                raise OSError("Snapshot is a link")
            with open(path, "rb") as f:
                image = f.read(snapshots.MAX_BYTES + 1)
        except OSError:
            raise HTTPException(status_code=409, detail="The observation snapshot is unavailable.") from None
        if not image or len(image) > snapshots.MAX_BYTES:
            raise HTTPException(status_code=409, detail="The observation snapshot is invalid or too large.")
    try:
        output = recognition.run(capability, status["provider"], image)
    except recognition.RecognitionBusy:
        raise HTTPException(status_code=503, detail="A recognition request is already running; try again later.") from None
    except recognition.RecognitionTimeout:
        raise HTTPException(status_code=504, detail="The local recognition provider timed out.") from None
    except recognition.RecognitionFailed:
        raise HTTPException(status_code=502, detail="The local recognition provider failed or returned invalid data.") from None
    with snapshots.lock:
        current = database.get_observation_by_id(obs_id)
        if current is None or current.get("image_path") != filename:
            raise HTTPException(status_code=409, detail="The snapshot changed during recognition. Try again.")
    return {"capability": capability, "provider": status["provider"], "snapshot": filename, **output.model_dump()}


# ---- settings ----

@routes.get("/api/settings")
def get_settings():
    return database.get_settings()


@routes.put("/api/settings")
def update_settings(body: SettingsUpdate):
    return database.update_settings(body.model_dump(exclude_none=True))


# ---- snapshots ----

@routes.put("/api/observations/{obs_id}/snapshot")
async def upload_snapshot(obs_id: int, request: Request):
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type not in snapshots.FORMATS:
        raise HTTPException(status_code=415, detail="Use a JPEG, PNG, or WebP image.")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) < 0 or int(content_length) > snapshots.MAX_BYTES:
                raise HTTPException(status_code=413, detail="Image exceeds the 8 MiB limit.")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid content length.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > snapshots.MAX_BYTES:
            raise HTTPException(status_code=413, detail="Image exceeds the 8 MiB limit.")
        data.extend(chunk)
    try:
        obs = await run_in_threadpool(snapshots.replace, SNAPSHOT_DIR, obs_id, bytes(data), content_type)
    except snapshots.InvalidSnapshot as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if obs is None:
        raise HTTPException(status_code=404, detail="Observation not found")
    return obs


@routes.delete("/api/observations/{obs_id}/snapshot")
def delete_snapshot(obs_id: int):
    obs = snapshots.detach(SNAPSHOT_DIR, obs_id)
    if obs is None:
        raise HTTPException(status_code=404, detail="Observation not found")
    return obs

@routes.get("/api/snapshots/{filename}")
def get_snapshot(filename: str, preview: bool = False):
    if filename in (".", "..") or os.path.basename(filename) != filename:
        raise HTTPException(status_code=404, detail="Snapshot not found")
    filepath = os.path.join(SNAPSHOT_DIR, filename)
    if os.path.islink(filepath) or not os.path.isfile(filepath):
        raise HTTPException(status_code=404, detail="Snapshot not found")
    if preview:
        try:
            content = snapshots.preview(filepath)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="Snapshot not found") from None
        except snapshots.InvalidSnapshot as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return Response(content=content, media_type="image/jpeg", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
    return FileResponse(filepath)


app = create_app()
