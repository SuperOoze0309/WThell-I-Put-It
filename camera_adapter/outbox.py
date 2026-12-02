"""A bounded, durable local queue for capture uploads.

Each method opens its own SQLite connection. Transactions and expiring lease
tokens permit independent producer and consumer threads or processes. Images
and metadata remain in this private database until acknowledgement; failed
items remain until an operator explicitly retries them. SQLite file size may
exceed the logical payload budget, and deletion is not secure erasure.
"""
import json
import math
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .client import MAX_IMAGE_BYTES, MAX_OBSERVATION_BYTES, _image_matches, canonical_base_url
from .sources import Capture

_APPLICATION_ID = 0x57484F55  # "WHOU"
_SCHEMA_VERSION = 1
_KEY = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")
_FORMATS = {"image/jpeg", "image/png", "image/webp"}


class OutboxError(Exception):
    """A queue operation failed without exposing stored content or file paths."""


class OutboxFull(OutboxError):
    pass


class OutboxOversized(OutboxFull):
    """This capture cannot fit even in an empty queue."""


class OutboxConflict(OutboxError):
    pass


class OutboxBindingError(OutboxError):
    pass


class OutboxInvalidError(OutboxError):
    pass


@dataclass(frozen=True)
class OutboxItem:
    request_id: str
    observation: dict
    image: bytes
    content_type: str
    observed_at: str
    lease_token: str
    attempts: int


