"""Request id, timing and security headers for every request."""

from __future__ import annotations

import json
import logging
import re
import secrets
import sqlite3
import time
from collections.abc import Callable
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

from .services import appsync, logs

logger = logging.getLogger("nexnotes.api")


def _database_busy(exc: BaseException) -> bool:
    """SQLite's "database is locked" (or "busy"), however deep in the chain of causes."""
    seen: BaseException | None = exc
    while seen is not None:
        if isinstance(seen, sqlite3.OperationalError) and ("locked" in str(seen) or "busy" in str(seen)):
            return True
        # SQLAlchemy keeps the driver's error as ``orig`` (and as the cause, when it raised it itself).
        seen = getattr(seen, "orig", None) or seen.__cause__ or seen.__context__
    return False


#: Paths whose calls explain nothing but fill the log.
QUIET_PATHS = ("/api/health", "/api/logs")
SLOW_MS = 3000
#: What takes long by nature: backups grow with the notes and attachments, an upload with its file.
SLOW_EXPECTED = ("/api/backups", "/api/attachments")

#: The editor and the graph set inline styles, hence 'unsafe-inline' for styles only. Scripts stay strict.
#: ``blob:`` for images: a pasted picture is shown before it is uploaded.
CSP = (
    b"default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; font-src 'self' data:; "
    b"connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'"
)
SECURITY_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"content-security-policy", CSP),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"same-origin"),
    (b"x-frame-options", b"DENY"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
    # Nothing of nexnotes belongs in a search engine: not the app, not a shared note.
    (b"x-robots-tag", b"noindex, nofollow"),
)


#: The schemes a trusted proxy may hand on, per kind of connection. A WebSocket may arrive as http/https (nginx's
#: ``$scheme``) or as ws/wss (Traefik); either becomes ws/wss.
_SCHEMES = {
    "http": {"http": "http", "https": "https"},
    "websocket": {"http": "ws", "https": "wss", "ws": "ws", "wss": "wss"},
}


def forwarded_proto(headers: Any, kind: str = "http") -> str:
    """The scheme ``X-Forwarded-Proto`` names for this kind of connection (``http``/``https``, for a WebSocket
    ``ws``/``wss``), else an empty text. Of a list the RIGHTMOST value counts: it is the one the proxy nearest to the
    app appended, while the first can be sent by the visitor himself. With several header lines the last one counts.
    Case does not matter. Read only for a proxy in ``NEXNOTES_TRUSTED_PROXIES`` (``ForwardedProtoMiddleware``)."""
    said: str | None = None
    for name, value in headers:
        if name.lower() == b"x-forwarded-proto":
            said = value.decode("latin-1")
    if said is None:
        return ""
    return _SCHEMES.get(kind, {}).get(said.rsplit(",", 1)[-1].strip().lower(), "")


class ForwardedProtoMiddleware:
    """The scheme a TLS-ending proxy says it received the request with (``X-Forwarded-Proto``), believed only when the
    connection comes from a proxy named in ``NEXNOTES_TRUSTED_PROXIES``: the list the sign-in brake already trusts
    for ``X-Forwarded-For``. Nothing else of the proxy's headers is taken (not the host, not the port). Without that
    setting, or from any other sender, the scheme stays what the connection is (uvicorn starts with
    ``--no-proxy-headers``). It is what makes ``request.base_url`` and the card of the authentik button see
    ``https://`` behind a proxy, so that it stops warning about an address the sign-in does not use.

    Pure ASGI, so streaming responses and WebSockets are not buffered."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope["type"] in ("http", "websocket"):
            scheme = self._scheme(scope)
            if scheme:
                scope = {**scope, "scheme": scheme}
        await self.app(scope, receive, send)

    @staticmethod
    def _scheme(scope: dict) -> str:
        from .deps import is_trusted_proxy

        peer = scope.get("client")
        if not peer or not is_trusted_proxy(str(peer[0])):
            return ""
        return forwarded_proto(scope.get("headers", []), scope["type"])


class RequestContextMiddleware:
    """Pure ASGI, so streaming responses and WebSockets are not buffered."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        request_id = secrets.token_hex(3)
        scope.setdefault("state", {})["request_id"] = request_id
        token = logs.bind_request(request_id)
        acting = appsync.bind_request()
        start = time.perf_counter()
        status = 0
        path = scope.get("path", "?")

        async def send_wrapper(message: dict) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = message.setdefault("headers", [])
                headers.append((b"x-request-id", request_id.encode("ascii")))
                # A response that brings its own policy keeps it (a plugin's frame, M7); every other gets the app's.
                present = {name.lower() for name, _value in headers}
                headers.extend(header for header in SECURITY_HEADERS if header[0] not in present)
            await send(message)

        method = scope.get("method", "WS")
        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            duration = (time.perf_counter() - start) * 1000
            logger.exception("Unhandled error on %s %s after %dms", method, path, duration)
            raise
        else:
            if scope["type"] != "http":
                return
            duration = (time.perf_counter() - start) * 1000
            if status >= 500:
                logger.error("%s %s -> %s in %dms", method, path, status, duration)
            elif duration >= SLOW_MS and not path.startswith(QUIET_PATHS + SLOW_EXPECTED):
                logger.warning("Slow request: %s %s -> %s in %dms", method, path, status, duration)
            elif not path.startswith(QUIET_PATHS):
                logger.debug("%s %s -> %s in %dms", method, path, status, duration)
        finally:
            logs.unbind_request(token)
            appsync.unbind_request(acting)


