"""
Super Ooze Lab :: local-first object memory API

Start:  uvicorn main:app --reload --host 127.0.0.1 --port 8000
"""

import os
import re
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool

import database
from local_guard import LocalRequestGuard
import snapshots
import recognition
from models import ObservationCreate, ObservationUpdate, SettingsUpdate
from runtime_paths import SNAPSHOT_DIR

# ---- app setup ----

routes = APIRouter()


@asynccontextmanager
async def lifespan(app: FastAPI):
    database.init_db()
    os.makedirs(SNAPSHOT_DIR, exist_ok=True)
    yield


def create_app():
    app = FastAPI(title="Where API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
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


@routes.get("/api/observations/{obs_id}")
def get_observation(obs_id: int):
    obs = database.get_observation_by_id(obs_id)
    if not obs:
        raise HTTPException(status_code=404, detail="Observation not found")
    return obs


@routes.post("/api/observations")
def create_observation(body: ObservationCreate):
    with snapshots.lock:
        obs = database.add_observation(body.model_dump())
    return obs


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
