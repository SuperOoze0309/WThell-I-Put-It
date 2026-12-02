"""Basic browser-origin and host restrictions for the local API.

These checks are not authentication. A local process can forge HTTP headers.
Keep the service bound to loopback, and do not use it as a network service.
"""

import re

from starlette.responses import JSONResponse


_LOCAL_HOST = re.compile(r"(?:localhost|127\.0\.0\.1)(?::([0-9]{1,5}))?\Z", re.IGNORECASE)
_ALLOWED_ORIGINS = frozenset({
    "http://localhost:5173", "http://127.0.0.1:5173",
    "http://localhost:8000", "http://127.0.0.1:8000",
})


def _single_header(scope, name):
    values = [value for key, value in scope.get("headers", []) if key.lower() == name]
    return values[0] if len(values) == 1 else None


def _valid_host(raw):
    if raw is None:
        return False
    try:
        value = raw.decode("ascii")
    except UnicodeDecodeError:
        return False
    match = _LOCAL_HOST.fullmatch(value)
    if not match:
        return False
    port = match.group(1)
    return port is None or 1 <= int(port) <= 65535


def _request_origin(scope, host):
    scheme = scope.get("scheme", "http")
    authority = host.decode("ascii").lower()
    if scheme == "http":
        authority = authority.removesuffix(":80")
    elif scheme == "https":
        authority = authority.removesuffix(":443")
    return f"{scheme}://{authority}"


class LocalRequestGuard:
    """Reject non-local Host headers and browser Origins outside the local UI."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        host = _single_header(scope, b"host")
        if not _valid_host(host):
            await JSONResponse({"detail": "Invalid local Host"}, status_code=400)(scope, receive, send)
            return

        origins = [value for key, value in scope.get("headers", []) if key.lower() == b"origin"]
        if origins:
            try:
                origin = origins[0].decode("ascii") if len(origins) == 1 else ""
            except UnicodeDecodeError:
                origin = ""
            if origin != _request_origin(scope, host) and origin not in _ALLOWED_ORIGINS:
                await JSONResponse({"detail": "Origin is not allowed"}, status_code=403)(scope, receive, send)
                return

        await self.app(scope, receive, send)