#: Methods that change something. They must name their browser tab (see ``GuardMiddleware``).
CHANGING = frozenset({"POST", "PUT", "PATCH", "DELETE"})
CLIENT_HEADER = b"x-nexnotes-client"
CLIENT_PATTERN = re.compile(rb"^[A-Za-z0-9_-]{8,64}$")
#: The API for programs: a token in ``Authorization``, no tab.
API_PREFIX = "/api/v1/"
#: Prefixes of routes for programs: the API (NOTES-25) and the own app (NOTES-24), which signs in with a token in
#: ``Authorization`` and picks its token up without a cookie, so no other site can make a browser act there.
API_PREFIXES = (API_PREFIX, "/api/app/1/")
#: Routes programs call without a tab and, at first, without a token: MCP (it refuses every request with an
#: ``Origin`` itself, NOTES-20 EC-4) and a connector registering, trading its code and revoking its token (OAuth,
#: NOTES-20 AC-7, RFC 7009 since the module mcp).
#: The other nex apps trade, refresh and revoke the tokens of a connection the same way (module verbinden).
PROGRAM_PATHS = frozenset({"/api/mcp", "/api/oauth/register", "/api/oauth/token", "/api/oauth/revoke",
                           "/api/connect/token", "/api/connect/revoke", "/api/connect/retire"})
#: Largest body an ordinary request may carry.
MAX_BODY = 16 * 1024 * 1024
#: Where a larger body is expected, with its own limit checked while streaming. An upload's limit is the operator's
#: setting, checked by the route while the file arrives; this is only the ceiling above every setting.
#: Features with uploads add their paths here.
LARGE_BODIES: dict[str, int] = {
    "/api/backups/upload": 64 * 1024**3,
    # The same upload on the way of the shared module sicherung (Settings, Storage and backups).
    "/api/server/storage/backups/upload": 64 * 1024**3,
    # Attachments (NOTES-10): the operator may allow up to 100,000 MB per file.
    "/api/attachments": 100_000 * 1024**2 + 1024**2,
    # The vault (NOTES-16): an encrypted attachment or part of a lock, and a whole note saved encrypted as base64.
    "/api/vault/stage": 100_000 * 1024**2 + 1024**2,
    "/api/vault/attachments": 100_000 * 1024**2 + 1024**2,
    "/api/vault/save": 32 * 1024**2,
}
#: The same for paths with an id in them: an upload through the API for programs (NOTES-25 AC-21) has the operator's
#: limit per file, checked by the route; this is the ceiling.
LARGE_BODY_PATTERNS: tuple[tuple[re.Pattern[str], int], ...] = (
    (re.compile(r"^/api/v1/notes/[^/]{1,36}/attachments$"), 100_000 * 1024**2 + 1024**2),
)


def body_limit(path: str) -> int:
    """The largest body a request to ``path`` may carry."""
    if path in LARGE_BODIES:
        return LARGE_BODIES[path]
    for pattern, limit in LARGE_BODY_PATTERNS:
        if pattern.match(path):
            return limit
    return MAX_BODY


class BodyTooLarge(Exception):
    pass


def _refuse(status: int, code: str, text: str, **values: Any) -> tuple[dict, dict]:
    body = json.dumps({"detail": {"code": code, "message": text, **values}}).encode()
    start = {
        "type": "http.response.start",
        "status": status,
        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
    }
    return start, {"type": "http.response.body", "body": body}


