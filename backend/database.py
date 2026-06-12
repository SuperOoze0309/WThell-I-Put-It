"""SQLite database for object memory observations and settings."""

import json
import os
import sqlite3
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "memory.db")

# Path to the old JSON memory file for one-time migration
_JSON_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "examples", "sample_memory.json",
)


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    """Create tables and migrate legacy JSON data if needed."""
    conn = get_connection()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS observations (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            object        TEXT    NOT NULL,
            location      TEXT    NOT NULL,
            timestamp     TEXT    NOT NULL,
            confidence    REAL    NOT NULL,
            source        TEXT    DEFAULT 'manual_cli',
            note          TEXT    DEFAULT '',
            snapshot_path TEXT    DEFAULT '',
            bbox_x        REAL,
            bbox_y        REAL,
            bbox_w        REAL,
            bbox_h        REAL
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

    # migrate from legacy JSON file if DB is empty and JSON exists
    if not conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0]:
        if os.path.exists(_JSON_PATH):
            _migrate_json(conn, _JSON_PATH)

    conn.commit()
    conn.close()


def _migrate_json(conn, json_path):
    """Import records from the old JSON file into SQLite."""
    with open(json_path, "r", encoding="utf-8") as f:
        records = json.load(f)

    for r in records:
        conn.execute(
            """INSERT INTO observations (object, location, timestamp, confidence, source, note)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                r.get("object", ""),
                r.get("location", ""),
                r.get("timestamp", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                r.get("confidence", 0.5),
                r.get("source", "manual_cli"),
                r.get("note", ""),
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
    return [dict(r) for r in rows]


def search_observations(query, limit=50):
    conn = get_connection()
    rows = conn.execute(
        """SELECT * FROM observations
           WHERE LOWER(object) LIKE ?
           ORDER BY id DESC LIMIT ?""",
        (f"%{query.lower()}%", limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_observation_by_id(obs_id):
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM observations WHERE id = ?", (obs_id,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def add_observation(data: dict):
    conn = get_connection()
    conn.execute(
        """INSERT INTO observations (object, location, timestamp, confidence, source, note,
                                     snapshot_path, bbox_x, bbox_y, bbox_w, bbox_h)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            data["object"],
            data["location"],
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            data["confidence"],
            data.get("source", "manual_cli"),
            data.get("note", ""),
            data.get("snapshot_path", ""),
            data.get("bbox_x"),
            data.get("bbox_y"),
            data.get("bbox_w"),
            data.get("bbox_h"),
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
        "SELECT COUNT(DISTINCT LOWER(object)) FROM observations"
    ).fetchone()[0]
    latest = conn.execute(
        "SELECT object FROM observations ORDER BY id DESC LIMIT 1"
    ).fetchone()
    conn.close()
    return {
        "total": total,
        "unique_objects": unique,
        "latest_object": latest["object"] if latest else None,
    }
