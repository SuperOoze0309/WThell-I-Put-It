"""Send one local camera capture with an idempotent, bounded retry policy.

The HTTP target is pinned to IPv4 loopback; proxies and redirects are disabled.
No camera, service, or model is started by this module.
"""
import http.client
import json
import math
import re
import secrets
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_OBSERVATION_BYTES = 64 * 1024
MAX_RESPONSE_BYTES = 64 * 1024
_KEY = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")
_FORMATS = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


class UploadError(Exception):
    """An upload did not finish; request_id can be used to retry safely."""
    def __init__(self, message, *, request_id=None, status_code=None, retryable=False):
        super().__init__(message)
        self.request_id = request_id
        self.status_code = status_code
        self.retryable = retryable


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def canonical_base_url(base_url):
    """Validate the local destination and canonicalize its loopback alias."""
    try:
        parsed = urlsplit(base_url)
        port = parsed.port
        valid = (parsed.scheme.lower() == "http" and parsed.hostname in ("localhost", "127.0.0.1")
                 and port is not None and 1 <= port <= 65535 and parsed.username is None
                 and parsed.password is None and parsed.path in ("", "/")
                 and not parsed.query and not parsed.fragment)
    except (TypeError, ValueError, AttributeError):
        valid = False
    if not valid:
        raise ValueError("Use a local HTTP URL with an explicit port, such as http://127.0.0.1:8000.")
    # Resolve neither hostname nor proxy: even a modified hosts file cannot
    # redirect a camera image to a non-loopback destination.
    return f"http://127.0.0.1:{port}"


def _image_matches(image, content_type):
    if content_type == "image/jpeg":
        return image.startswith(b"\xff\xd8\xff")
    if content_type == "image/png":
        return image.startswith(b"\x89PNG\r\n\x1a\n")
    return len(image) >= 12 and image[:4] == b"RIFF" and image[8:12] == b"WEBP"


def _multipart(observation, image, content_type):
    try:
        raw = json.dumps(observation, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError):
        raise ValueError("Observation must be valid JSON data.") from None
    if len(raw) > MAX_OBSERVATION_BYTES:
        raise ValueError("Observation data exceeds the 64 KiB limit.")
    boundary = "where-" + secrets.token_hex(24)
    head = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"observation\"\r\n"
            "Content-Type: text/plain; charset=utf-8\r\n\r\n").encode("ascii")
    middle = (f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"snapshot\"; "
              f"filename=\"capture.{_FORMATS[content_type]}\"\r\nContent-Type: {content_type}\r\n\r\n").encode("ascii")
    tail = f"\r\n--{boundary}--\r\n".encode("ascii")
    # Freeze this exact representation once; every attempt sends identical bytes.
    return boundary, b"".join((head, raw, middle, image, tail))


def _read_result(response):
    declared = response.headers.get("Content-Length")
    if declared is not None:
        try:
            length = int(declared)
        except ValueError:
            raise ValueError("Invalid response length") from None
        if length < 0 or length > MAX_RESPONSE_BYTES:
            raise ValueError("Invalid response length")
    else:
        length = None
    raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES or (length is not None and len(raw) != length):
        raise ValueError("Incomplete or oversized response")
    def reject_constant(_):
        raise ValueError("Invalid JSON number")
    result = json.loads(raw, parse_constant=reject_constant)
    # A replay returns the current record, whose photo may have been removed.
    if (not isinstance(result, dict) or type(result.get("id")) is not int or result["id"] <= 0
            or not isinstance(result.get("object_name"), str) or not result["object_name"].strip()
            or not isinstance(result.get("image_path"), str)
            or len(result["image_path"]) > 255 or result["image_path"] in (".", "..")
            or any(char in result["image_path"] for char in "/\\:\x00")):
        raise ValueError("Invalid observation response")
    return result


def save_capture(base_url: str, observation: dict, image: bytes, content_type: str, request_id: str,
                 *, attempts=4, timeout=10, retry_delay=0.5, on_retry=None) -> dict:
    """Submit a snapshot; retry transient failures with the same key and body.

    on_retry(failed_attempt, max_attempts, delay_seconds) is called immediately
    before each retry. A timeout or interrupted response may have committed;
    callers must reuse this same request_id and unchanged content to retry.
    """
    safe_key = request_id if isinstance(request_id, str) and _KEY.fullmatch(request_id) else None
    if safe_key is None:
        raise UploadError("Request ID must be 1–128 ASCII letters, digits, or _ . : -.")
    try:
        url = canonical_base_url(base_url) + "/api/observations/with-snapshot"
        if not isinstance(observation, dict):
            raise ValueError("Observation must be a JSON object.")
        if not isinstance(image, bytes) or not 0 < len(image) <= MAX_IMAGE_BYTES:
            raise ValueError("Image must be non-empty bytes of at most 8 MiB.")
        if not isinstance(content_type, str) or content_type not in _FORMATS or not _image_matches(image, content_type):
            raise ValueError("Image must match JPEG, PNG, or WebP content type.")
        if type(attempts) is not int or not 1 <= attempts <= 8:
            raise ValueError("Attempts must be an integer from 1 to 8.")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or not 0 < timeout <= 120:
            raise ValueError("Timeout must be greater than 0 and at most 120 seconds.")
        if isinstance(retry_delay, bool) or not isinstance(retry_delay, (int, float)) or not math.isfinite(retry_delay) or not 0 <= retry_delay <= 8:
            raise ValueError("Retry delay must be between 0 and 8 seconds.")
        if on_retry is not None and not callable(on_retry):
            raise ValueError("Retry callback must be callable.")
        boundary, body = _multipart(observation, image, content_type)
    except ValueError as exc:
        raise UploadError(str(exc), request_id=safe_key) from None

    opener = build_opener(ProxyHandler({}), _NoRedirect())
    last = None
    for attempt in range(1, attempts + 1):
        request = Request(url, data=body, method="POST", headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Accept": "application/json",
            "Idempotency-Key": safe_key,
        })
        try:
            with opener.open(request, timeout=timeout) as response:
                if response.status != 201:
                    raise ValueError("Unexpected response status")
                return _read_result(response)
        except HTTPError as exc:
            code = exc.code
            exc.close()
            is_retryable = code in (408, 429) or 500 <= code <= 599
            last = UploadError(f"Local service returned HTTP {code}.", request_id=safe_key,
                               status_code=code, retryable=is_retryable)
        except (URLError, OSError, socket.timeout, http.client.HTTPException, ValueError, UnicodeError, RecursionError):
            last = UploadError("Could not confirm the local service response.", request_id=safe_key, retryable=True)
        if not last.retryable or attempt == attempts:
            raise last from None
        delay = min(8.0, retry_delay * (2 ** (attempt - 1)))
        if on_retry is not None:
            try:
                on_retry(attempt, attempts, delay)
            except Exception:
                raise UploadError("Retry callback failed; the request outcome may be unknown.", request_id=safe_key, retryable=True) from None
        time.sleep(delay)
    raise last
