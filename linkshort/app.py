"""The WSGI application."""

from __future__ import annotations

import json
import hashlib
from datetime import datetime, timezone
from typing import Callable, Iterable

from .db import connect
from .links import LinkError, LinkRepo

Clock = Callable[[], datetime]
STATUS = {200: "200 OK", 201: "201 Created", 204: "204 No Content", 302: "302 Found",
          400: "400 Bad Request", 404: "404 Not Found", 405: "405 Method Not Allowed",
          409: "409 Conflict", 410: "410 Gone", 413: "413 Payload Too Large"}
MAX_BODY = 16 * 1024


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Response:
    def __init__(self, status: int, body: object = None, headers: list | None = None) -> None:
        self.status = status
        self.headers = list(headers or [])
        if body is None:
            self.body = b""
        else:
            self.body = json.dumps(body).encode()
            self.headers.append(("Content-Type", "application/json"))


def error(status: int, message: str) -> Response:
    return Response(status, {"error": message})


class App:
    def __init__(self, db_path: str, base_url: str, clock: Clock = utcnow) -> None:
        self.conn = connect(db_path)
        self.links = LinkRepo(self.conn)
        self.base_url = base_url
        self.clock = clock
        self._rate_limit_cache = {}

    def _get_key(self, environ: dict) -> tuple[str | None, bool]:
        auth = environ.get('HTTP_AUTHORIZATION')
        if not auth or not auth.startswith('Bearer '):
            return None, False
        token = auth.split(' ', 1)[1]
        h = hashlib.sha256(token.encode()).hexdigest()
        row = self.conn.execute('SELECT name, revoked FROM keys WHERE hash = ?', (h,)).fetchone()
        if row is None:
            return None, False
        if row['revoked']:
            return None, False
        return row['name'], True

    def _check_rate_limit(self, key_name: str) -> Response | None:
        now = int(self.clock().timestamp())
        row = self.conn.execute('SELECT tokens, last_refill FROM keys WHERE name = ?', (key_name,)).fetchone()
        if row is None:
            return None
        tokens, last = row['tokens'], row['last_refill']
        elapsed = now - last
        refill = elapsed // 6
        if refill:
            tokens = min(10, tokens + refill)
            last = now - (elapsed % 6)
        if tokens <= 0:
            retry = 6 - (elapsed % 6) or 1
            return Response(429, {"error": "rate limit exceeded"}, [("Retry-After", str(retry))])
        tokens -= 1
        self.conn.execute('UPDATE keys SET tokens = ?, last_refill = ? WHERE name = ?', (tokens, now, key_name))
        return None

    def __call__(self, environ: dict, start_response) -> Iterable[bytes]:
        try:
            resp = self.route(environ)
        except LinkError as e:
            resp = error(e.status, str(e))
        start_response(STATUS.get(resp.status, f"{resp.status} Unknown"),
                       resp.headers + [("Content-Length", str(len(resp.body)))])
        return [resp.body]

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

    def route(self, environ: dict) -> Response:
        method = environ["REQUEST_METHOD"]
        path = environ.get("PATH_INFO", "/")
        parts = [p for p in path.split("/") if p]

        if parts == ["health"]:
            return Response(200, {"ok": True})
        if parts[:2] == ["api", "links"]:
            key_name, has_key = self._get_key(environ)
            # Rate limit if key provided
            if has_key:
                rl_resp = self._check_rate_limit(key_name)
                if rl_resp:
                    return rl_resp
            if len(parts) == 2:
                if method == "GET":
                    return Response(200, [l.as_dict(self.base_url) for l in self.links.all()])
                if method == "POST":
                    if not has_key:
                        return Response(401, {"error": "authentication required"}, [("WWW-Authenticate", "Bearer")])
                    data = self.read_json(environ)
                    link = self.links.create(data.get("url"), data.get("slug"), self.clock(), owner=key_name)
                    return Response(201, link.as_dict(self.base_url))
                return error(405, "method not allowed")
            if len(parts) == 3:
                if method == "GET":
                    return Response(200, self.links.get(parts[2]).as_dict(self.base_url))
                if method == "DELETE":
                    # Ensure link exists
                    try:
                        link = self.links.get(parts[2])
                    except LinkError as e:
                        raise
                    if not has_key:
                        return Response(401, {"error": "authentication required"}, [("WWW-Authenticate", "Bearer")])
                    if link.owner is not None and link.owner != key_name:
                        return Response(403, {"error": "forbidden"})
                    self.links.delete(parts[2])
                    return Response(204)
                return error(405, "method not allowed")
            return error(404, "not found")
        if len(parts) == 1 and method in ("GET", "HEAD"):
            link = self.links.hit(parts[0])
            return Response(302, None, [("Location", link.url)])
        return error(404, "not found")


def make_app(db_path: str, base_url: str = "http://localhost:8000", clock: Clock = utcnow) -> App:
    return App(db_path, base_url, clock)
