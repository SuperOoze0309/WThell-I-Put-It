"""Resolve local data paths once at startup without moving existing files."""

import os

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))


def resolve_data_dir(value: str | None) -> str:
    """Use the configured absolute directory, or the historical backend directory."""
    if value is None or not value.strip():
        return BACKEND_DIR
    expanded = os.path.expanduser(value)
    if not os.path.isabs(expanded):
        raise ValueError("WHERE_DATA_DIR must be an absolute path (or start with ~).")
    return os.path.normpath(expanded)


DATA_DIR = resolve_data_dir(os.environ.get("WHERE_DATA_DIR"))
DB_PATH = os.path.join(DATA_DIR, "memory.db")
SNAPSHOT_DIR = os.path.join(DATA_DIR, "storage", "snapshots")