class GuardMiddleware:
    """Two walls in front of every route, including routes still to come.

    * **A change must name its tab** in ``X-Nexnotes-Client``. A page on another site can make a browser
      send a form, but not a request with a header of its own (that needs CORS, which nexnotes does not allow): so
      the header is the wall against cross-site requests too.
    * **A body has a size limit** before anything reads it: the declared length is checked first, and a body sent
      without one is counted while it arrives.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope["type"] != "http" or not scope.get("path", "").startswith("/api/"):
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        # Programs and paired devices bring a token in ``Authorization`` instead: no other site can make a browser send
        # that header either.
        bearer = headers.get(b"authorization", b"")[:7].lower() == b"bearer "
        exempt = scope["path"].startswith(API_PREFIXES) or bearer or scope["path"] in PROGRAM_PATHS
        if scope.get("method") in CHANGING and not exempt and not CLIENT_PATTERN.match(headers.get(CLIENT_HEADER, b"")):
            for message in _refuse(400, "client_required", "Changes need the header X-Nexnotes-Client."):
                await send(message)
            return
        limit = body_limit(scope["path"])
        # The page says the limit in its sentence ("larger than allowed ({{max_mb}} MB)"), as the upload routes do.
        size = {"max_mb": max(1, limit // (1024 * 1024))}
        declared = headers.get(b"content-length")
        if declared is not None and (not declared.isdigit() or int(declared) > limit):
            for message in _refuse(413, "too_large", "The request is too large.", **size):
                await send(message)
            return
        received = 0
        overflow = False

        async def counting_receive() -> dict:
            nonlocal received, overflow
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    overflow = True
                    raise BodyTooLarge
            return message

        started = False

        async def tracking_send(message: dict) -> None:
            nonlocal started
            # The framework turns the aborted read into an answer of its own (400); the caller gets the true one.
            if overflow:
                if message["type"] == "http.response.start" and not started:
                    started = True
                    for refusal in _refuse(413, "too_large", "The request is too large.", **size):
                        await send(refusal)
                return
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counting_receive, tracking_send)
        except BodyTooLarge:
            if not started:
                for message in _refuse(413, "too_large", "The request is too large.", **size):
                    await send(message)


async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    from .services.storage import disk_full

    request_id = getattr(request.state, "request_id", None) or "-"
    if disk_full(exc):
        # Nothing was written (the transaction rolled back); what was there stays as it was.
        logger.error("The data folder is full: %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=507,
            content={"detail": {"code": "storage_full",
                                "message": "The data folder is full. Nothing was saved; free some space.",
                                "request_id": request_id}},
            headers={"X-Request-Id": request_id},
        )
    if _database_busy(exc):
        # The database stayed busy past the wait (SQLite's busy timeout): a moment later it works. The browser gets
        # something to say and to retry instead of "went wrong".
        return JSONResponse(
            status_code=503,
            content={"detail": {"code": "busy", "message": "nexnotes is busy. Try again in a moment.",
                                "request_id": request_id}},
            headers={"X-Request-Id": request_id, "Retry-After": "2"},
        )
    return JSONResponse(
        status_code=500,
        content={
            "detail": {
                "code": "internal_error",
                "message": f"Something went wrong on the server. Request id: {request_id}",
                "request_id": request_id,
            }
        },
        headers={"X-Request-Id": request_id},
    )


class SymbolNamesMiddleware:
    """1.5.0: the published iPhone app speaks the symbols' short names of before 1.5.0 (``services/symbols.py``). For a
    call to ``/api/app/1`` without ``X-Nex-Symbols: lucide`` the names it sends are translated where the bodies are read
    (``symbols.from_app``, by ``speaks_old``) and every ``icon`` of a JSON answer is translated back here. Answers about
    nextasks keep nextasks' own names. Pure ASGI; only those answers are buffered."""

    PREFIX = "/api/app/1/"

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        from .services import symbols

        path = scope.get("path", "")
        if scope["type"] not in ("http", "websocket") or not path.startswith(self.PREFIX):
            await self.app(scope, receive, send)
            return
        lucide = any(name.lower() == symbols.HEADER.encode() and value.strip().lower() == symbols.LUCIDE.encode()
                     for name, value in scope.get("headers", []))
        if lucide:
            await self.app(scope, receive, send)
            return
        token = symbols.speaks_old.set(True)
        try:
            if scope["type"] != "http" or "/nextasks" in path:
                await self.app(scope, receive, send)
                return
            await self.app(scope, receive, self._old_names(send))
        finally:
            symbols.speaks_old.reset(token)

    @staticmethod
    def _old_names(send: Callable) -> Callable:
        from .services import symbols

        start: dict | None = None
        chunks: list[bytes] = []

        async def translating_send(message: dict) -> None:
            nonlocal start
            if message["type"] == "http.response.start":
                kind = next((value for name, value in message.get("headers", []) if name.lower() == b"content-type"),
                            b"")
                if not kind.startswith(b"application/json"):
                    # Files, pictures, streams: passed on as they come.
                    await send(message)
                    return
                start = message
                return
            if start is None or message["type"] != "http.response.body":
                await send(message)
                return
            chunks.append(message.get("body", b""))
            if message.get("more_body", False):
                return
            body = b"".join(chunks)
            try:
                body = json.dumps(symbols.old_names_out(json.loads(body)), ensure_ascii=False,
                                  separators=(",", ":")).encode("utf-8") if body else body
            except ValueError:
                pass
            headers = [(name, value) for name, value in start.get("headers", []) if name.lower() != b"content-length"]
            headers.append((b"content-length", str(len(body)).encode("ascii")))
            await send({**start, "headers": headers})
            await send({"type": "http.response.body", "body": body, "more_body": False})

        return translating_send
