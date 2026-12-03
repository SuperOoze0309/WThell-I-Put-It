"""SQLite database for object memory observations and settings."""

import json
import os
import sqlite3
import time
from datetime import datetime

from runtime_paths import DB_PATH

# Path to JSON demo data for import
_JSON_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "examples", "sample_memory.json",
)


def get_connection():
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.row_factory = sqlite3.Row
        # Switching a pre-existing DB to WAL can report SQLITE_BUSY immediately
        # while another process is doing the same; SQLite's busy timeout alone
        # does not always cover this pragma.
        deadline = time.monotonic() + 5
        while True:
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                return conn
            except sqlite3.OperationalError as exc:
                code = getattr(exc, "sqlite_errorcode", None)
                if code is None or (code & 0xff) not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or time.monotonic() >= deadline:
                    raise
                time.sleep(.05)
    except BaseException:
        conn.close()
        raise


def _row_to_obs(row):
    """Convert a sqlite3.Row to a dict with nested bbox."""
    d = dict(row)
    movement_json = d.pop("movement_json", None)
    d["movement"] = json.loads(movement_json) if movement_json is not None else None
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

def init_db(migrate_json=False):
    """Create tables and optionally import demo data."""
    conn = get_connection()
    try:
        _init_db_schema(conn)
    finally:
        conn.close()
    if migrate_json:
        return import_demo_data()