def _finite_number(value, *, minimum, maximum, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise OutboxInvalidError(f"Invalid {label}.")
    return float(value)


def _safe_error(value):
    if not isinstance(value, str):
        raise OutboxInvalidError("Error description must be text.")
    # Caller supplies a non-sensitive summary, never an HTTP response body.
    return " ".join(value.split())[:256]


class CaptureOutbox:
    def __init__(self, db_path, base_url, *, max_items=None, max_bytes=None):
        if ((max_items is not None and (type(max_items) is not int or not 1 <= max_items <= 1_000_000))
                or (max_bytes is not None and (type(max_bytes) is not int or not 1 <= max_bytes <= 2 ** 40))):
            raise OutboxInvalidError("Invalid queue capacity.")
        try:
            self.base_url = canonical_base_url(base_url)
            raw_path = os.fspath(db_path)
            if not isinstance(raw_path, str) or not raw_path or raw_path == ":memory:":
                raise ValueError
            self.db_path = os.path.abspath(os.path.expanduser(raw_path))
        except (ValueError, TypeError, OSError):
            raise OutboxInvalidError("Invalid local queue path or backend URL.") from None
        self.max_items = max_items
        self.max_bytes = max_bytes
        self._initialize()

    def _initialize(self):
        connection = None
        try:
            os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
            if os.path.islink(self.db_path):
                raise OutboxBindingError("The queue path must not be a symbolic link.")
            existing_nonempty = os.path.isfile(self.db_path) and os.path.getsize(self.db_path) > 0
            connection = sqlite3.connect(self.db_path, timeout=5, isolation_level=None)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA synchronous=FULL")
            connection.execute("BEGIN IMMEDIATE")
            app_id = connection.execute("PRAGMA application_id").fetchone()[0]
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if app_id == 0:
                foreign_objects = connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' LIMIT 1"
                ).fetchone()
                if existing_nonempty or foreign_objects or version != 0:
                    raise OutboxBindingError("The selected file is not a Where capture queue.")
                if self.max_items is None:
                    self.max_items = 1000
                if self.max_bytes is None:
                    self.max_bytes = 64 * 1024 * 1024
                connection.execute(f"PRAGMA application_id={_APPLICATION_ID}")
                connection.execute(f"PRAGMA user_version={_SCHEMA_VERSION}")
                connection.execute("""CREATE TABLE outbox_meta (
                    singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
                    base_url TEXT NOT NULL, max_items INTEGER NOT NULL, max_bytes INTEGER NOT NULL
                )""")
                connection.execute("""CREATE TABLE captures (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    request_id TEXT NOT NULL UNIQUE,
                    observation_json TEXT NOT NULL,
                    image BLOB NOT NULL,
                    content_type TEXT NOT NULL,
                    observed_at TEXT NOT NULL,
                    payload_bytes INTEGER NOT NULL,
                    state TEXT NOT NULL CHECK(state IN ('pending','leased','failed')),
                    attempts INTEGER NOT NULL DEFAULT 0,
                    next_attempt REAL NOT NULL,
                    lease_token TEXT,
                    lease_until REAL,
                    last_error TEXT NOT NULL DEFAULT ''
                )""")
                connection.execute("INSERT INTO outbox_meta VALUES (1, ?, ?, ?)",
                                   (self.base_url, self.max_items, self.max_bytes))
            elif app_id != _APPLICATION_ID or version != _SCHEMA_VERSION:
                raise OutboxBindingError("The selected file is not a compatible Where capture queue.")
            else:
                row = connection.execute("SELECT base_url, max_items, max_bytes FROM outbox_meta WHERE singleton = 1").fetchone()
                if (row is None or row["base_url"] != self.base_url
                        or (self.max_items is not None and row["max_items"] != self.max_items)
                        or (self.max_bytes is not None and row["max_bytes"] != self.max_bytes)):
                    raise OutboxBindingError("The queue belongs to a different backend or has different capacity settings.")
                self.max_items, self.max_bytes = row["max_items"], row["max_bytes"]
            connection.commit()
            # WAL is enabled only after identifying the file as our queue.
            # Simultaneous first opens can otherwise cause an immediate BUSY.
            deadline = time.monotonic() + 5
            while True:
                try:
                    connection.execute("PRAGMA journal_mode=WAL")
                    break
                except sqlite3.OperationalError as exc:
                    code = getattr(exc, "sqlite_errorcode", None)
                    if code is None or (code & 0xff) not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or time.monotonic() >= deadline:
                        raise
                    time.sleep(.05)
        except OutboxError:
            if connection is not None and connection.in_transaction:
                connection.rollback()
            raise
        except (sqlite3.Error, OSError):
            if connection is not None and connection.in_transaction:
                connection.rollback()
            raise OutboxError("Could not initialize the local capture queue.") from None
        finally:
            if connection is not None:
                connection.close()

    @contextmanager
    def _connection(self, *, write=False):
        connection = None
        try:
            if os.path.islink(self.db_path):
                raise OutboxBindingError("The queue path must not be a symbolic link.")
            # Do not silently create a new empty queue if the file disappears.
            connection = sqlite3.connect(Path(self.db_path).as_uri() + "?mode=rw", uri=True,
                                         timeout=5, isolation_level=None)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA synchronous=FULL")
            if (connection.execute("PRAGMA application_id").fetchone()[0] != _APPLICATION_ID
                    or connection.execute("PRAGMA user_version").fetchone()[0] != _SCHEMA_VERSION):
                raise OutboxBindingError("The selected file is not a compatible Where capture queue.")
            meta = connection.execute("SELECT base_url, max_items, max_bytes FROM outbox_meta WHERE singleton=1").fetchone()
            if meta is None or tuple(meta) != (self.base_url, self.max_items, self.max_bytes):
                raise OutboxBindingError("The queue belongs to a different backend or has different capacity settings.")
            if write:
                connection.execute("BEGIN IMMEDIATE")
            yield connection
            if write:
                connection.commit()
        except OutboxError:
            if connection is not None and connection.in_transaction:
                connection.rollback()
            raise
        except (sqlite3.Error, OSError):
            if connection is not None and connection.in_transaction:
                connection.rollback()
            raise OutboxError("Could not access the local capture queue.") from None
        finally:
            if connection is not None:
                connection.close()

    def enqueue(self, capture: Capture, observation: dict) -> bool:
        if (not isinstance(capture, Capture) or not isinstance(capture.request_id, str)
                or not _KEY.fullmatch(capture.request_id) or not isinstance(observation, dict)
                or not isinstance(capture.image, bytes) or not 0 < len(capture.image) <= MAX_IMAGE_BYTES
                or not isinstance(capture.content_type, str) or capture.content_type not in _FORMATS
                or not _image_matches(capture.image, capture.content_type)
                or not isinstance(capture.observed_at, str) or len(capture.observed_at) > 64
                or observation.get("observed_at") != capture.observed_at):
            raise OutboxInvalidError("Invalid capture or observation metadata.")
        try:
            value = datetime.fromisoformat(capture.observed_at)
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError
            metadata = json.dumps(observation, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
            raw = metadata.encode("utf-8")
            if json.loads(metadata) != observation:
                raise ValueError("Observation must round-trip as JSON")
        except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
            raise OutboxInvalidError("Invalid capture or observation metadata.") from None
        if len(raw) > MAX_OBSERVATION_BYTES:
            raise OutboxInvalidError("Observation exceeds the 64 KiB limit.")
        size = len(capture.image) + len(raw) + len(capture.request_id) + len(capture.content_type) + len(capture.observed_at.encode("utf-8"))
        if size > self.max_bytes:
            raise OutboxOversized("Capture exceeds queue capacity; it was not queued.")
        with self._connection(write=True) as conn:
            existing = conn.execute("SELECT observation_json, image, content_type, observed_at FROM captures WHERE request_id = ?", (capture.request_id,)).fetchone()
            if existing:
                if (existing["observation_json"] == metadata and existing["image"] == capture.image
                        and existing["content_type"] == capture.content_type and existing["observed_at"] == capture.observed_at):
                    return False
                raise OutboxConflict("This capture ID is already queued with different content.")
            used = conn.execute("SELECT COUNT(*), COALESCE(SUM(payload_bytes), 0) FROM captures").fetchone()
            if used[0] >= self.max_items or used[1] + size > self.max_bytes:
                raise OutboxFull("Capture queue is full; the new capture was not queued.")
            conn.execute("""INSERT INTO captures
                (request_id, observation_json, image, content_type, observed_at, payload_bytes, state, next_attempt)
                VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)""",
                (capture.request_id, metadata, capture.image, capture.content_type, capture.observed_at, size, time.time()))
            return True

    def claim_ready(self, lease_seconds=60) -> OutboxItem | None:
        duration = _finite_number(lease_seconds, minimum=.001, maximum=86400, label="lease duration")
        now = time.time()
        token = secrets.token_hex(24)
        with self._connection(write=True) as conn:
            row = conn.execute("""SELECT * FROM captures WHERE
                (state = 'pending' AND next_attempt <= ?) OR (state = 'leased' AND lease_until <= ?)
                ORDER BY seq LIMIT 1""", (now, now)).fetchone()
            if row is None:
                return None
            try:
                observation = json.loads(row["observation_json"])
                if not isinstance(observation, dict):
                    raise ValueError
            except (ValueError, TypeError):
                raise OutboxError("A capture in the queue is unreadable; it was preserved.") from None
            conn.execute("UPDATE captures SET state='leased', lease_token=?, lease_until=?, attempts=attempts+1 WHERE seq=?",
                         (token, now + duration, row["seq"]))
            return OutboxItem(row["request_id"], observation, row["image"],
                              row["content_type"], row["observed_at"], token, row["attempts"] + 1)

    def ack(self, request_id, lease_token) -> bool:
        with self._connection(write=True) as conn:
            # An expired token remains valid until another claimant atomically
            # replaces it. This permits a slow successful upload to finish.
            return conn.execute("DELETE FROM captures WHERE request_id=? AND state='leased' AND lease_token=?",
                                (request_id, lease_token)).rowcount == 1

    def mark_retry(self, request_id, lease_token, delay_seconds, error) -> bool:
        delay = _finite_number(delay_seconds, minimum=0, maximum=86400, label="retry delay")
        message = _safe_error(error)
        now = time.time()
        with self._connection(write=True) as conn:
            return conn.execute("""UPDATE captures SET state='pending', next_attempt=?, lease_token=NULL,
                lease_until=NULL, last_error=? WHERE request_id=? AND state='leased' AND lease_token=?""",
                (now + delay, message, request_id, lease_token)).rowcount == 1

    def mark_failed(self, request_id, lease_token, error) -> bool:
        message = _safe_error(error)
        with self._connection(write=True) as conn:
            return conn.execute("""UPDATE captures SET state='failed', lease_token=NULL, lease_until=NULL,
                last_error=? WHERE request_id=? AND state='leased' AND lease_token=?""",
                (message, request_id, lease_token)).rowcount == 1

    def retry_failed(self, request_id) -> bool:
        with self._connection(write=True) as conn:
            return conn.execute("UPDATE captures SET state='pending', next_attempt=? WHERE request_id=? AND state='failed'",
                                (time.time(), request_id)).rowcount == 1

    def retry_all_failed(self) -> int:
        with self._connection(write=True) as conn:
            return conn.execute("UPDATE captures SET state='pending', next_attempt=? WHERE state='failed'",
                                (time.time(),)).rowcount

    def failed_items(self, limit=100) -> list[dict]:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise OutboxInvalidError("Invalid failed-item limit.")
        with self._connection() as conn:
            rows = conn.execute("SELECT request_id, attempts, last_error FROM captures WHERE state='failed' ORDER BY seq LIMIT ?",
                                (limit,)).fetchall()
            return [dict(row) for row in rows]

    def counts(self) -> dict:
        with self._connection() as conn:
            rows = conn.execute("SELECT state, COUNT(*) AS n, COALESCE(SUM(payload_bytes), 0) AS bytes FROM captures GROUP BY state").fetchall()
            result = {"pending": 0, "leased": 0, "failed": 0, "total": 0, "bytes": 0,
                      "max_items": self.max_items, "max_bytes": self.max_bytes}
            for row in rows:
                result[row["state"]] = row["n"]
                result["total"] += row["n"]
                result["bytes"] += row["bytes"]
            return result

    def has_capacity(self) -> bool:
        status = self.counts()
        return status["total"] < self.max_items and status["bytes"] < self.max_bytes
