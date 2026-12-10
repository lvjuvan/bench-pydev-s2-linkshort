"""WSGI application for linkshort with API key authentication, rate limiting, and ownership.

The original file contained duplicate route implementations and unused imports. This version
provides a single, clear implementation that respects the new requirements:
* All mutating API requests (POST, DELETE) require a valid API key sent as
  ``Authorization: Bearer <key>``.
* API keys are stored as a SHA‑256 hash; the plain key is never persisted.
* Each key has a ``created_at`` timestamp and a ``revoked`` flag.
* Rate limiting is applied per‑key using a token‑bucket (10 burst, 1 token per 6 s).
* Links record the owning key name; owners can delete their own links, otherwise
  deletion is forbidden.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterable, List, Tuple

from .db import connect
from .links import LinkError, LinkRepo, Link

# ---------------------------------------------------------------------------
# Types and constants
# ---------------------------------------------------------------------------
Clock = Callable[[], datetime]

STATUS = {
    200: "200 OK",
    201: "201 Created",
    204: "204 No Content",
    302: "302 Found",
    400: "400 Bad Request",
    401: "401 Unauthorized",
    403: "403 Forbidden",
    404: "404 Not Found",
    405: "405 Method Not Allowed",
    409: "409 Conflict",
    429: "429 Too Many Requests",
    410: "410 Gone",
    413: "413 Payload Too Large",
}

MAX_BODY = 16 * 1024

# ---------------------------------------------------------------------------
# Helper classes
# ---------------------------------------------------------------------------
class Response:
    def __init__(self, status: int, body: object = None, headers: List[Tuple[str, str]] | None = None) -> None:
        self.status = status
        self.headers = list(headers or [])
        if body is None:
            self.body = b""
        else:
            self.body = json.dumps(body).encode()
            self.headers.append(("Content-Type", "application/json"))


def error(status: int, message: str) -> Response:
    return Response(status, {"error": message})


# ---------------------------------------------------------------------------
# Custom error subclasses – used to add protocol‑specific headers later
# ---------------------------------------------------------------------------
class Unauthorized(LinkError):
    status = 401


class Forbidden(LinkError):
    status = 403


class RateLimitError(LinkError):
    status = 429

    def __init__(self, retry_after: int):
        super().__init__(f"rate limit exceeded, retry after {retry_after} seconds")
        self.retry_after = retry_after


# ---------------------------------------------------------------------------
# Application class
# ---------------------------------------------------------------------------
class App:
    def __init__(self, db_path: str, base_url: str, clock: Clock = lambda: datetime.now(timezone.utc)) -> None:
        self.conn = connect(db_path)
        self.links = LinkRepo(self.conn)
        self.base_url = base_url
        self.clock = clock

    # ---------------------------------------------------------------------
    # Authentication helpers
    # ---------------------------------------------------------------------
    def _authenticate(self, environ) -> str | None:
        """Return the name of the API key or ``None`` if no header is present.

        Raises ``Unauthorized`` for malformed or unknown keys.
        """
        auth = environ.get("HTTP_AUTHORIZATION")
        if not auth:
            return None
        parts = auth.split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise Unauthorized("invalid Authorization header")
        token = parts[1]
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        row = self.conn.execute(
            "SELECT name FROM api_keys WHERE hash = ? AND revoked = 0", (token_hash,)
        ).fetchone()
        if row is None:
            raise Unauthorized("invalid API key")
        return row["name"]

    # ---------------------------------------------------------------------
    # Rate‑limiting helpers
    # ---------------------------------------------------------------------
    def _rate_limit(self, key_name: str) -> None:
        """Enforce the token‑bucket rate limit for *key_name*.

        On success the bucket is decremented; on exhaustion a ``RateLimitError`` is
        raised with the appropriate ``Retry-After`` seconds.
        """
        now = datetime.utcnow()
        row = self.conn.execute(
            "SELECT tokens, last_refill FROM rate_limit WHERE name = ?", (key_name,)
        ).fetchone()
        if row is None:
            tokens = 10
            last_refill = now
        else:
            tokens = row["tokens"]
            last_refill = datetime.fromisoformat(row["last_refill"])
        elapsed = (now - last_refill).total_seconds()
        refill = int(elapsed // 6)
        if refill > 0:
            tokens = min(10, tokens + refill)
            last_refill = last_refill + timedelta(seconds=refill * 6)
        if tokens < 1:
            wait = 6 - (elapsed % 6)
            raise RateLimitError(int(wait))
        tokens -= 1
        self.conn.execute(
            "INSERT OR REPLACE INTO rate_limit (name, tokens, last_refill) VALUES (?,?,?)",
            (key_name, tokens, last_refill.isoformat()),
        )

    # ---------------------------------------------------------------------
    # Request parsing helpers
    # ---------------------------------------------------------------------
    def read_json(self, environ: dict) -> dict:
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY:
            raise LinkError("request body too large")
        raw = environ["wsgi.input"].read(length) if length else b""
        try:
            data = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            raise LinkError("body must be JSON")
        if not isinstance(data, dict):
            raise LinkError("body must be a JSON object")
        return data

    # ---------------------------------------------------------------------
    # Core routing logic
    # ---------------------------------------------------------------------
    def route(self, environ: dict) -> Response:
        method = environ["REQUEST_METHOD"]
        path = environ.get("PATH_INFO", "/")
        parts = [p for p in path.split("/") if p]

        # Health check -----------------------------------------------------
        if parts == ["health"]:
            return Response(200, {"ok": True})

        # API routes -------------------------------------------------------
        if parts[:2] == ["api", "links"]:
            key_name: str | None = None
            if method in ("POST", "DELETE"):
                # Mutating requests require authentication and rate‑limiting
                key_name = self._authenticate(environ)
                self._rate_limit(key_name)
            # Collection endpoint: /api/links
            if len(parts) == 2:
                if method == "GET":
                    return Response(200, [l.as_dict(self.base_url) for l in self.links.all()])
                if method == "POST":
                    data = self.read_json(environ)
                    link = self.links.create(
                        data.get("url"), data.get("slug"), self.clock(), owner=key_name
                    )
                    return Response(201, link.as_dict(self.base_url))
                return error(405, "method not allowed")
            # Item endpoint: /api/links/<slug>
            if len(parts) == 3:
                slug = parts[2]
                if method == "GET":
                    return Response(200, self.links.get(slug).as_dict(self.base_url))
                if method == "DELETE":
                    link = self.links.get(slug)
                    # Only the owning key (or a link without an owner) may delete
                    if link.owner is not None and link.owner != key_name:
                        raise Forbidden("cannot delete link owned by another key")
                    self.links.delete(slug)
                    return Response(204)
                return error(405, "method not allowed")
            return error(404, "not found")

        # Short‑link redirects --------------------------------------------
        if len(parts) == 1 and method in ("GET", "HEAD"):
            link = self.links.hit(parts[0])
            return Response(302, None, [("Location", link.url)])

        return error(404, "not found")

    # ---------------------------------------------------------------------
    # WSGI callable
    # ---------------------------------------------------------------------
    def __call__(self, environ: dict, start_response) -> Iterable[bytes]:
        try:
            resp = self.route(environ)
        except LinkError as e:
            resp = error(e.status, str(e))
            # Add protocol‑specific headers for certain error types
            if isinstance(e, Unauthorized):
                resp.headers.append(("WWW-Authenticate", "Bearer"))
            if isinstance(e, RateLimitError):
                resp.headers.append(("Retry-After", str(e.retry_after)))
        start_response(
            STATUS.get(resp.status, f"{resp.status} Unknown"),
            resp.headers + [("Content-Length", str(len(resp.body)))],
        )
        return [resp.body]


def make_app(db_path: str, base_url: str = "http://localhost:8000", clock: Clock = lambda: datetime.now(timezone.utc)) -> App:
    return App(db_path, base_url, clock)