def _init_db_schema(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS observations (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            object_name   TEXT    NOT NULL,
            object_type   TEXT    DEFAULT 'unknown',
            location_hint TEXT    DEFAULT '',
            camera_id     TEXT    DEFAULT 'manual_cli',
            confidence    REAL    NOT NULL,
            timestamp     TEXT    NOT NULL,
            observed_at   TEXT,
            movement_json TEXT,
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

        CREATE TABLE IF NOT EXISTS metadata (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        -- No foreign key: keep tombstones after an observation is deleted.
        CREATE TABLE IF NOT EXISTS idempotency_keys (
            key TEXT PRIMARY KEY,
            fingerprint TEXT NOT NULL,
            observation_id INTEGER NOT NULL
        );

        CREATE INDEX IF NOT EXISTS observations_timeline_idx
            ON observations (timestamp DESC, id DESC);
    """)

    # Serialize schema inspection and ALTER across simultaneous app startups.
    # Existing timestamps and rows are deliberately not backfilled.
    conn.execute("BEGIN IMMEDIATE")
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(observations)")}
    if "observed_at" not in columns:
        conn.execute("ALTER TABLE observations ADD COLUMN observed_at TEXT")
    if "movement_json" not in columns:
        conn.execute("ALTER TABLE observations ADD COLUMN movement_json TEXT")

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

    conn.commit()


def import_demo_data():
    """Explicitly import demo records once, and only into an empty database."""
    conn = get_connection()
    try:
        with conn:
            if conn.execute("SELECT 1 FROM metadata WHERE key = 'demo_imported'").fetchone():
                raise ValueError("Demo data has already been imported into this database.")
            if conn.execute("SELECT 1 FROM observations LIMIT 1").fetchone():
                raise ValueError("Demo data can only be imported into an empty database.")
            count = _import_json(conn, _JSON_PATH)
            conn.execute("INSERT INTO metadata (key, value) VALUES ('demo_imported', '1')")
        return count
    finally:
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
    return len(records)


# ---- observation CRUD ----

def get_observations(limit=20, offset=0):
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM observations ORDER BY timestamp DESC, id DESC LIMIT ? OFFSET ?",
        (limit, offset),
    ).fetchall()
    conn.close()
    return [_row_to_obs(r) for r in rows]


def search_observations(query, limit=50, offset=0):
    conn = get_connection()
    try:
        # Filter before applying the offset: offset counts matches, not rows scanned.
        # Python's Unicode case folding also treats SQL wildcard characters literally.
        rows = conn.execute(
            "SELECT * FROM observations ORDER BY timestamp DESC, id DESC"
        )
        needle = query.casefold()
        matches = []
        skipped = 0
        for row in rows:
            if needle not in row["object_name"].casefold():
                continue
            if skipped < offset:
                skipped += 1
                continue
            matches.append(_row_to_obs(row))
            if len(matches) >= limit:
                break
        return matches
    finally:
        conn.close()


def get_observation_by_id(obs_id):
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM observations WHERE id = ?", (obs_id,)
    ).fetchone()
    conn.close()
    return _row_to_obs(row) if row else None


class IdempotencyConflict(Exception):
    pass


class IdempotencyGone(Exception):
    pass


def _find_idempotent(conn, key, fingerprint):
    entry = conn.execute("SELECT fingerprint, observation_id FROM idempotency_keys WHERE key = ?", (key,)).fetchone()
    if entry is None:
        return None
    if entry["fingerprint"] != fingerprint:
        raise IdempotencyConflict()
    row = conn.execute("SELECT * FROM observations WHERE id = ?", (entry["observation_id"],)).fetchone()
    if row is None:
        raise IdempotencyGone()
    return _row_to_obs(row)


def find_idempotent(key, fingerprint):
    """Look up an existing key without writing; the write transaction rechecks."""
    conn = get_connection()
    try:
        return _find_idempotent(conn, key, fingerprint)
    finally:
        conn.close()


def add_observation(data: dict, *, idempotency_key=None, fingerprint=None):
    conn = get_connection()
    committed = False
    try:
        if idempotency_key is not None:
            if not fingerprint:
                raise ValueError("A fingerprint is required for an idempotency key")
            # Serializes key lookup + row creation across processes, preventing
            # two callers from both passing the check for the same key.
            conn.execute("BEGIN IMMEDIATE")
            existing = _find_idempotent(conn, idempotency_key, fingerprint)
            if existing is not None:
                conn.commit()
                committed = True
                return existing
        bbox = data.get("bbox")
        cursor = conn.execute(
            """INSERT INTO observations
               (object_name, object_type, location_hint, camera_id, confidence,
                timestamp, image_path, bbox_x, bbox_y, bbox_w, bbox_h, status, notes, observed_at, movement_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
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
                data.get("observed_at"),
                json.dumps(data["movement"], ensure_ascii=False, allow_nan=False, separators=(",", ":")) if data.get("movement") is not None else None,
            ),
        )
        # Read and convert on the same connection while the insertion is still
        # uncommitted. A separate read after commit could fail even though the
        # record is durable, leading callers to wrongly remove its snapshot.
        row = conn.execute("SELECT * FROM observations WHERE id = ?", (cursor.lastrowid,)).fetchone()
        result = _row_to_obs(row)
        if idempotency_key is not None:
            conn.execute("INSERT INTO idempotency_keys (key, fingerprint, observation_id) VALUES (?, ?, ?)",
                         (idempotency_key, fingerprint, cursor.lastrowid))
        conn.commit()
        committed = True
        return result
    finally:
        try:
            conn.close()
        except sqlite3.Error:
            if not committed:
                raise


def delete_observation(obs_id):
    conn = get_connection()
    try:
        with conn:
            cursor = conn.execute("DELETE FROM observations WHERE id = ?", (obs_id,))
            return cursor.rowcount > 0
    finally:
        conn.close()


def set_snapshot(obs_id, filename):
    """Atomically replace a snapshot reference; return old and updated records."""
    conn = get_connection()
    try:
        with conn:
            old = conn.execute("SELECT * FROM observations WHERE id = ?", (obs_id,)).fetchone()
            if old is None:
                return None, None
            conn.execute(
                "UPDATE observations SET image_path = ?, bbox_x = NULL, bbox_y = NULL, bbox_w = NULL, bbox_h = NULL WHERE id = ?",
                (filename, obs_id),
            )
            updated = conn.execute("SELECT * FROM observations WHERE id = ?", (obs_id,)).fetchone()
        return _row_to_obs(old), _row_to_obs(updated)
    finally:
        conn.close()


def snapshot_referenced(filename):
    conn = get_connection()
    try:
        return conn.execute("SELECT 1 FROM observations WHERE image_path = ? LIMIT 1", (filename,)).fetchone() is not None
    finally:
        conn.close()


def update_observation(obs_id, data):
    fields = {key: data[key] for key in ("object_name", "location_hint", "notes", "confidence", "observed_at") if key in data}
    conn = get_connection()
    try:
        with conn:
            if fields:
                columns = ", ".join(f"{key} = ?" for key in fields)
                conn.execute(f"UPDATE observations SET {columns} WHERE id = ?", (*fields.values(), obs_id))
            row = conn.execute("SELECT * FROM observations WHERE id = ?", (obs_id,)).fetchone()
        return _row_to_obs(row) if row else None
    finally:
        conn.close()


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
    unique = len({row[0].casefold() for row in conn.execute("SELECT object_name FROM observations")})
    latest = conn.execute(
        "SELECT object_name FROM observations ORDER BY timestamp DESC, id DESC LIMIT 1"
    ).fetchone()
    conn.close()
    return {
        "total": total,
        "unique_objects": unique,
        "latest_object": latest["object_name"] if latest else None,
    }
