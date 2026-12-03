"""Stable fingerprints and conservative headers for create-request retries."""
import hashlib
import json
import re

from fastapi import HTTPException, Request


_KEY = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")


def request_key(request: Request):
    keys = request.headers.getlist("idempotency-key")
    if not keys:
        return None
    if len(keys) != 1 or not _KEY.fullmatch(keys[0]):
        raise HTTPException(status_code=400, detail="Invalid Idempotency-Key.")
    return keys[0]


def fingerprint(kind: str, data: dict, image: bytes | None = None, content_type: str | None = None):
    # Hash the validated, normalized fields, not their JSON encoding or the
    # multipart boundary. Distinct endpoints always have distinct fingerprints.
    def normalize(value):
        if isinstance(value, float) and value == 0:
            return 0.0
        if isinstance(value, dict):
            return {key: normalize(item) for key, item in value.items()}
        if isinstance(value, list):
            return [normalize(item) for item in value]
        return value
    # Adding an optional field must not invalidate keys persisted by previous
    # versions for in-flight requests that did not include movement metadata.
    if data.get("movement") is None:
        data = {key: value for key, value in data.items() if key != "movement"}
    canonical = {
        "kind": kind,
        "observation": normalize(data),
        "image_sha256": hashlib.sha256(image).hexdigest() if image is not None else None,
        "content_type": content_type,
    }
    serialized = json.dumps(canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()
