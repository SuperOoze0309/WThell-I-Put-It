"""
Super Ooze Lab :: local-first object memory API

Start:  uvicorn main:app --reload --host 0.0.0.0 --port 8000
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

import database
from models import ObservationCreate, SettingsUpdate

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
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---- observations ----

@app.get("/api/observations")
def list_observations(limit: int = Query(20, ge=1, le=200), offset: int = Query(0, ge=0)):
    return database.get_observations(limit=limit, offset=offset)


@app.get("/api/observations/search")
def search_observations(q: str = Query(..., min_length=1)):
    return database.search_observations(q)


@app.get("/api/observations/{obs_id}")
def get_observation(obs_id: int):
    obs = database.get_observation_by_id(obs_id)
    if not obs:
        raise HTTPException(status_code=404, detail="Observation not found")
    return obs


@app.post("/api/observations")
def create_observation(body: ObservationCreate):
    obs = database.add_observation(body.model_dump())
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

@app.get("/api/snapshots/{filename}")
def get_snapshot(filename: str):
    filepath = os.path.join(SNAPSHOT_DIR, filename)
    if not os.path.isfile(filepath):
        raise HTTPException(status_code=404, detail="Snapshot not found")
    return FileResponse(filepath)
