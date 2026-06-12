"""SQLite database for object memory observations and settings."""

import json
import os
import sqlite3
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "memory.db")

# Path to JSON demo data for import
_JSON_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "examples", "sample_memory.json",
)


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def _row_to_obs(row):
    """Convert a sqlite3.Row to a dict with nested bbox."""
    d = dict(row)
    # assemble bbox from flat columns
    if d.get("bbox_x") is not None:
        d["bbox"] = {
            "x": d.pop("bbox_x"),
            "y": d.pop("bbox_y"),
            "w": d.pop("bbox_w"),
            "h": d.pop("bbox_h"),
        }
    else:
        d["bbox"] = None
        for k in ("bbox_x", "bbox_y", "bbox_w", "bbox_h"):
            d.pop(k, None)
    return d


# ---- schema ----

def init_db(migrate_json=True):
    """Create tables and optionally import demo data."""
    conn = get_connection()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS observations (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            object_name   TEXT    NOT NULL,
            object_type   TEXT    DEFAULT 'unknown',
            location_hint TEXT    DEFAULT '',
            camera_id     TEXT    DEFAULT 'manual_cli',
            confidence    REAL    NOT NULL,
            timestamp     TEXT    NOT NULL,
            image_path    TEXT    DEFAULT '',
            bbox_x        REAL,
            bbox_y        REAL,
            bbox_w        REAL,
            bbox_h        REAL,
            status        TEXT    DEFAULT 'observed',
            notes         TEXT    DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS settings (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
    """)

    # seed default settings if empty
    existing = conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0]
    if existing == 0:
        conn.executemany(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            [
                ("camera_source", ""),
                ("min_confidence", "0.5"),
                ("retention_days", "90"),
            ],
        )

    # import JSON demo data if DB is empty and JSON exists
    if migrate_json and not conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0]:
        if os.path.exists(_JSON_PATH):
            _import_json(conn, _JSON_PATH)

    conn.commit()
    conn.close()


def _import_json(conn, json_path):
    """Import records from a JSON file into SQLite."""
    with open(json_path, "r", encoding="utf-8") as f:
        records = json.load(f)

    for r in records:
        bbox = r.get("bbox")
        conn.execute(
            """INSERT INTO observations
               (object_name, object_type, location_hint, camera_id, confidence,
                timestamp, image_path, bbox_x, bbox_y, bbox_w, bbox_h, status, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                r.get("object_name", ""),
                r.get("object_type", "unknown"),
                r.get("location_hint", ""),
                r.get("camera_id", "manual_cli"),
                r.get("confidence", 0.5),
                r.get("timestamp", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                r.get("image_path", ""),
                bbox["x"] if bbox else None,
                bbox["y"] if bbox else None,
                bbox["w"] if bbox else None,
                bbox["h"] if bbox else None,
                r.get("status", "observed"),
                r.get("notes", ""),
            ),
        )


# ---- observation CRUD ----

def get_observations(limit=20, offset=0):
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM observations ORDER BY id DESC LIMIT ? OFFSET ?",
        (limit, offset),
    ).fetchall()
    conn.close()
    return [_row_to_obs(r) for r in rows]


def search_observations(query, limit=50):
    conn = get_connection()
    rows = conn.execute(
        """SELECT * FROM observations
           WHERE LOWER(object_name) LIKE ?
           ORDER BY id DESC LIMIT ?""",
        (f"%{query.lower()}%", limit),
    ).fetchall()
    conn.close()
    return [_row_to_obs(r) for r in rows]


def get_observation_by_id(obs_id):
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM observations WHERE id = ?", (obs_id,)
    ).fetchone()
    conn.close()
    return _row_to_obs(row) if row else None


def add_observation(data: dict):
    conn = get_connection()
    bbox = data.get("bbox")
    conn.execute(
        """INSERT INTO observations
           (object_name, object_type, location_hint, camera_id, confidence,
            timestamp, image_path, bbox_x, bbox_y, bbox_w, bbox_h, status, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            data["object_name"],
            data.get("object_type", "unknown"),
            data.get("location_hint", ""),
            data.get("camera_id", "manual_cli"),
            data.get("confidence", 0.5),
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            data.get("image_path", ""),
            bbox["x"] if bbox else None,
            bbox["y"] if bbox else None,
            bbox["w"] if bbox else None,
            bbox["h"] if bbox else None,
            data.get("status", "observed"),
            data.get("notes", ""),
        ),
    )
    conn.commit()
    obs_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.close()
    return get_observation_by_id(obs_id)


# ---- settings ----

def get_settings():
    conn = get_connection()
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    conn.close()
    return {r["key"]: r["value"] for r in rows}


def update_settings(data: dict):
    conn = get_connection()
    for key, value in data.items():
        if value is not None:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (key, str(value)),
            )
    conn.commit()
    conn.close()
    return get_settings()


def get_stats():
    conn = get_connection()
    total = conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0]
    unique = conn.execute(
        "SELECT COUNT(DISTINCT LOWER(object_name)) FROM observations"
    ).fetchone()[0]
    latest = conn.execute(
        "SELECT object_name FROM observations ORDER BY id DESC LIMIT 1"
    ).fetchone()
    conn.close()
    return {
        "total": total,
        "unique_objects": unique,
        "latest_object": latest["object_name"] if latest else None,
    }
