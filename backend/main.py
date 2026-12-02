"""
Super Ooze Lab :: local-first object memory API

Start:  uvicorn main:app --reload --host 127.0.0.1 --port 8000
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

import database
from local_guard import LocalRequestGuard
import snapshots
from models import ObservationCreate, ObservationUpdate, SettingsUpdate

# ---- app setup ----

SNAPSHOT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "storage", "snapshots")


@asynccontextmanager
async def lifespan(app: FastAPI):
    database.init_db()
    os.makedirs(SNAPSHOT_DIR, exist_ok=True)
    yield


app = FastAPI(title="Super Ooze Lab API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)
app.add_middleware(LocalRequestGuard)


# ---- observations ----

@app.get("/api/observations")
def list_observations(limit: int = Query(20, ge=1, le=200), offset: int = Query(0, ge=0)):
    return database.get_observations(limit=limit, offset=offset)


@app.get("/api/observations/search")
def search_observations(
    q: str = Query(..., min_length=1),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    return database.search_observations(q, limit=limit, offset=offset)


@app.get("/api/observations/{obs_id}")
def get_observation(obs_id: int):
    obs = database.get_observation_by_id(obs_id)
    if not obs:
        raise HTTPException(status_code=404, detail="Observation not found")
    return obs


@app.post("/api/observations")
def create_observation(body: ObservationCreate):
    with snapshots.lock:
        obs = database.add_observation(body.model_dump())
    return obs


@app.delete("/api/observations/{obs_id}", status_code=204)
def delete_observation(obs_id: int):
    if not snapshots.delete_observation(SNAPSHOT_DIR, obs_id):
        raise HTTPException(status_code=404, detail="Observation not found")


@app.patch("/api/observations/{obs_id}")
def update_observation(obs_id: int, body: ObservationUpdate):
    obs = database.update_observation(obs_id, body.model_dump(exclude_unset=True))
    if obs is None:
        raise HTTPException(status_code=404, detail="Observation not found")
    return obs


# ---- stats ----

@app.get("/api/stats")
def get_stats():
    return database.get_stats()


# ---- settings ----

@app.get("/api/settings")
def get_settings():
    return database.get_settings()


@app.put("/api/settings")
def update_settings(body: SettingsUpdate):
    return database.update_settings(body.model_dump(exclude_none=True))


# ---- snapshots ----

@app.put("/api/observations/{obs_id}/snapshot")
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


@app.delete("/api/observations/{obs_id}/snapshot")
def delete_snapshot(obs_id: int):
    obs = snapshots.detach(SNAPSHOT_DIR, obs_id)
    if obs is None:
        raise HTTPException(status_code=404, detail="Observation not found")
    return obs

@app.get("/api/snapshots/{filename}")
def get_snapshot(filename: str):
    if filename in (".", "..") or os.path.basename(filename) != filename:
        raise HTTPException(status_code=404, detail="Snapshot not found")
    filepath = os.path.join(SNAPSHOT_DIR, filename)
    if os.path.islink(filepath) or not os.path.isfile(filepath):
        raise HTTPException(status_code=404, detail="Snapshot not found")
    return FileResponse(filepath)
